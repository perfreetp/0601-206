import click
from datetime import datetime, timedelta
from pathlib import Path
from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_warning, echo_info, get_table, parse_date
from ..models import PUBLISH_ACTIONS, REVIEW_ITEMS

PLATFORM_CHOICES = ["douyin", "xiaohongshu", "bilibili", "kuaishou", "wechat"]


def _fetch_queue(ws, account=None, column=None, platform=None,
                 date_from=None, date_to=None, include_published=False):
    scripts = ws.list_scripts(column=column)
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]
    results = []
    for s in scripts:
        sch = ws.get_schedule(s.id)
        if not sch or not sch.publish_date:
            continue
        if platform and platform not in sch.platforms:
            continue
        if date_from and sch.publish_date < date_from:
            continue
        if date_to and sch.publish_date > date_to:
            continue
        if not include_published and sch.status == "published":
            continue
        review = ws.get_review(s.id)
        review_done = review.is_fully_approved() if review else False
        pending = review.pending_items() if review else list(REVIEW_ITEMS)
        pkgs = {p.platform: p for p in ws.list_platform_packages(script_id=s.id)}
        mats = ws.list_script_materials(s.id)
        logs = ws.list_publish_logs(script_id=s.id)
        # 找该脚本最近一次导出的发布包路径
        last_pkg_path = ""
        if logs:
            for l in logs:
                if l.package_path:
                    last_pkg_path = l.package_path
                    break
        results.append({
            "script": s, "schedule": sch, "review": review,
            "review_done": review_done, "pending": pending,
            "pkgs": pkgs, "materials": mats, "logs": logs,
            "last_pkg_path": last_pkg_path,
        })
    results.sort(key=lambda r: r["schedule"].publish_date + r["schedule"].publish_time)
    return results


def _render_queue(results, platform=None):
    rows = []
    for idx, r in enumerate(results, 1):
        s = r["script"]
        sch = r["schedule"]
        plats_show = "/".join(sch.platforms) if sch.platforms else "-"
        if platform and platform in sch.platforms:
            plats_show = platform + " +" + str(len(sch.platforms) - 1) if len(sch.platforms) > 1 else platform
        review_ok = sum(1 for i in r["review"].items if i.status == "approved") if r["review"] else 0
        review_total = len(REVIEW_ITEMS)
        review_status = f"{review_ok}/{review_total}"
        if r["review_done"]:
            review_status += " [OK]"
        else:
            review_status += " [WARN]"
        # 平台定制摘要
        custom_plats = ", ".join(sorted(r["pkgs"].keys())) or "-"
        mat_count = len(r["materials"])
        required_mats = 0
        if platform and platform in r["pkgs"]:
            required_mats = sum(1 for m in r["pkgs"][platform].materials if m.usage == "required")
        elif platform is None:
            for p in r["pkgs"].values():
                required_mats += sum(1 for m in p.materials if m.usage == "required")
        mat_info = f"{mat_count}总" + (f"/{required_mats}必带" if required_mats else "")
        pkg_path = r["last_pkg_path"] or "(未导出)"
        if pkg_path and len(pkg_path) > 40:
            pkg_path = "..." + pkg_path[-37:]
        rows.append([
            idx, sch.publish_date, sch.publish_time, s.id[:12],
            s.title[:16], plats_show, sch.status,
            review_status, custom_plats, mat_info, pkg_path
        ])
    headers = ["#", "日期", "时间", "ID", "标题", "平台", "状态",
               "复核", "定制平台", "素材", "发布包"]
    click.echo(get_table(rows, headers))


@click.group(help="发布执行台：列出待发布队列 + 标记发布/跳过/延期")
@click.pass_context
def publish(ctx):
    pass


@click.command(help="发布执行台（别名），等同 sv publish")
@click.option("--account", "-a", default=None, help="按账号过滤")
@click.option("--column", "-c", default=None, help="按栏目过滤")
@click.option("--platform", "-p", default=None,
              type=click.Choice(PLATFORM_CHOICES), help="按平台过滤")
