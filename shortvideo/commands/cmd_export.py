import click
import json
import csv
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter
from itertools import cycle

from ..storage import Workspace
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, parse_date, extract_keywords
)


def _inclusive_date_to(date_str: str) -> str:
    """将结束日期加一天用于字符串比较时含当天（因为 date <= date_to 23:59:59 等价于 date < date_to+1 00:00"""
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return (d + timedelta(days=1)).strftime("%Y-%m-%d")
    except ValueError:
        return date_str
    except Exception:
        return date_str


def _filter_scripts(ws, account=None, column=None, date_from=None, date_to=None,
                  use_publish_date=False):
    scripts = ws.list_scripts()
    if column:
        scripts = [s for s in scripts if s.column == column]
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]

    if date_from or date_to:
        filtered = []
        effective_to = _inclusive_date_to(date_to) if date_to else None
        for s in scripts:
            if use_publish_date:
                sched = ws.get_schedule(s.id)
                ref_date = sched.publish_date if sched else s.imported_at[:10]
            else:
                ref_date = s.imported_at[:10]
            if date_from and ref_date < date_from:
                continue
            if effective_to and ref_date >= effective_to:
                continue
            filtered.append(s)
        scripts = filtered
    return scripts


@click.command()
@click.option("--type", "-t", "export_type", required=True,
              type=click.Choice(["package", "review", "topics", "all"]),
              help="导出类型: package=发布包, review=复盘表, topics=下期选题, all=全部")
@click.option("--script-id", "-s", help="脚本ID（发布包必填）")
@click.option("--output", "-o", help="输出目录，默认 exports/")
@click.option("--account", "-a", help="按账号过滤（review/topics 可用）")
@click.option("--column", "-c", help="按栏目过滤（全部导出均可用）")
@click.option("--from", "date_from", help="起始日期 (YYYY-MM-DD，含当天）")
@click.option("--to", "date_to", help="结束日期 (YYYY-MM-DD，含当天）")
@click.option("--use-publish-date", is_flag=True,
              help="日期过滤按发布日期（默认按导入日期）")
@click.option("--format", "-f", "fmt", default="json",
              type=click.Choice(["json", "csv", "md"]),
              help="输出格式 (json/csv/md)")
