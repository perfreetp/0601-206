import click
from datetime import datetime, timedelta
from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_warning, echo_info, get_table, parse_date
from ..models import REVIEW_ITEMS


def _script_status(ws: Workspace, script):
    """返回脚本的主要运营状态"""
    sid = script.id
    sched = ws.get_schedule(sid)
    outline = ws.get_outline(sid)
    caption = ws.get_caption(sid)
    cover = ws.get_cover(sid)
    mats = ws.list_script_materials(sid)
    review = ws.get_review(sid)

    flags = []
    if not outline:
        flags.append("缺大纲")
    if not caption or not caption.lines:
        flags.append("缺字幕")
    if not cover or not cover.options:
        flags.append("缺封面")
    if not mats:
        flags.append("缺素材")
    if not sched:
        flags.append("未排期")

    if sched:
        status = sched.status or "draft"
    elif flags:
        status = "preparing"
    else:
        status = "ready"

    if review and review.is_fully_approved():
        status = "approved"

    return status, flags


def _aggregate(ws: Workspace, account=None, column=None, days=None,
               date_from=None, date_to=None):
    scripts = ws.list_scripts(column=column)
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]
    buckets = {
        "draft": 0, "preparing": 0, "ready": 0,
        "scheduled": 0, "published": 0, "approved": 0,
    }
    flag_counts = {"缺大纲": 0, "缺字幕": 0, "缺封面": 0, "缺素材": 0, "未排期": 0}
    per_script_info = []

    cutoff = None
    if days:
        cutoff = datetime.now() + timedelta(days=days)
    from_dt = None
    to_dt = None
    try:
        if date_from:
            from_dt = datetime.strptime(date_from, "%Y-%m-%d").date()
        if date_to:
            to_dt = datetime.strptime(date_to, "%Y-%m-%d").date()
    except Exception:
        pass

    for s in scripts:
        status, flags = _script_status(ws, s)
        sched = ws.get_schedule(s.id)
        pub_dt = None
        pub_date_only = None
        if sched and sched.publish_date and sched.publish_time:
            try:
                pub_dt = datetime.fromisoformat(f"{sched.publish_date}T{sched.publish_time}")
                pub_date_only = pub_dt.date()
            except Exception:
                try:
                    pub_dt = datetime.strptime(sched.publish_date, "%Y-%m-%d")
                    pub_date_only = pub_dt.date()
                except Exception:
                    pub_dt = None
        elif sched and sched.publish_date:
            try:
                pub_date_only = datetime.strptime(sched.publish_date, "%Y-%m-%d").date()
            except Exception:
                pass
        in_window = True
        if cutoff and pub_dt:
            in_window = pub_dt <= cutoff
        if from_dt and pub_date_only and pub_date_only < from_dt:
            in_window = False
        if to_dt and pub_date_only and pub_date_only > to_dt:
            in_window = False

        # 当指定日期过滤时，有排期但不在范围内的脚本不计入状态汇总和缺项告警
        date_filter_active = (cutoff is not None) or (from_dt is not None) or (to_dt is not None)
        count_in_summary = True
        if date_filter_active and sched and not in_window:
            count_in_summary = False

        if count_in_summary:
            if status in buckets:
                buckets[status] += 1
            for f in flags:
                if f in flag_counts:
                    flag_counts[f] += 1

        per_script_info.append({
            "script": s, "status": status, "flags": flags,
            "sched": sched, "pub_dt": pub_dt, "in_window": in_window
        })
    return buckets, flag_counts, per_script_info


@click.command(help="栏目运营看板：状态汇总、缺项告警、近期排期")
@click.option("--account", "-a", default=None, help="按账号过滤")
@click.option("--column", "-c", default=None, help="按栏目过滤")
@click.option("--days", "-d", default=None, type=int,
              help="显示未来 N 天内要发的内容（默认 7 天，--from/--to 优先级更高）")