@click.option("--from", "date_from", default=None, help="起始日期 (YYYY-MM-DD / today / +Nd)")
@click.option("--to", "date_to", default=None, help="结束日期 (YYYY-MM-DD / today / +Nd)")
@click.option("--days", "-d", default=None, type=int,
              help="未来 N 天（默认 3 天，优先级低于 --from/--to）")
@click.option("--include-published", is_flag=True, help="包含已发布的内容")
@click.option("--with-logs", is_flag=True, help="末尾显示操作日志")
@click.pass_context
def queue(ctx, account, column, platform, date_from, date_to,
          days, include_published, with_logs):
    ws: Workspace = ctx.obj["workspace"]
    try:
        ws._ensure_init()
        if date_from:
            date_from = parse_date(date_from)
        if date_to:
            date_to = parse_date(date_to)
        if not date_from and not date_to:
            if days is None:
                days = 3
            date_from = datetime.now().strftime("%Y-%m-%d")
            date_to = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
    except (RuntimeError, ValueError) as e:
        echo_error(str(e))
        return
    results = _fetch_queue(ws, account=account, column=column, platform=platform,
                           date_from=date_from, date_to=date_to,
                           include_published=include_published)
    filters = []
    if account:
        filters.append(f"账号={account}")
    if column:
        filters.append(f"栏目={column}")
    if platform:
        filters.append(f"平台={platform}")
    filters.append(f"日期={date_from or '不限'}~{date_to or '不限'}")
    header = f"待发布队列  ({len(results)} 条)"
    if filters:
        header += "  " + "  ".join(filters)
    echo_info(header)
    if not results:
        echo_warning("没有符合条件的待发布内容")
        return
    _render_queue(results, platform=platform)
    if with_logs:
        echo_info("最近操作记录：")
        log_rows = []
        for r in results:
            for l in r["logs"][:2]:
                log_rows.append([
                    l.created_at[:16], r["script"].title[:14],
                    l.platform, l.action, l.note or l.delay_reason or "-",
                    l.operator or "-"
                ])
        if log_rows:
            click.echo(get_table(log_rows, ["时间", "脚本", "平台", "操作", "备注", "操作人"]))


@publish.command("list", help="列出待发布队列，等同 sv queue")
@click.option("--account", "-a", default=None)
@click.option("--column", "-c", default=None)
@click.option("--platform", "-p", default=None, type=click.Choice(PLATFORM_CHOICES))
@click.option("--from", "date_from", default=None)
@click.option("--to", "date_to", default=None)
@click.option("--days", "-d", default=None, type=int)
@click.option("--include-published", is_flag=True)
@click.option("--with-logs", is_flag=True)
@click.pass_context
def publish_list(ctx, account, column, platform, date_from, date_to,
                 days, include_published, with_logs):
    ctx.invoke(queue, account=account, column=column, platform=platform,
               date_from=date_from, date_to=date_to, days=days,
               include_published=include_published, with_logs=with_logs)


@publish.command("done", help="标记某脚本某平台已发布")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--platform", "-p", "platforms", multiple=True, required=True,
              type=click.Choice(PLATFORM_CHOICES), help="平台，可多次指定")
@click.option("--date", "actual_date", default=None, help="实际发布日期，默认今天")
@click.option("--time", "actual_time", default=None, help="实际发布时间，默认当前")
@click.option("--operator", "-o", default="", help="操作人")
@click.option("--note", "-n", default="", help="备注")
@click.option("--package-path", default="", help="发布包路径（留空自动定位最近导出）")
@click.pass_context
def publish_done(ctx, script_id, platforms, actual_date, actual_time,
                 operator, note, package_path):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    if not actual_date:
        actual_date = datetime.now().strftime("%Y-%m-%d")
    if not actual_time:
        actual_time = datetime.now().strftime("%H:%M")
    if not package_path:
        export_dir = ws.exports_path
        if export_dir.exists():
            matches = sorted(export_dir.glob(f"package_{script_id}_*"),
                             key=lambda p: p.stat().st_mtime, reverse=True)
            if matches:
                package_path = str(matches[0])
    for pl in platforms:
        ws.create_publish_log(
            script_id=script_id, platform=pl, action="published",
            operator=operator, note=note,
            actual_publish_date=actual_date,
            actual_publish_time=actual_time,
            package_path=package_path
        )
        ws.set_schedule_published(script_id, pl, actual_date, actual_time)
        echo_success(f"[{pl}] 已标记发布 {actual_date} {actual_time}")
    review = ws.get_review(script_id)
    if review and review.is_fully_approved():
        ws.set_schedule_review_completed(script_id)
    echo_info(f"脚本 {script_id} 排期状态已更新为 published")


