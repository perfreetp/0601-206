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
@click.option("--strict/--no-strict", default=False,
              help="严格模式：发布包复核未完成时只导出待处理清单，不生成正式包")
@click.pass_context
def export(ctx, export_type, script_id, output, account, column, date_from,
            date_to, use_publish_date, fmt, topic_count, strict):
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
            _export_package(ws, script_id, out_dir, timestamp, strict=strict)
        else:
            scripts = _filter_scripts(ws, account=account, column=column,
                                       date_from=date_from, date_to=date_to,
                                       use_publish_date=use_publish_date)
            if not scripts:
                echo_warning("没有符合过滤条件的脚本可导出发布包，请提供 --script-id 或放宽过滤条件")
            else:
                echo_info(f"找到 {len(scripts)} 个脚本匹配条件，批量导出发布包")
                for s in scripts:
                    _export_package(ws, s.id, out_dir, timestamp, strict=strict)

    if export_type in ("review", "all"):
        _export_review(ws, out_dir, timestamp, fmt, account, column, date_from, date_to,
                     use_publish_date)

    if export_type in ("topics", "all"):
        _export_topics(ws, out_dir, timestamp, fmt, topic_count,
                       column, account, date_from, date_to, use_publish_date)

    echo_success(f"导出完成，输出目录: {out_dir}")


DEFAULT_PLATFORMS = ["douyin", "xiaohongshu", "bilibili", "kuaishou", "wechat"]

PLATFORM_LIMITS = {
    "douyin": {"title_len": 30, "desc_len": 200, "tags_max": 10, "label": "抖音"},
    "xiaohongshu": {"title_len": 20, "desc_len": 1000, "tags_max": 15, "label": "小红书"},
    "bilibili": {"title_len": 80, "desc_len": 2000, "tags_max": 10, "label": "B站"},
    "kuaishou": {"title_len": 30, "desc_len": 300, "tags_max": 10, "label": "快手"},
    "wechat": {"title_len": 64, "desc_len": 300, "tags_max": 5, "label": "视频号"},
}


def _truncate(text: str, max_len: int) -> str:
    if not text:
        return ""
    text = str(text)
    return text if len(text) <= max_len else text[:max_len - 3] + "..."


