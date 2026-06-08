import click
from collections import Counter

from ..storage import Workspace
from ..models import Stats
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, extract_keywords
)


@click.command()
@click.option("--script-id", "-s", help="脚本ID（不指定则汇总全部）")
@click.option("--platform", "-p", help="按平台过滤")
@click.option("--views", type=int, default=0, help="播放量")
@click.option("--completion", type=float, default=0.0, help="完播率 (%)")
@click.option("--likes", type=int, default=0, help="点赞数")
@click.option("--comments", type=int, default=0, help="评论数")
@click.option("--shares", type=int, default=0, help="转发数")
@click.option("--favorites", type=int, default=0, help="收藏数")
@click.option("--comment-keywords", "-k", multiple=True, help="评论关键词，格式: 关键词:次数")
@click.option("--record", is_flag=True, help="记录一条数据（需配合 --script-id 和 --platform）")
@click.option("--column", "-c", help="按栏目汇总")
@click.option("--account", "-a", help="按账号汇总")
@click.option("--mode", "-m", default="latest",
              type=click.Choice(["latest", "cumulative", "all"]),
              help="汇总口径: latest=每条取最新, cumulative=全部累加, all=显示所有历史")
@click.option("--history", is_flag=True, help="显示同一脚本同平台的历史记录详情")
@click.option("--publish-report", is_flag=True,
              help="生成发布效果对照表：计划/实际发布时间、延期原因、复核时间与效果数据")
@click.option("--group-by", default="platform",
              type=click.Choice(["platform", "column", "slot"]),
              help="publish-report 分组维度：platform=按平台 / column=按栏目 / slot=按时段")
