import click
from datetime import datetime, timedelta
from collections import defaultdict
from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_warning, echo_info, get_table, parse_date

WEEKDAY_LABELS = ["一", "二", "三", "四", "五", "六", "日"]
MAX_PER_DAY_PLATFORM = 3


def _fetch_schedules(ws, account=None, column=None, platform=None,
                     date_from=None, date_to=None):
    scripts = ws.list_scripts(column=column)
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]
    items = []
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
        review = ws.get_review(s.id)
        review_done = review.is_fully_approved() if review else False
        pending = review.pending_items() if review else ["全部"]
        items.append({
            "script": s, "schedule": sch, "review_done": review_done,
            "pending": pending
        })
    return items


def _detect_warnings(items, platform=None):
    by_day_platform = defaultdict(list)
    for it in items:
        sch = it["schedule"]
        if platform:
            target_plats = [platform] if platform in sch.platforms else []
        else:
            target_plats = sch.platforms
        for pl in target_plats:
            key = (sch.publish_date, pl)
            by_day_platform[key].append(it)
    warnings = []
    for (day, pl), day_items in by_day_platform.items():
        if len(day_items) > MAX_PER_DAY_PLATFORM:
            titles = ", ".join(i["script"].title[:10] for i in day_items[:3])
            warnings.append(f"[WARN] {day} {pl}: {len(day_items)} 条（上限{MAX_PER_DAY_PLATFORM}）- {titles}...")
        times = [i["schedule"].publish_time for i in day_items if i["schedule"].publish_time]
        if len(times) != len(set(times)) and len(times) > 1:
            dup_times = sorted({t for t in times if times.count(t) > 1})
            warnings.append(f"[WARN] {day} {pl}: 发布时间撞车 {dup_times}")
        for i in day_items:
            if not i["review_done"] and i["schedule"].status in ("scheduled", "published"):
                warnings.append(
                    f"[WARN] {day} {pl} '{i['script'].title[:12]}' 未复核但状态={i['schedule'].status}，待处理: {','.join(i['pending'])}"
                )
    return warnings


def _week_view(items, start_date, end_date, platform=None):
    cur = start_date
    while cur <= end_date:
        week_start = cur - timedelta(days=cur.weekday())
        week_end = week_start + timedelta(days=6)
        display_end = min(week_end, end_date)
        echo_info(f"{week_start.strftime('%Y-%m-%d')} ~ {display_end.strftime('%Y-%m-%d')} 周视图")
        rows = []
        for offset in range(7):
            d = week_start + timedelta(days=offset)
            day_str = d.strftime("%Y-%m-%d")
            wd = WEEKDAY_LABELS[offset]
            day_items = [i for i in items if i["schedule"].publish_date == day_str]
            if d < start_date or d > end_date:
                cell = "-"
            elif not day_items:
                cell = "(空)"
            else:
                parts = []
                for it in day_items[:4]:
                    mark = "[OK]" if it["review_done"] else "[WARN]"
                    if platform and platform in it["schedule"].platforms:
                        plats_label = platform
                    else:
                        plats_label = "/".join(it["schedule"].platforms)
                    parts.append(f"{mark}{it['schedule'].publish_time or '--:--'} {plats_label} {it['script'].title[:8]}")
                if len(day_items) > 4:
                    parts.append(f"...+{len(day_items) - 4}")
                cell = "\n".join(parts)
            rows.append([f"{day_str}\n周{wd}", cell])
        click.echo(get_table(rows, ["日期", "安排"]))
        cur = week_end + timedelta(days=1)


