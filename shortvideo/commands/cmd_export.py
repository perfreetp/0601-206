import click
import json
import csv
import shutil
from datetime import datetime
from pathlib import Path
from collections import Counter

from ..storage import Workspace
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, parse_date
)


@click.command()
@click.option("--type", "-t", "export_type", required=True,
              type=click.Choice(["package", "review", "topics", "all"]),
              help="导出类型: package=发布包, review=复盘表, topics=下期选题, all=全部")
@click.option("--script-id", "-s", help="脚本ID（发布包必填）")
@click.option("--output", "-o", help="输出目录，默认 exports/")
@click.option("--account", "-a", help="按账号过滤")
@click.option("--column", "-c", help="按栏目过滤")
@click.option("--from", "date_from", help="起始日期 (YYYY-MM-DD)")
@click.option("--to", "date_to", help="结束日期 (YYYY-MM-DD)")
@click.option("--format", "-f", "fmt", default="json",
              type=click.Choice(["json", "csv", "md"]),
              help="输出格式 (json/csv/md)")
@click.option("--topic-count", type=int, default=10, help="选题推荐数量")
@click.pass_context
def export(ctx, export_type, script_id, output, account, column, date_from,
           date_to, fmt, topic_count):
    """输出发布包、复盘表和下期选题"""
    ws: Workspace = ctx.obj["workspace"]

    try:
        if date_from:
            date_from = parse_date(date_from)
        if date_to:
            date_to = parse_date(date_to)
    except ValueError as e:
        echo_error(str(e))
        return

    out_dir = Path(output) if output else ws.exports_path
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if export_type in ("package", "all"):
        if not script_id:
            echo_error("导出发布包需要 --script-id")
        else:
            _export_package(ws, script_id, out_dir, timestamp)

    if export_type in ("review", "all"):
        _export_review(ws, out_dir, timestamp, fmt, account, column, date_from, date_to)

    if export_type in ("topics", "all"):
        _export_topics(ws, out_dir, timestamp, fmt, topic_count, column, account)

    echo_success(f"导出完成，输出目录: {out_dir}")


def _export_package(ws: Workspace, script_id: str, out_dir: Path, ts: str):
    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return

    pkg_dir = out_dir / f"package_{script_id}_{ts}"
    pkg_dir.mkdir(parents=True, exist_ok=True)

    (pkg_dir / "script.txt").write_text(
        f"标题: {script.title}\n"
        f"栏目: {script.column}\n"
        f"摘要: {script.summary}\n\n"
        f"=== 正文 ===\n{script.content}\n",
        encoding="utf-8"
    )
    echo_info(f"已导出: script.txt")

    outline = ws.get_outline(script_id)
    if outline:
        ol_path = pkg_dir / "outline.md"
        content = f"# {script.title} - 大纲\n\n"
        content += f"总时长: {outline.total_duration} 秒\n\n"
        for p in outline.points:
            content += f"## {p.index+1}. {p.title} ({p.start_time}s - {p.end_time}s)\n\n"
            content += f"{p.content}\n\n"
            if p.key_words:
                content += f"关键词: {', '.join(p.key_words)}\n\n"
        ol_path.write_text(content, encoding="utf-8")
        echo_info(f"已导出: outline.md")

    caption = ws.get_caption(script_id)
    if caption:
        srt_path = pkg_dir / "captions.srt"
        from .cmd_caption import _write_srt
        _write_srt(str(srt_path), caption.lines)
        echo_info(f"已导出: captions.srt")

    cover = ws.get_cover(script_id)
    if cover:
        cv_path = pkg_dir / "covers.txt"
        lines = [f"{script.title} - 封面方案\n"]
        for o in cover.options:
            mark = " [*] 已选" if o.is_selected else ""
            lines.append(f"\n[{o.id}]{mark}")
            lines.append(f"  主标题: {o.title}")
            if o.subtitle:
                lines.append(f"  副标题: {o.subtitle}")
            if o.keywords:
                lines.append(f"  关键词: {', '.join(o.keywords)}")
        cv_path.write_text("\n".join(lines), encoding="utf-8")
        echo_info(f"已导出: covers.txt")

    sched = ws.get_schedule(script_id)
    if sched:
        sc_path = pkg_dir / "schedule.txt"
        sc_path.write_text(
            f"发布日期: {sched.publish_date}\n"
            f"发布时间: {sched.publish_time}\n"
            f"发布平台: {', '.join(sched.platforms)}\n"
            f"状态: {sched.status}\n"
            f"备注: {sched.notes}\n",
            encoding="utf-8"
        )
        echo_info(f"已导出: schedule.txt")

    for mid in script.materials:
        mat = ws.get_material(mid)
        if mat:
            src = ws.base_path / mat.path
            if src.exists():
                dst = pkg_dir / "materials" / src.name
                dst.parent.mkdir(exist_ok=True)
                shutil.copy2(src, dst)

    meta = {
        "script_id": script.id,
        "title": script.title,
        "column": script.column,
        "exported_at": datetime.now().isoformat(),
        "components": {
            "script": True,
            "outline": outline is not None,
            "caption": caption is not None,
            "cover": cover is not None,
            "schedule": sched is not None,
        }
    }
    (pkg_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    echo_success(f"发布包已生成: {pkg_dir}")


def _export_review(ws: Workspace, out_dir: Path, ts: str, fmt: str,
                   account=None, column=None, date_from=None, date_to=None):
    scripts = ws.list_scripts(date_from=date_from, date_to=date_to)
    if column:
        scripts = [s for s in scripts if s.column == column]
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]

    rows = []
    all_kw = Counter()
    total_views = 0
    total_likes = 0

    for script in scripts:
        col = ws.get_column(script.column)
        acc_name = col.account if col else "-"
        all_stats = ws.list_stats(script_id=script.id)
        for st in all_stats:
            for kw in st.comment_keywords:
                all_kw[kw["keyword"]] += kw.get("count", 1)
            total_views += st.views
            total_likes += st.likes
        views = sum(s.views for s in all_stats)
        avg_comp = sum(s.completion_rate for s in all_stats) / len(all_stats) if all_stats else 0
        sched = ws.get_schedule(script.id)
        pub_date = sched.publish_date if sched else "-"
        rows.append({
            "标题": script.title,
            "账号": acc_name,
            "栏目": script.column,
            "发布日期": pub_date,
            "播放量": views,
            "平均完播率": f"{avg_comp:.1f}%",
            "点赞": sum(s.likes for s in all_stats),
            "评论": sum(s.comments for s in all_stats),
            "导入时间": script.imported_at[:10],
        })

    summary = {
        "作品数": len(rows),
        "总播放": total_views,
        "总点赞": total_likes,
        "评论热词": dict(all_kw.most_common(10)),
    }

    if fmt == "json":
        data = {"summary": summary, "details": rows}
        path = out_dir / f"review_{ts}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "csv":
        path = out_dir / f"review_{ts}.csv"
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
            writer.writeheader()
            writer.writerows(rows)
        sum_path = out_dir / f"review_summary_{ts}.json"
        sum_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        path = out_dir / f"review_{ts}.md"
        content = "# 复盘报告\n\n"
        content += f"- 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        content += f"- 作品数: {summary['作品数']}\n"
        content += f"- 总播放: {summary['总播放']:,}\n"
        content += f"- 总点赞: {summary['总点赞']:,}\n\n"
        content += "## 评论热词 TOP10\n\n"
        for kw, cnt in summary["评论热词"].items():
            content += f"- {kw}: {cnt}\n"
        content += "\n## 作品明细\n\n"
        if rows:
            headers = list(rows[0].keys())
            content += "| " + " | ".join(headers) + " |\n"
            content += "| " + " | ".join(["---"] * len(headers)) + " |\n"
            for r in rows:
                content += "| " + " | ".join(str(r[h]) for h in headers) + " |\n"
        path.write_text(content, encoding="utf-8")

    echo_info(f"复盘表已导出: {path}")


