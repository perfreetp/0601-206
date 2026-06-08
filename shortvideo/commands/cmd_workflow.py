import click
from datetime import datetime, timedelta
from pathlib import Path

from ..storage import Workspace
from ..models import Outline, OutlinePoint, Caption, Cover, CoverOption, Schedule
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, split_script_into_points, split_into_sentences,
    generate_cover_options, parse_date, parse_time, format_duration
)


@click.command("workflow")
@click.argument("script_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--title", "-t", required=True, help="脚本标题")
@click.option("--column", "-c", required=True, help="所属栏目")
@click.option("--summary", "-s", default="", help="脚本摘要")
@click.option("--duration", "-d", type=int, default=None, help="目标总时长秒，默认使用栏目配置")
@click.option("--chars-per-line", type=int, default=20, help="字幕每行字数")
@click.option("--cover-count", type=int, default=5, help="封面方案数")
@click.option("--publish-date", default=None, help="发布日期（默认明天）")
@click.option("--publish-time", default="19:00", help="发布时间")
@click.option("--platform", "-p", "platforms", multiple=True, help="发布平台，可多次指定")
@click.option("--non-interactive", "-y", is_flag=True, help="跳过所有确认，直接执行")
@click.pass_context
def workflow(ctx, script_file, title, column, summary, duration, chars_per_line,
             cover_count, publish_date, publish_time, platforms, non_interactive):
    """一键工作流：导入脚本→拆大纲→生成字幕→封面方案→排期草稿→待确认清单"""
    ws: Workspace = ctx.obj["workspace"]

    click.echo(click.style("\n========== 短视频发片工作流 ==========", fg="cyan", bold=True))

    col = ws.get_column(column)
    if col is None:
        echo_error(f"栏目不存在: {column}，请先运行 sv init 创建")
        return

    target_duration = duration or col.target_duration or 180

    if not non_interactive:
        click.echo()
        click.echo(click.style("工作流配置确认:", fg="yellow", bold=True))
        conf = [
            ["脚本文件", script_file],
            ["标题", title],
            ["栏目", f"{column} (账号: {col.account})"],
            ["目标时长", format_duration(target_duration)],
            ["发布时间", f"{publish_date or '明天'} {publish_time}"],
            ["平台", ", ".join(platforms) if platforms else "(未指定)"],
        ]
        click.echo(get_table(conf, ["项目", "值"]))
        if not click.confirm("\n是否开始执行?", default=True):
            echo_info("已取消")
            return

    results = {}
    errors = []

    # Step 1: Import script
    click.echo()
    click.echo(click.style("[1/5] 导入脚本...", fg="cyan", bold=True))
    try:
        script = ws.import_script_file(script_file, title, column, summary)
        results["script"] = script
        echo_success(f"脚本已导入: {script.id} ({len(script.content)}字)")
    except Exception as e:
        echo_error(f"导入脚本失败: {e}")
        return

    # Step 2: Generate outline
    click.echo()
    click.echo(click.style("[2/5] 拆分讲点和时间轴...", fg="cyan", bold=True))
    try:
        raw_points = split_script_into_points(script.content, target_duration)
        points = [OutlinePoint(**p) for p in raw_points]
        total = sum(p.end_time - p.start_time for p in points)
        ol = Outline(script_id=script.id, points=points, total_duration=total)
        ws.save_outline(ol)
        results["outline"] = ol
        echo_success(f"大纲已生成: {len(points)} 个讲点，总时长 {format_duration(total)}")
    except Exception as e:
        errors.append(f"大纲生成: {e}")
        echo_error(f"大纲生成失败: {e}")

    # Step 3: Generate captions
    click.echo()
    click.echo(click.style("[3/5] 生成字幕...", fg="cyan", bold=True))
    try:
        sentences = split_into_sentences(script.content)
        lines = []
        idx = 0
        current_time = 0.0
        for sent in sentences:
            if len(sent) <= chars_per_line:
                chunks = [sent]
            else:
                chunks = [sent[i:i+chars_per_line] for i in range(0, len(sent), chars_per_line)]
            for chunk in chunks:
                dur = max(2.5, len(chunk) * 0.15)
                line_l = type('X', (), {})()
                from ..models import CaptionLine
                lines.append(CaptionLine(
                    index=idx, start_time=current_time, end_time=current_time + dur,
                    text=chunk, original_text=chunk
                ))
                current_time += dur
                idx += 1
        cap = Caption(script_id=script.id, lines=lines)
        ws.save_caption(cap)
        results["caption"] = cap
        echo_success(f"字幕已生成: {len(lines)} 条，总时长 {current_time:.1f} 秒")
    except Exception as e:
        errors.append(f"字幕生成: {e}")
        echo_error(f"字幕生成失败: {e}")

    # Step 4: Generate cover options
    click.echo()
    click.echo(click.style("[4/5] 生成封面方案...", fg="cyan", bold=True))
    try:
        opts_data = generate_cover_options(title, summary, cover_count)
        opts = [CoverOption(**d) for d in opts_data]
        if opts:
            opts[0].is_selected = True
        cv = Cover(script_id=script.id, options=opts)
        ws.save_cover(cv)
        results["cover"] = cv
        echo_success(f"封面方案已生成: {len(opts)} 个（默认选中方案#1）")
    except Exception as e:
        errors.append(f"封面生成: {e}")
        echo_error(f"封面生成失败: {e}")

    # Step 5: Create schedule draft
    click.echo()
    click.echo(click.style("[5/5] 创建排期草稿...", fg="cyan", bold=True))
    try:
        if not publish_date:
            pub_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        else:
            pub_date = parse_date(publish_date)
        pub_time = parse_time(publish_time)

        sched = Schedule(
            script_id=script.id,
            publish_date=pub_date,
            publish_time=pub_time,
            platforms=list(platforms),
            reminder=True,
            reminder_hours_before=24,
            status="draft",
            notes="工作流自动生成的排期草稿，请确认后改为 scheduled"
        )
        ws.save_schedule(sched)
        results["schedule"] = sched
        echo_success(f"排期草稿已创建: {pub_date} {pub_time}（状态=draft，确认后请修改）")
    except Exception as e:
        errors.append(f"排期创建: {e}")
        echo_error(f"排期创建失败: {e}")

    # Final: checklist
    click.echo()
    click.echo(click.style("========== 待确认清单 ==========", fg="green", bold=True))
    click.echo()

    checklist = []
    script = results["script"]
    checklist.append(["脚本ID", script.id])
    checklist.append(["标题", script.title])
    checklist.append(["栏目", script.column])
    checklist.append(["字数", f"{len(script.content)}字"])

    if "outline" in results:
        ol = results["outline"]
        checklist.append(["讲点数", f"{len(ol.points)}个"])
        checklist.append(["总时长", format_duration(ol.total_duration)])
    else:
        checklist.append(["大纲", "[需手动处理]"])

    if "caption" in results:
        cap = results["caption"]
        checklist.append(["字幕", f"{len(cap.lines)}条 SRT"])
    else:
        checklist.append(["字幕", "[需手动处理]"])

    if "cover" in results:
        cv = results["cover"]
        selected = [o for o in cv.options if o.is_selected]
        sel_title = selected[0].title if selected else "(未选)"
        checklist.append(["封面方案", f"{len(cv.options)}套，当前选中: {sel_title[:20]}"])
    else:
        checklist.append(["封面", "[需手动处理]"])

    if "schedule" in results:
        s = results["schedule"]
        plats = "、".join(s.platforms) if s.platforms else "(未指定)"
        checklist.append(["排期", f"{s.publish_date} {s.publish_time} [{s.status}]"])
        checklist.append(["平台", plats])
    else:
        checklist.append(["排期", "[需手动处理]"])

    mats = ws.list_script_materials(script.id)
    checklist.append(["关联素材", f"{len(mats)} 个 (使用 sv import attach/material -s 添加)"])

    click.echo(get_table(checklist, ["项目", "内容"]))

    # Preview key info
    if "outline" in results:
        click.echo()
        click.echo(click.style("--- 大纲预览 ---", fg="yellow"))
        for p in results["outline"].points[:5]:
            click.echo(f"  {p.index+1}. [{format_duration(p.start_time)}-{format_duration(p.end_time)}] {p.title}")

    if "cover" in results:
        click.echo()
        click.echo(click.style("--- 封面方案 ---", fg="yellow"))
        for o in results["cover"].options[:3]:
            mark = " [*已选]" if o.is_selected else ""
            click.echo(f"  {o.id.replace('cover_', '#')}. {o.title} | {o.subtitle}{mark}")

    if errors:
        click.echo()
        echo_warning(f"有 {len(errors)} 个步骤出现异常，可能需要手动处理:")
        for e in errors:
            click.echo(f"  - {e}")

    click.echo()
    click.echo(click.style("下一步建议:", fg="cyan", bold=True))
    click.echo(f"  1. 查看脚本素材:   sv import list -s {script.id}")
    click.echo(f"  2. 关联素材:       sv import material xxx.jpg --type image -s {script.id}")
    click.echo(f"  3. 调整字幕:       sv caption -s {script.id} --fix --export-srt captions.srt")
    click.echo(f"  4. 改封面:         sv cover -s {script.id} --select 2")
    click.echo(f"  5. 确认排期:       sv schedule -s {script.id} --date +2d --status scheduled")
    click.echo(f"  6. 导出发布包:     sv export -t package -s {script.id}")
    click.echo()
    echo_success("工作流完成！请逐项确认后发布")