def _month_view(items, start_date, end_date, platform=None):
    cur_year, cur_month = start_date.year, start_date.month
    while (cur_year, cur_month) <= (end_date.year, end_date.month):
        first_day = datetime(cur_year, cur_month, 1).date()
        if cur_month == 12:
            next_month = datetime(cur_year + 1, 1, 1).date()
        else:
            next_month = datetime(cur_year, cur_month + 1, 1).date()
        last_day = next_month - timedelta(days=1)
        display_start = max(first_day, start_date)
        display_end = min(last_day, end_date)
        echo_info(f"{cur_year}年{cur_month:02d}月 月视图 ({display_start} ~ {display_end})")
        by_date = defaultdict(list)
        for it in items:
            d = it["schedule"].publish_date
            if first_day.strftime("%Y-%m-%d") <= d <= last_day.strftime("%Y-%m-%d"):
                by_date[d].append(it)
        weeks = []
        header = WEEKDAY_LABELS[:]
        cur_week = [""] * 7
        d = first_day
        while d <= last_day:
            wd = d.weekday()
            ds = d.strftime("%Y-%m-%d")
            in_range = display_start <= d <= display_end
            if ds in by_date and in_range:
                day_items = by_date[ds]
                cell_parts = [str(d.day)]
                for it in day_items[:2]:
                    mark = "[OK]" if it["review_done"] else "[WARN]"
                    cell_parts.append(f"{mark}{it['schedule'].publish_time or '--'}{it['script'].title[:6]}")
                if len(day_items) > 2:
                    cell_parts.append(f"+{len(day_items) - 2}")
                cur_week[wd] = "\n".join(cell_parts)
            elif in_range:
                cur_week[wd] = str(d.day)
            else:
                cur_week[wd] = ""
            if wd == 6:
                weeks.append(cur_week[:])
                cur_week = [""] * 7
            d += timedelta(days=1)
        if any(cur_week):
            weeks.append(cur_week)
        click.echo(get_table(weeks, [f"周{h}" for h in header]))
        if cur_month == 12:
            cur_year += 1
            cur_month = 1
        else:
            cur_month += 1


@click.command(help="栏目内容日历：周视图/月视图查看发布安排，检测撞车/超排/未复核")
@click.option("--account", "-a", default=None, help="按账号过滤")
@click.option("--column", "-c", default=None, help="按栏目过滤")
@click.option("--platform", "-p", default=None, help="按平台过滤")
@click.option("--from", "date_from", default=None, help="起始日期 (YYYY-MM-DD / today / +Nd)")
@click.option("--to", "date_to", default=None, help="结束日期 (YYYY-MM-DD / today / +Nd，含当天)")
@click.option("--view", "-v", "view_type", default="week",
              type=click.Choice(["week", "month"]), help="视图：week 周视图 / month 月视图")
@click.option("--no-warnings", is_flag=True, help="不显示告警")
@click.pass_context
def calendar(ctx, account, column, platform, date_from, date_to, view_type, no_warnings):
    ws: Workspace = ctx.obj["workspace"]
    try:
        ws._ensure_init()
        if date_from:
            date_from = parse_date(date_from)
        else:
            date_from = datetime.now().strftime("%Y-%m-%d")
        if date_to:
            date_to = parse_date(date_to)
        else:
            date_to = (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")
    except (RuntimeError, ValueError) as e:
        echo_error(str(e))
        return

    start_dt = datetime.strptime(date_from, "%Y-%m-%d").date()
    end_dt = datetime.strptime(date_to, "%Y-%m-%d").date()

    items = _fetch_schedules(ws, account=account, column=column, platform=platform,
                             date_from=date_from, date_to=date_to)
    if not items:
        echo_warning("所选范围内没有排期")
        return

    filters = []
    if account:
        filters.append(f"账号={account}")
    if column:
        filters.append(f"栏目={column}")
    if platform:
        filters.append(f"平台={platform}")
    echo_info(f"内容日历 {date_from} ~ {date_to}  共 {len(items)} 条排期  "
              + ("  ".join(filters) if filters else ""))

    if view_type == "month":
        _month_view(items, start_dt, end_dt, platform=platform)
    else:
        _week_view(items, start_dt, end_dt, platform=platform)

    if not no_warnings:
        warnings = _detect_warnings(items, platform=platform)
        if warnings:
            echo_warning(f"共 {len(warnings)} 条告警：")
            for w in warnings:
                click.echo(w)
        else:
            echo_success("未发现撞车、超排或未复核问题")