@publish.command("skip", help="标记某脚本某平台跳过")
@click.option("--script-id", "-s", required=True)
@click.option("--platform", "-p", "platforms", multiple=True, required=True,
              type=click.Choice(PLATFORM_CHOICES))
@click.option("--operator", "-o", default="")
@click.option("--note", "-n", default="", help="跳过原因")
@click.pass_context
def publish_skip(ctx, script_id, platforms, operator, note):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    for pl in platforms:
        ws.create_publish_log(
            script_id=script_id, platform=pl, action="skipped",
            operator=operator, note=note
        )
        echo_warning(f"[{pl}] 已标记跳过")
    sch = ws.get_schedule(script_id)
    if sch:
        if note:
            if sch.notes:
                sch.notes = sch.notes + "; " + note
            else:
                sch.notes = note
        ws.save_schedule(sch)


@publish.command("delay", help="延期某脚本 N 天")
@click.option("--script-id", "-s", required=True)
@click.option("--days", "-d", type=int, required=True, help="延期天数（正数向后，负数向前）")
@click.option("--reason", "-r", default="", help="延期原因")
@click.option("--operator", "-o", default="")
@click.pass_context
def publish_delay(ctx, script_id, days, reason, operator):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    new_date = ws.delay_schedule(script_id, days, reason=reason)
    if new_date is None:
        echo_error(f"脚本 {script_id} 没有排期，延期失败")
        return
    for pl in (ws.get_schedule(script_id).platforms or ["*"]):
        ws.create_publish_log(
            script_id=script_id, platform=pl, action="delayed",
            operator=operator, note=reason,
            delay_days=days, delay_reason=reason
        )
    echo_success(f"已延期 {days} 天，新发布日期: {new_date}")


@publish.command("logs", help="查看某脚本或全局的操作日志")
@click.option("--script-id", "-s", default=None, help="脚本ID，不指定则看全局")
@click.option("--platform", "-p", default=None,
              type=click.Choice(PLATFORM_CHOICES))
@click.option("--action", "-a", default=None,
              type=click.Choice(list(PUBLISH_ACTIONS)))
@click.option("--limit", "-n", default=20, type=int, help="显示条数")
@click.pass_context
def publish_logs(ctx, script_id, platform, action, limit):
    ws: Workspace = ctx.obj["workspace"]
    try:
        ws._ensure_init()
    except RuntimeError as e:
        echo_error(str(e))
        return
    logs = ws.list_publish_logs(script_id=script_id, platform=platform, action=action)
    if not logs:
        echo_warning("暂无操作记录")
        return
    logs = logs[:limit]
    rows = []
    for l in logs:
        s = ws.get_script(l.script_id)
        title = s.title[:16] if s else l.script_id[:12]
        extra = ""
        if l.action == "published":
            extra = f"{l.actual_publish_date} {l.actual_publish_time}"
        elif l.action == "delayed":
            extra = f"{l.delay_days:+d}天  {l.delay_reason or ''}"
        elif l.action == "skipped":
            extra = l.note or ""
        rows.append([l.created_at[:16], title, l.platform, l.action,
                     extra, l.operator or "-"])
    click.echo(get_table(rows, ["时间", "脚本", "平台", "操作", "详情", "操作人"]))