@click.pass_context
def stats(ctx, script_id, platform, views, completion, likes, comments, shares,
          favorites, comment_keywords, record, column, account, mode, history,
          publish_report, group_by):
    """汇总播放、完播、评论关键词"""
    ws: Workspace = ctx.obj["workspace"]

    if publish_report:
        from datetime import datetime
        all_stats = ws.list_stats_latest(platform=platform, script_id=script_id)
        rows = []
        group_bucket = {}
        for st in all_stats:
            script = ws.get_script(st.script_id)
            if not script:
                continue
            col = ws.get_column(script.column)
            if column and script.column != column:
                continue
            if account and col and col.account != account:
                continue
            sch = ws.get_schedule(st.script_id)
            planned = f"{sch.publish_date} {sch.publish_time}" if sch else "-"
            actual = "-"
            delay_reason = "-"
            review_done = "-"
            delay_days = 0
            slot = "-"
            if sch:
                if sch.actual_publish_date and sch.actual_publish_time:
                    actual = f"{sch.actual_publish_date} {sch.actual_publish_time}"
                elif sch.actual_publish_date:
                    actual = sch.actual_publish_date
                delay_reason = sch.delay_reason or "-"
                review_done = sch.review_completed_at[:16].replace("T", " ") if sch.review_completed_at else "-"
                try:
                    pd = datetime.strptime(sch.publish_date, "%Y-%m-%d")
                    if sch.actual_publish_date:
                        ad = datetime.strptime(sch.actual_publish_date, "%Y-%m-%d")
                        delay_days = (ad - pd).days
                    h = int(sch.publish_time.split(":")[0]) if sch.publish_time else -1
                    if h < 9:
                        slot = "凌晨(0-9)"
                    elif h < 12:
                        slot = "上午(9-12)"
                    elif h < 14:
                        slot = "午间(12-14)"
                    elif h < 18:
                        slot = "下午(14-18)"
                    elif h < 22:
                        slot = "晚间(18-22)"
                    elif h >= 22:
                        slot = "深夜(22-24)"
                except Exception:
                    pass
            rows.append([
                script.title[:18], st.platform, script.column or "-",
                planned, actual, f"{delay_days:+d}" if delay_days else "0",
                delay_reason, review_done,
                f"{st.views:,}", f"{st.completion_rate:.1f}%", f"{st.likes:,}",
                f"{st.comments:,}"
            ])
            if group_by == "platform":
                key = st.platform
            elif group_by == "column":
                key = script.column or "-"
            else:
                key = slot
            if key not in group_bucket:
                group_bucket[key] = {"count": 0, "views": 0, "likes": 0,
                                     "comments": 0, "completion_sum": 0.0}
            b = group_bucket[key]
            b["count"] += 1
            b["views"] += st.views
            b["likes"] += st.likes
            b["comments"] += st.comments
            b["completion_sum"] += st.completion_rate
        if not rows:
            echo_warning("暂无已记录数据的发布内容")
            return
        echo_info("发布效果对照表")
        click.echo(get_table(rows, [
            "标题", "平台", "栏目", "计划发布", "实际发布",
            "延期天", "延期原因", "复核完成", "播放", "完播", "点赞", "评论"
        ]))
        click.echo(click.style(f"\n=== 分组对比 (按 {group_by}) ===", fg="cyan", bold=True))
        gr = []
        for key, b in sorted(group_bucket.items()):
            avg_c = b["completion_sum"] / b["count"] if b["count"] else 0
            gr.append([
                key, b["count"], f"{b['views']:,}",
                f"{b['views'] / b['count']:,.0f}" if b["count"] else "-",
                f"{avg_c:.1f}%", f"{b['likes']:,}", f"{b['comments']:,}"
            ])
        click.echo(get_table(gr, [
            f"{group_by}", "作品数", "总播放", "平均播放",
            "平均完播", "总点赞", "总评论"
        ]))
        return

    if record:
        if not script_id or not platform:
            echo_error("记录数据时必须提供 --script-id 和 --platform")
            return
        script = ws.get_script(script_id)
        if script is None:
            echo_error(f"脚本不存在: {script_id}")
            return

        ckws = []
        for kw in comment_keywords:
            if ":" in kw:
                name, cnt = kw.rsplit(":", 1)
                try:
                    ckws.append({"keyword": name, "count": int(cnt)})
                except ValueError:
                    ckws.append({"keyword": name, "count": 1})
            else:
                ckws.append({"keyword": kw, "count": 1})

        st = Stats(
            script_id=script_id,
            platform=platform,
            views=views,
            completion_rate=completion,
            likes=likes,
            comments=comments,
            shares=shares,
            favorites=favorites,
            comment_keywords=ckws
        )
        ws.save_stats(st)
        echo_success(f"已记录数据: {script.title} ({platform}) - 作为历史版本保留")

        past = [x for x in ws.list_stats(script_id=script_id, platform=platform)]
        echo_info(f"该脚本在 {platform} 共有 {len(past)} 条历史记录")
        return

    if mode == "all":
        all_stats = ws.list_stats(platform=platform, script_id=script_id)
    elif mode == "cumulative":
        all_stats = ws.list_stats(platform=platform, script_id=script_id)
    else:
        all_stats = ws.list_stats_latest(platform=platform, script_id=script_id)

    if not all_stats:
        echo_info("暂无数据，使用 --record 记录一条数据")
        return

    if column or account:
        filtered = []
        for st in all_stats:
            script = ws.get_script(st.script_id)
            if script is None:
                continue
            col = ws.get_column(script.column)
            if column and script.column != column:
                continue
            if account and col and col.account != account:
                continue
            filtered.append(st)
        all_stats = filtered

    if not all_stats:
        echo_warning("过滤后无数据")
        return

    if history and script_id:
        click.echo(click.style("\n=== 历史记录 ===", fg="cyan", bold=True))
        hist = ws.list_stats(platform=platform, script_id=script_id)
        hist_sorted = sorted(hist, key=lambda x: x.recorded_at, reverse=True)
        hd = []
        for s in hist_sorted:
            hd.append([
                s.recorded_at[:19].replace("T", " "),
                s.platform,
                f"{s.views:,}",
                f"{s.completion_rate:.1f}%",
                f"{s.likes:,}",
                f"{s.comments:,}",
            ])
        click.echo(get_table(hd, ["记录时间", "平台", "播放", "完播率", "点赞", "评论"]))

    if mode == "cumulative":
        from collections import defaultdict
        grouped = defaultdict(list)
        for s in all_stats:
            grouped[(s.script_id, s.platform)].append(s)
        merged = []
        for (sid, plat), items in grouped.items():
            latest = max(items, key=lambda x: x.recorded_at)
            merged.append(Stats(
                script_id=sid,
                platform=plat,
                views=max(i.views for i in items),
                completion_rate=latest.completion_rate,
                likes=max(i.likes for i in items),
                comments=max(i.comments for i in items),
                shares=max(i.shares for i in items),
                favorites=max(i.favorites for i in items),
                comment_keywords=latest.comment_keywords,
                recorded_at=latest.recorded_at,
            ))
        all_stats = merged

    total_views = sum(s.views for s in all_stats)
    avg_completion = sum(s.completion_rate for s in all_stats) / len(all_stats) if all_stats else 0
    total_likes = sum(s.likes for s in all_stats)
    total_comments = sum(s.comments for s in all_stats)
    total_shares = sum(s.shares for s in all_stats)
    total_favorites = sum(s.favorites for s in all_stats)

    click.echo(click.style(f"\n=== 数据汇总 ({mode}) ===", fg="cyan", bold=True))
    summary_data = [
        ["作品数", len(all_stats)],
        ["总播放", f"{total_views:,}"],
        ["平均完播率", f"{avg_completion:.1f}%"],
        ["总点赞", f"{total_likes:,}"],
        ["总评论", f"{total_comments:,}"],
        ["总转发", f"{total_shares:,}"],
        ["总收藏", f"{total_favorites:,}"],
    ]
    click.echo(get_table(summary_data, ["指标", "数值"]))

    click.echo(click.style("\n=== 各作品数据 ===", fg="cyan", bold=True))
    detail_data = []
    all_kw_counter: Counter = Counter()
    for s in sorted(all_stats, key=lambda x: -x.views):
        script = ws.get_script(s.script_id)
        title = script.title if script else s.script_id
        for kw in s.comment_keywords:
            all_kw_counter[kw["keyword"]] += kw.get("count", 1)
        detail_data.append([
            title[:20],
            s.platform,
            f"{s.views:,}",
            f"{s.completion_rate:.1f}%",
            f"{s.likes:,}",
            f"{s.comments:,}",
            f"{s.shares:,}"
        ])
    click.echo(get_table(detail_data, ["标题", "平台", "播放", "完播率", "点赞", "评论", "转发"]))

    if all_kw_counter:
        click.echo(click.style("\n=== 评论热词 TOP10 ===", fg="cyan", bold=True))
        kw_data = [[kw, f"{cnt:,}"] for kw, cnt in all_kw_counter.most_common(10)]
        click.echo(get_table(kw_data, ["关键词", "出现次数"]))