@click.option("--topic-count", type=int, default=10, help="选题推荐数量")
@click.pass_context
def export(ctx, export_type, script_id, output, account, column, date_from,
            date_to, use_publish_date, fmt, topic_count):
    """输出发布包、复盘表和下期选题（支持按账号/栏目/日期过滤）"""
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
        if script_id:
            _export_package(ws, script_id, out_dir, timestamp)
        else:
            scripts = _filter_scripts(ws, account=account, column=column,
                                       date_from=date_from, date_to=date_to,
                                       use_publish_date=use_publish_date)
            if not scripts:
                echo_warning("没有符合过滤条件的脚本可导出发布包，请提供 --script-id 或放宽过滤条件")
            else:
                echo_info(f"找到 {len(scripts)} 个脚本匹配条件，批量导出发布包")
                for s in scripts:
                    _export_package(ws, s.id, out_dir, timestamp)

    if export_type in ("review", "all"):
        _export_review(ws, out_dir, timestamp, fmt, account, column, date_from, date_to,
                     use_publish_date)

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
    echo_info(f"[{script_id}] 已导出 script.txt")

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
        echo_info(f"[{script_id}] 已导出 outline.md")

    caption = ws.get_caption(script_id)
    if caption:
        srt_path = pkg_dir / "captions.srt"
        from .cmd_caption import _write_srt
        _write_srt(str(srt_path), caption.lines)
        echo_info(f"[{script_id}] 已导出 captions.srt")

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
        echo_info(f"[{script_id}] 已导出 covers.txt")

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
        echo_info(f"[{script_id}] 已导出 schedule.txt")

    materials = ws.list_script_materials(script_id)
    materials_dir = pkg_dir / "materials"
    manifest_lines = ["# 素材清单\n"]
    manifest_lines.append(f"脚本: {script.title}\n")
    manifest_lines.append(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    manifest_lines.append(f"素材总数: {len(materials)}\n")

    if materials:
        materials_dir.mkdir(exist_ok=True)
        manifest_lines.append("\n| 编号 | ID | 类型 | 描述 | 标签 | 文件名")
        manifest_lines.append("| --- | --- | --- | --- | --- | --- |")
        for i, mat in enumerate(materials, 1):
            src = ws.base_path / mat.path
            if src.exists():
                safe_name = f"{mat.type}_{i:02d}_{src.name}"
                dst = materials_dir / safe_name
                shutil.copy2(src, dst)
                manifest_lines.append(
                    f"| {i} | {mat.id} | {mat.type} | {mat.description or '-'} | {', '.join(mat.tags) or '-'} | {safe_name} |")
        manifest_path = pkg_dir / "materials_manifest.md"
        manifest_path.write_text("\n".join(manifest_lines), encoding="utf-8")
        echo_info(f"[{script_id}] 已导出 {len(materials)} 个素材 + 素材清单")
    else:
        echo_warning(f"[{script_id}] 该脚本暂无关联素材，使用 sv import material -s 或 sv import attach 关联")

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
            "materials_count": len(materials),
        }
    }
    (pkg_dir / "metadata.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    echo_success(f"发布包已生成: {pkg_dir}")


def _export_review(ws: Workspace, out_dir: Path, ts: str, fmt: str,
                 account=None, column=None, date_from=None, date_to=None,
                 use_publish_date=False):
    scripts = _filter_scripts(ws, account=account, column=column,
                               date_from=date_from, date_to=date_to,
                               use_publish_date=use_publish_date)

    rows = []
    all_kw = Counter()
    total_views = 0
    total_likes = 0

    for script in scripts:
        col = ws.get_column(script.column)
        acc_name = col.account if col else "-"
        latest_stats = ws.list_stats_latest(script_id=script.id)
        for st in latest_stats:
            for kw in st.comment_keywords:
                all_kw[kw["keyword"]] += kw.get("count", 1)
            total_views += st.views
            total_likes += st.likes
        views = sum(s.views for s in latest_stats)
        avg_comp = sum(s.completion_rate for s in latest_stats) / len(latest_stats) if latest_stats else 0
        sched = ws.get_schedule(script.id)
        pub_date = sched.publish_date if sched else "-"
        rows.append({
            "标题": script.title,
            "账号": acc_name,
            "栏目": script.column,
            "发布日期": pub_date,
            "播放量": views,
            "平均完播率": f"{avg_comp:.1f}%",
            "点赞": sum(s.likes for s in latest_stats),
            "评论": sum(s.comments for s in latest_stats),
            "素材数": len(script.materials),
            "导入时间": script.imported_at[:10],
        })

    summary = {
        "作品数": len(rows),
        "过滤条件": {
            "账号": account or "全部",
            "栏目": column or "全部",
            "起始日期": date_from or "不限",
            "结束日期": date_to or "不限",
            "日期维度": "发布日期" if use_publish_date else "导入日期",
        },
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
            if rows:
                writer.writeheader()
                writer.writerows(rows)
        sum_path = out_dir / f"review_summary_{ts}.json"
        sum_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        path = out_dir / f"review_{ts}.md"
        content = "# 复盘报告\n\n"
        content += f"- 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        fc = summary["过滤条件"]
        content += f"- 过滤: 账号={fc['账号']} 栏目={fc['栏目']} 日期={fc['起始日期']}~{fc['结束日期']} ({fc['日期维度']})\n"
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


def _generate_topics_from_history(ws, count, column=None, account=None):
    """根据历史内容稳定生成指定数量的选题，关键词再多也不崩溃。"""
    scripts = ws.list_scripts()
    if column:
        scripts = [s for s in scripts if s.column == column]
    if account:
        scripts = [s for s in scripts if
                   ws.get_column(s.column) and ws.get_column(s.column).account == account]

    all_text = " ".join(s.title + " " + s.summary + " " + s.content[:500] for s in scripts)

    try:
        kws_full = extract_keywords(all_text, top_k=max(count * 3, 20))
    except Exception:
        kws_full = []

    kws = kws_full[:max(count * 2)] if kws_full else ["知识分享", "入门教程", "实用技巧"]

    templates = [
        "{}入门指南", "{}深度解析", "{}常见误区",
        "{}实战技巧", "{}避坑指南", "{}核心原理",
        "如何高效学习{}", "{}最佳实践", "从0到1学{}",
        "{}小白入门", "3分钟搞懂{}", "{}进阶路线"
    ]

    topics = []
    tmpl_iter = cycle(templates)

    i = 0
    used_titles = set()
    attempts = 0
    max_attempts = count * 10

    while len(topics) < count and attempts < max_attempts:
        attempts += 1
        kw = kws[i % len(kws)]
        tmpl = next(tmpl_iter)
        try:
            title = tmpl.format(kw)
        except Exception:
            title = f"{kw}分享"
        if title not in used_titles:
            used_titles.add(title)
            tag = kw
            try:
                t = ws.create_topic(
                    title=title,
                    description="基于历史内容自动推荐选题",
                    priority="high" if i < count // 3 else "medium",
                    tags=[tag]
                )
                topics.append(t)
            except Exception:
                    pass
        i += 1

    if len(topics) < count:
        fallback_templates = [
            "行业热点解读", "读者问答精选", "每周知识速递",
            "常见问题解答", "实战案例分享"
        ]
        for j, ft in enumerate(fallback_templates):
            if len(topics) >= count:
                break
            try:
                t = ws.create_topic(title=ft, description="通用选题", priority="medium", tags=[])
                topics.append(t)
            except Exception:
                pass

    return topics[:count]


def _export_topics(ws: Workspace, out_dir: Path, ts: str, fmt: str,
                 count: int, column=None, account=None):
    existing = ws.list_topics(status="pending")

    if len(existing) < count:
        need = count - len(existing)
        try:
            extra = _generate_topics_from_history(ws, need, column=column, account=account)
            existing = existing + extra
            echo_info(f"基于历史内容补充生成 {len(extra)} 个推荐选题")
        except Exception as e:
            echo_warning(f"自动生成选题异常: {e}，使用现有选题")

    if not existing:
        echo_warning("暂无选题，也无法生成推荐")
        return

    existing = sorted(existing, key=lambda t: {"high": 0, "medium": 1, "low": 2}.get(t.priority, 3))[:count]

    rows = []
    for t in existing:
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
        content += f"- 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        if column or account:
            content += f"- 过滤: 账号={account or '全部'} 栏目={column or '全部'}\n"
        content += "\n"
        for r in rows:
            stars = {"high": "[***]", "medium": "[**]", "low": "[*]"}.get(r["优先级"], "[*]")
            content += f"## {stars} {r['标题']}\n\n"
            if r["描述"]:
                content += f"{r['描述']}\n\n"
            if r["标签"]:
                content += f"标签: {r['标签']}\n\n"
        path.write_text(content, encoding="utf-8")

    echo_info(f"选题列表已导出: {path} ({len(rows)} 个选题)")
