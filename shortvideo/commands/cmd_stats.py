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
@click.pass_context
def stats(ctx, script_id, platform, views, completion, likes, comments, shares,
          favorites, comment_keywords, record, column, account, mode, history):
    """汇总播放、完播、评论关键词"""
    ws: Workspace = ctx.obj["workspace"]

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