@click.option("--from", "date_from", default=None, help="起始日期 (YYYY-MM-DD / today / +Nd)")
@click.option("--to", "date_to", default=None, help="结束日期 (YYYY-MM-DD / today / +Nd，含当天)")
@click.option("--summary-only", is_flag=True, help="只显示汇总，不列脚本明细")
@click.pass_context
def dashboard(ctx, account, column, days, date_from, date_to, summary_only):
    ws: Workspace = ctx.obj["workspace"]
    try:
        ws._ensure_init()
        if date_from:
            date_from = parse_date(date_from)
        if date_to:
            date_to = parse_date(date_to)
        if not date_from and not date_to:
            if days is None:
                days = 7
    except (RuntimeError, ValueError) as e:
        echo_error(str(e))
        return

    buckets, flag_counts, info_list = _aggregate(
        ws, account=account, column=column, days=days,
        date_from=date_from, date_to=date_to
    )

    filter_label = []
    if account:
        filter_label.append(f"账号={account}")
    if column:
        filter_label.append(f"栏目={column}")
    if date_from or date_to:
        filter_label.append(f"日期={date_from or '不限'}~{date_to or '不限'}")
    elif days is not None:
        filter_label.append(f"未来{days}天")
    header = "栏目运营看板"
    if filter_label:
        header += "（" + "  ".join(filter_label) + "）"
    echo_info(header)

    total = sum(buckets.values()) or 1
    status_rows = [
        ["草稿准备中", buckets.get("draft", 0), f"{buckets.get('draft', 0)/total*100:.0f}%"],
        ["制作中（缺素材/字幕等）", buckets.get("preparing", 0), f"{buckets.get('preparing', 0)/total*100:.0f}%"],
        ["已就绪待排期", buckets.get("ready", 0), f"{buckets.get('ready', 0)/total*100:.0f}%"],
        ["已排期", buckets.get("scheduled", 0), f"{buckets.get('scheduled', 0)/total*100:.0f}%"],
        ["已复核通过", buckets.get("approved", 0), f"{buckets.get('approved', 0)/total*100:.0f}%"],
        ["已发布", buckets.get("published", 0), f"{buckets.get('published', 0)/total*100:.0f}%"],
        ["合计", sum(buckets.values()), "100%"],
    ]
    click.echo(get_table(status_rows, ["状态", "脚本数", "占比"]))

    flag_rows = [[f, n] for f, n in flag_counts.items() if n > 0]
    if flag_rows:
        echo_warning("缺项告警：")
        click.echo(get_table(flag_rows, ["缺项", "脚本数"]))

    if summary_only:
        return

    upcoming = [i for i in info_list if i["in_window"] and i["pub_dt"]]
    upcoming.sort(key=lambda x: x["pub_dt"])
    stuck = [i for i in info_list if i["flags"] and not i["pub_dt"]]

    if upcoming:
        echo_info(f"未来 {days} 天排期（{len(upcoming)} 条）：")
        rows = []
        for i in upcoming:
            s = i["script"]
            sched = i["sched"]
            review = ws.get_review(s.id)
            review_state = "已全部通过" if (review and review.is_fully_approved()) \
                else ("待处理:" + ",".join(review.pending_items()) if review else "未复核")
            rows.append([
                f"{sched.publish_date} {sched.publish_time}" if sched and sched.publish_date else "-",
                s.id[:14],
                s.title,
                s.column or "-",
                sched.platforms[0] if (sched and sched.platforms) else "-",
                i["status"],
                review_state
            ])
        click.echo(get_table(rows, ["发布时间", "ID", "标题", "栏目", "平台", "状态", "复核"]))

    if stuck:
        echo_warning(f"卡点未排期（{len(stuck)} 条）：")
        rows = []
        for i in stuck:
            s = i["script"]
            rows.append([
                s.id[:14], s.title, s.column or "-",
                ",".join(i["flags"]), s.created_at[:10]
            ])
        click.echo(get_table(rows, ["ID", "标题", "栏目", "缺项", "创建日"]))


@click.command(help="栏目运营看板（别名），等同 sv dashboard")
@click.option("--account", "-a", default=None)
@click.option("--column", "-c", default=None)
@click.option("--days", "-d", default=None, type=int)
@click.option("--from", "date_from", default=None)
@click.option("--to", "date_to", default=None)
@click.option("--summary-only", is_flag=True)
@click.pass_context
def board(ctx, account, column, days, date_from, date_to, summary_only):
    ctx.invoke(dashboard, account=account, column=column,
               days=days, date_from=date_from, date_to=date_to,
               summary_only=summary_only)
