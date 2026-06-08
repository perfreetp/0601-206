import click
from datetime import datetime, timedelta

from ..storage import Workspace
from ..models import Schedule
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, parse_date, parse_time
)


@click.command()
@click.option("--script-id", "-s", default=None, help="脚本ID（--list/--upcoming 时不需要）")
@click.option("--date", "-d", "pub_date", help="发布日期 (YYYY-MM-DD / today / tomorrow / +Nd)")
@click.option("--time", "-t", "pub_time", help="发布时间 (HH:MM)")
@click.option("--platform", "-p", "platforms", multiple=True,
              help="发布平台，可多次指定 (douyin, bilibili, xiaohongshu, kuaishou, video号)")
@click.option("--reminder/--no-reminder", default=True, help="是否开启发布提醒")
@click.option("--reminder-hours", type=int, default=24, help="提前多少小时提醒")
@click.option("--status", type=click.Choice(["scheduled", "published", "draft", "cancelled"]),
              default="scheduled", help="发布状态")
@click.option("--notes", default="", help="备注")
@click.option("--list", "show_list", is_flag=True, help="列出所有排期")
@click.option("--from", "date_from", help="起始日期过滤")
@click.option("--to", "date_to", help="结束日期过滤")
@click.option("--upcoming", type=int, help="查看未来N天的排期")
@click.pass_context
def schedule(ctx, script_id, pub_date, pub_time, platforms, reminder, reminder_hours,
             status, notes, show_list, date_from, date_to, upcoming):
    """安排发布时间和提醒"""
    ws: Workspace = ctx.obj["workspace"]

    if show_list or upcoming:
        if upcoming:
            date_from = datetime.now().strftime("%Y-%m-%d")
            date_to = (datetime.now() + timedelta(days=upcoming)).strftime("%Y-%m-%d")
        try:
            if date_from:
                date_from = parse_date(date_from)
            if date_to:
                date_to = parse_date(date_to) + " 23:59:59"
                date_to = date_to[:10]
        except ValueError as e:
            echo_error(str(e))
            return
        scheds = ws.list_schedules(date_from=date_from, date_to=date_to)
        if not scheds:
            echo_info("暂无排期")
            return
        data = []
        for s in sorted(scheds, key=lambda x: x.publish_date + x.publish_time):
            script = ws.get_script(s.script_id)
            title = script.title if script else f"({s.script_id})"
            plats = "、".join(s.platforms) if s.platforms else "-"
            mark = ""
            now = datetime.now()
            try:
                pub_dt = datetime.strptime(s.publish_date + " " + s.publish_time, "%Y-%m-%d %H:%M")
                if s.status == "scheduled" and pub_dt > now:
                    delta = pub_dt - now
                    hours = int(delta.total_seconds() / 3600)
                    if hours < 24:
                        mark = f" [BELL]{hours}h后"
            except ValueError:
                pass
            review = ws.get_review(s.script_id)
            if review:
                total = len(review.items)
                ok = sum(1 for i in review.items if i.status == "approved")
                review_info = f"{ok}/{total}"
                if review.is_fully_approved():
                    review_info += " [OK]"
                else:
                    pending = ",".join(review.pending_items())
                    review_info += f" [WARN 缺:{pending}]"
            else:
                review_info = "0/6 [WARN 未复核]"
            data.append([
                s.publish_date, s.publish_time, title, plats, s.status + mark, review_info
            ])
        click.echo(get_table(data, ["日期", "时间", "脚本", "平台", "状态", "复核"]))
        return

    if not script_id:
        echo_error("请指定 --script-id，或使用 --list / --upcoming 查看排期")
        return

    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return

    if not pub_date:
        pub_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        echo_info(f"未指定日期，默认使用明天: {pub_date}")
    if not pub_time:
        pub_time = "19:00"
        echo_info(f"未指定时间，默认使用: {pub_time}")

    try:
        pub_date = parse_date(pub_date)
        pub_time = parse_time(pub_time)
    except ValueError as e:
        echo_error(str(e))
        return

    platforms_list = list(platforms) if platforms else []

    sched = Schedule(
        script_id=script_id,
        publish_date=pub_date,
        publish_time=pub_time,
        platforms=platforms_list,
        reminder=reminder,
        reminder_hours_before=reminder_hours,
        status=status,
        notes=notes
    )
    ws.save_schedule(sched)
    echo_success(f"已排期: {pub_date} {pub_time} - {script.title}")

    if sched.reminder:
        pub_dt = datetime.strptime(pub_date + " " + pub_time, "%Y-%m-%d %H:%M")
        remind_at = pub_dt - timedelta(hours=reminder_hours)
        echo_info(f"提醒时间: {remind_at.strftime('%Y-%m-%d %H:%M')}（提前 {reminder_hours} 小时）")

    if platforms_list:
        echo_info(f"发布平台: {', '.join(platforms_list)}")

    if notes:
        echo_info(f"备注: {notes}")