def _export_package(ws: Workspace, script_id: str, out_dir: Path, ts: str, strict: bool = False):
    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return

    review = ws.get_review(script_id)
    review_done = review.is_fully_approved() if review else False

    # 严格模式：未通过复核只导出待处理清单
    if strict and not review_done:
        pending = review.pending_items() if review else ["全部6项"]
        pending_dir = out_dir / f"pending_{script_id}_{ts}"
        pending_dir.mkdir(parents=True, exist_ok=True)
        lines = ["# 待处理清单（严格模式：复核未完成，正式包未生成）\n"]
        lines.append(f"脚本: {script.title} ({script.id})\n")
        lines.append(f"栏目: {script.column}\n")
        lines.append(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        lines.append(f"待处理项（{len(pending)}）: {', '.join(pending)}\n\n")
        lines.append("## 逐项状态\n\n")
        if review:
            status_map = {"approved": "[OK] 通过", "rejected": "[ERROR] 驳回", "pending": "[WARN] 待处理"}
            for it in review.items:
                lines.append(f"- **{it.name}**: {status_map.get(it.status, it.status)}")
                if it.comment:
                    lines.append(f"  - 备注: {it.comment}")
                if it.reviewer:
                    lines.append(f"  - 审核人: {it.reviewer}")
        else:
            lines.append("- 尚未开始复核，请使用 sv review approve -s <脚本ID> -i all")
        lines.append("\n## 下一步建议\n")
        lines.append("```bash\n")
        lines.append(f"sv review show -s {script_id}        # 查看复核进度\n")
        lines.append(f"sv review approve -s {script_id} -i all  # 一键全部通过\n")
        lines.append(f"sv export -t package -s {script_id} --strict  # 通过后重新导出正式包\n")
        lines.append("```\n")
        (pending_dir / "TODO.md").write_text("\n".join(lines), encoding="utf-8")
        echo_warning(f"[{script_id}] 严格模式：复核未完成，待处理 {len(pending)} 项，仅导出 TODO.md -> {pending_dir}")
        echo_info(f"待处理项: {', '.join(pending)}")
        return

    pkg_dir = out_dir / f"package_{script_id}_{ts}"
    pkg_dir.mkdir(parents=True, exist_ok=True)

    # 通用主文件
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

    # 复核状态导出
    review = ws.get_review(script_id)
    review_lines = ["# 发布复核清单\n"]
    review_lines.append(f"脚本: {script.title} ({script.id})\n")
    review_lines.append(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    if review:
        review_lines.append(f"复核总状态: {review.overall_status}\n\n")
        review_lines.append("| 项目 | 状态 | 备注 | 审核人 | 时间 |")
        review_lines.append("| --- | --- | --- | --- | --- |")
        status_map = {"approved": "[OK] 通过", "rejected": "[ERROR] 驳回",
                      "pending": "[WARN] 待处理"}
        for item in review.items:
            review_lines.append(
                f"| {item.name} | {status_map.get(item.status, item.status)} | "
                f"{item.comment or '-'} | {item.reviewer or '-'} | "
                f"{item.reviewed_at or '-'} |")
        if review.notes:
            review_lines.append(f"\n总备注: {review.notes}\n")
    else:
        review_lines.append("复核总状态: [WARN] 未开始复核\n")
        review_lines.append("\n全部项目待处理：script / outline / caption / cover / materials / schedule\n")
    if not review or not review.is_fully_approved():
        pending = review.pending_items() if review else ["全部6项"]
        review_lines.append(f"\n[WARN] 待处理项: {', '.join(pending)}\n")
        review_lines.append("请使用 `sv review approve -s <脚本ID> -i all` 完成复核后再发布\n")
    (pkg_dir / "review_checklist.md").write_text("\n".join(review_lines), encoding="utf-8")
    echo_info(f"[{script_id}] 已导出复核清单 review_checklist.md")

    # 素材总目录
    materials = ws.list_script_materials(script_id)
    materials_dir = pkg_dir / "materials"
    copied_paths = {}
    if materials:
        materials_dir.mkdir(exist_ok=True)
        for i, mat in enumerate(materials, 1):
            src = ws.base_path / mat.path
            if src.exists():
                safe_name = f"{mat.type}_{i:02d}_{src.name}"
                dst = materials_dir / safe_name
                shutil.copy2(src, dst)
                copied_paths[mat.id] = ("materials/" + safe_name, mat)

    # 全局素材清单（标注每平台的用途）
    manifest_lines = ["# 素材清单\n"]
    manifest_lines.append(f"脚本: {script.title}\n")
    manifest_lines.append(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    manifest_lines.append(f"素材总数: {len(materials)}\n\n")
    if materials:
        headers = ["编号", "ID", "类型", "描述", "标签", "文件名"]
        target_platforms = (sched.platforms if (sched and sched.platforms)
                            else DEFAULT_PLATFORMS)
        for pl in target_platforms:
            headers.append(PLATFORM_LIMITS.get(pl, {}).get("label", pl))
        manifest_lines.append("| " + " | ".join(headers) + " |")
        manifest_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        pkgs = {p.platform: p for p in ws.list_platform_packages(script_id=script_id)}
        for i, mat in enumerate(materials, 1):
            rel_name = copied_paths.get(mat.id, ("-", mat))[0]
            row = [str(i), mat.id, mat.type, mat.description or "-",
                   ", ".join(mat.tags) or "-", rel_name]
            for pl in target_platforms:
                usage = "备用"
                if pl in pkgs:
                    for pm in pkgs[pl].materials:
                        if pm.material_id == mat.id:
                            usage = "必带" if pm.usage == "required" else "推荐"
                            break
                row.append(usage)
            manifest_lines.append("| " + " | ".join(row) + " |")
    (pkg_dir / "materials_manifest.md").write_text(
        "\n".join(manifest_lines), encoding="utf-8"
    )
    if materials:
        echo_info(f"[{script_id}] 已导出 {len(materials)} 个素材 + 素材清单")
    else:
        echo_warning(f"[{script_id}] 该脚本暂无关联素材，使用 sv import material -s 或 sv import attach 关联")

    # 按平台分目录
    target_platforms = (sched.platforms if (sched and sched.platforms)
                        else DEFAULT_PLATFORMS)
    pkgs = {p.platform: p for p in ws.list_platform_packages(script_id=script_id)}
    selected_cover = None
    if cover and cover.options:
        selected_cover = next((o for o in cover.options if o.is_selected), cover.options[0])

    for pl in target_platforms:
        pl_dir = pkg_dir / pl
        pl_dir.mkdir(exist_ok=True)
        limits = PLATFORM_LIMITS.get(pl, {"title_len": 50, "desc_len": 300, "tags_max": 10, "label": pl})
        pkg_data = pkgs.get(pl)

        # 优先使用平台定制标题，其次封面标题，最后脚本标题
        title = ""
        if pkg_data and pkg_data.title:
            title = pkg_data.title
        elif selected_cover:
            title = selected_cover.title
        if not title:
            title = script.title
        title = _truncate(title, limits["title_len"])

        description = ""
        if pkg_data and pkg_data.description:
            description = pkg_data.description
        else:
            description = script.summary or script.content[:limits["desc_len"]]
        description = _truncate(description, limits["desc_len"])

        tags = []
        if pkg_data and pkg_data.tags:
            tags = pkg_data.tags
        elif selected_cover and selected_cover.keywords:
            tags = selected_cover.keywords
        if not tags:
            try:
                tags = extract_keywords(script.title + " " + script.summary, top_k=5)
            except Exception:
                tags = []
        tags = tags[:limits["tags_max"]]

        publish_txt = []
        publish_txt.append(f"平台: {limits['label']} ({pl})")
        publish_txt.append(f"脚本ID: {script.id}")
        publish_txt.append(f"标题 ({limits['title_len']}字限制): {title}")
        publish_txt.append(f"简介 ({limits['desc_len']}字限制):")
        publish_txt.append(description)
        publish_txt.append("")
        publish_txt.append(f"标签 (最多{limits['tags_max']}个): {' '.join('#' + t for t in tags)}")
        if sched:
            publish_txt.append(f"建议发布时间: {sched.publish_date} {sched.publish_time}")
        if pkg_data and pkg_data.notes:
            publish_txt.append(f"备注: {pkg_data.notes}")
        (pl_dir / "publish.txt").write_text("\n".join(publish_txt), encoding="utf-8")

        # 平台定制字幕（优先平台字幕文件，否则通用）
        cap_used = False
        if pkg_data and pkg_data.caption_file:
            cap_src = Path(pkg_data.caption_file)
            if not cap_src.is_absolute():
                cap_src = ws.base_path / cap_src
            if cap_src.exists():
                dst = pl_dir / f"caption_{pl}{cap_src.suffix}"
                shutil.copy2(cap_src, dst)
                cap_used = True
        if not cap_used and caption:
            dst = pl_dir / f"caption_{pl}.srt"
            from .cmd_caption import _write_srt
            _write_srt(str(dst), caption.lines)

        # 平台素材清单 + 复制必带素材
        pl_mat_lines = [f"# {limits['label']} 素材清单\n"]
        pl_mat_lines.append(f"必带/推荐 列表（未标注的均为备用，可不传）\n\n")
        pl_mat_lines.append("| 编号 | ID | 类型 | 用途 | 描述 | 文件名 |")
        pl_mat_lines.append("| --- | --- | --- | --- | --- | --- |")
        pl_mats_dir = pl_dir / "materials"
        mat_counter = 0
        if materials and pkg_data:
            pl_mats_dir.mkdir(exist_ok=True)
            for pm in pkg_data.materials:
                if pm.material_id not in copied_paths:
                    continue
                mat_counter += 1
                rel_path, mat_obj = copied_paths[pm.material_id]
                src_full = pkg_dir / rel_path
                if src_full.exists():
                    dst = pl_mats_dir / src_full.name
                    shutil.copy2(src_full, dst)
                label_zh = "必带" if pm.usage == "required" else "推荐"
                pl_mat_lines.append(
                    f"| {mat_counter} | {pm.material_id} | {mat_obj.type} | {label_zh} | "
                    f"{mat_obj.description or '-'} | {src_full.name} |")
        if mat_counter == 0:
            pl_mat_lines.append("| - | - | - | - | 本平台未配置必带/推荐素材，可参考总目录 materials_manifest.md 备用素材 | - |")
        (pl_dir / "materials.md").write_text("\n".join(pl_mat_lines), encoding="utf-8")

        echo_info(f"[{script_id}] 已生成平台发布包: {pl}/  (标题/简介/标签/字幕/素材)")

    # 元数据
    review_done = review.is_fully_approved() if review else False
    meta = {
        "script_id": script.id,
        "title": script.title,
        "column": script.column,
        "exported_at": datetime.now().isoformat(),
        "review_approved": review_done,
        "pending_items": review.pending_items() if review else ["全部"],
        "platforms": target_platforms,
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
    if not review_done:
        echo_warning(f"[{script_id}] 复核未完成，待处理: {meta['pending_items']}")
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


def _generate_topics_from_history(ws, count, column=None, account=None,
                                  date_from=None, date_to=None, use_publish_date=False):
    """根据历史内容稳定生成指定数量的选题，关键词再多也不崩溃，支持日期过滤，大数量也能补满。
    严格模式：若指定了日期过滤但范围内无脚本，则只用通用模板生成，不得退回范围外脚本。"""
    scripts = _filter_scripts(ws, account=account, column=column,
                              date_from=date_from, date_to=date_to,
                              use_publish_date=use_publish_date)

    if scripts:
        all_text = " ".join(s.title + " " + s.summary + " " + s.content[:500] for s in scripts)
        try:
            kws_full = extract_keywords(all_text, top_k=max(count * 5, 50))
        except Exception:
            kws_full = []
        base_kws = kws_full[:max(count * 3, 20)] if kws_full else []
    else:
        base_kws = []

    if not base_kws:
        base_kws = [
            "知识分享", "入门教程", "实用技巧", "案例解析", "深度解读",
            "避坑指南", "效率提升", "学习方法", "行业洞察", "经验总结"
        ]

    templates = [
        "{}入门指南", "{}深度解析", "{}常见误区",
        "{}实战技巧", "{}避坑指南", "{}核心原理",
        "如何高效学习{}", "{}最佳实践", "从0到1学{}",
        "{}小白入门", "3分钟搞懂{}", "{}进阶路线",
        "{}速查表", "{}万字长文", "{}清单合集",
        "{}面试题精选", "{}案例分享", "{}趋势预测",
        "{}vs{}对比", "{}常见问题", "{}工具推荐",
        "{}书单推荐", "{}学习路径", "{}资源整理",
        "{}一期一会", "{}硬核科普", "{}保姆级教程"
    ]

    filler_templates = [
        "行业热点解读", "读者问答精选", "每周知识速递",
        "常见问题解答", "实战案例分享", "好书拆解",
        "工具测评", "趋势观察", "经验复盘", "认知升级",
        "效率工具", "读书笔记", "学习心得", "干货合集",
        "方法论总结", "踩坑记录", "最佳实践", "避坑清单",
        "新手友好", "进阶指南", "底层逻辑", "顶层思维",
        "案例复盘", "深度访谈", "数据说话", "每周一更",
        "专题合集", "系列连载", "合集整理", "年末盘点",
        "年中总结", "季度回顾", "月度精选", "每周速递",
        "每日一题", "知识点汇总", "FAQ合集", "术语词典",
        "图解系列", "一图看懂", "思维导图", "知识卡片",
        "速记手册", "清单体", "金句合集", "观点集锦",
        "播客文字稿", "直播回顾", "粉丝问答", "评论精选",
        "读者来稿", "投稿合集", "跨界观察", "人物访谈",
        "创业故事", "产品拆解", "运营复盘", "增长案例",
        "职场干货", "沟通技巧", "思考方法", "决策模型",
    ]

    topics = []
    tmpl_iter = cycle(templates)

    i = 0
    used_titles = set()
    attempts = 0
    max_attempts = max(count * 50, 2000)

    kw_pairs = []
    for a in base_kws:
        for b in base_kws:
            if a != b:
                kw_pairs.append((a, b))

    while len(topics) < count and attempts < max_attempts:
        attempts += 1
        try:
            if i < len(base_kws) * len(templates):
                kw = base_kws[i % len(base_kws)]
                tmpl = next(tmpl_iter)
                title = tmpl.format(kw)
            elif i < len(base_kws) * len(templates) + len(kw_pairs):
                idx = i - len(base_kws) * len(templates)
                a, b = kw_pairs[idx % len(kw_pairs)]
                title = f"{a}和{b}的关系"
            else:
                idx = i - len(base_kws) * len(templates) - len(kw_pairs)
                ft = filler_templates[idx % len(filler_templates)]
                suffix = f"（第{(idx // len(filler_templates)) + 1}期）" if idx >= len(filler_templates) else ""
                title = ft + suffix
        except Exception:
            title = f"知识分享第{i+1}期"

        if title not in used_titles:
            used_titles.add(title)
            try:
                tag = base_kws[i % len(base_kws)] if base_kws else "知识"
                priority = "high" if i < max(3, count // 5) else ("medium" if i < count * 2 // 3 else "low")
                t = ws.create_topic(
                    title=title,
                    description="基于历史内容自动推荐选题",
                    priority=priority,
                    tags=[tag] if base_kws else []
                )
                topics.append(t)
            except Exception:
                pass
        i += 1

    fallback_idx = 0
    while len(topics) < count:
        try:
            title = f"{filler_templates[fallback_idx % len(filler_templates)]} #{fallback_idx + 1}"
            if title not in used_titles:
                used_titles.add(title)
                t = ws.create_topic(
                    title=title,
                    description="自动补充选题",
                    priority="low",
                    tags=[]
                )
                topics.append(t)
        except Exception:
            pass
        fallback_idx += 1
        if fallback_idx > count * 10:
            break

    return topics[:count]


def _export_topics(ws: Workspace, out_dir: Path, ts: str, fmt: str,
                   count: int, column=None, account=None,
                   date_from=None, date_to=None, use_publish_date=False):
    existing = ws.list_topics(status="pending")
    # 按创建/发布日期严格过滤现有选题：有过滤条件时范围外一律丢弃
    if date_from or date_to:
        filtered = []
        effective_to = _inclusive_date_to(date_to) if date_to else None
        for t in existing:
            ref = t.created_at[:10]
            if date_from and ref < date_from:
                continue
            if effective_to and ref >= effective_to:
                continue
            filtered.append(t)
        existing = filtered

    if len(existing) < count:
        need = count - len(existing)
        try:
            extra = _generate_topics_from_history(
                ws, need, column=column, account=account,
                date_from=date_from, date_to=date_to,
                use_publish_date=use_publish_date
            )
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
        content += f"- 数量: {len(rows)} 个\n"
        filters = []
        if account:
            filters.append(f"账号={account}")
        if column:
            filters.append(f"栏目={column}")
        if date_from or date_to:
            dim = "发布日期" if use_publish_date else "导入/创建日期"
            filters.append(f"日期={date_from or '不限'}~{date_to or '不限'} ({dim})")
        if filters:
            content += f"- 过滤: {'  '.join(filters)}\n"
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