def _export_topics(ws: Workspace, out_dir: Path, ts: str, fmt: str,
                   count: int, column=None, account=None):
    topics = ws.list_topics(status="pending")
    if not topics:
        scripts = ws.list_scripts()
        if column:
            scripts = [s for s in scripts if s.column == column]
        if account:
            scripts = [s for s in scripts if
                       ws.get_column(s.column) and ws.get_column(s.column).account == account]

        all_titles = " ".join(s.title + " " + s.summary for s in scripts)
        from ..utils import extract_keywords
        kws = extract_keywords(all_titles, top_k=count * 2)
        templates = [
            "{}入门指南", "{}深度解析", "{}常见误区",
            "{}实战技巧", "{}避坑指南", "{}vs{}对比",
            "如何高效学习{}", "{}核心原理",
            "{}最佳实践", "从0到1学{}"
        ]
        from itertools import cycle
        tmpl_iter = cycle(templates)
        for i in range(min(count, len(kws))):
            title = next(tmpl_iter).format(kws[i])
            t = ws.create_topic(title=title, description="自动推荐选题", priority="medium",
                                tags=[kws[i]] if i < len(kws) else [])
            topics.append(t)
        echo_info(f"基于历史内容自动生成 {min(count, len(kws))} 个推荐选题")

    if not topics:
        echo_warning("暂无选题，也无法生成推荐")
        return

    topics = sorted(topics, key=lambda t: {"high": 0, "medium": 1, "low": 2}.get(t.priority, 3))[:count]

    rows = []
    for t in topics:
        rows.append({
            "ID": t.id,
            "标题": t.title,
            "描述": t.description,
            "优先级": t.priority,
            "标签": ", ".join(t.tags),
            "创建时间": t.created_at[:10],
        })

    if fmt == "json":
        path = out_dir / f"topics_{ts}.json"
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "csv":
        path = out_dir / f"topics_{ts}.csv"
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    else:
        path = out_dir / f"topics_{ts}.md"
        content = "# 下期选题推荐\n\n"
        content += f"- 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
        for r in rows:
            stars = {"high": "[***]", "medium": "[**]", "low": "[*]"}.get(r["优先级"], "[*]")
            content += f"## {stars} {r['标题']}\n\n"
            if r["描述"]:
                content += f"{r['描述']}\n\n"
            if r["标签"]:
                content += f"标签: {r['标签']}\n\n"
        path.write_text(content, encoding="utf-8")

    echo_info(f"选题列表已导出: {path}")
