import click
import json

from ..storage import Workspace
from ..models import Outline, OutlinePoint
from ..utils import (
    echo_success, echo_error, echo_info,
    get_table, format_duration, split_script_into_points
)


@click.command()
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--duration", "-d", type=int, default=None, help="目标总时长（秒），默认使用栏目配置")
@click.option("--edit", "-e", is_flag=True, help="进入交互编辑模式")
@click.option("--output", "-o", type=click.Path(dir_okay=False), help="输出到JSON文件")
@click.pass_context
def outline(ctx, script_id, duration, edit, output):
    """拆分讲点和时间轴"""
    ws: Workspace = ctx.obj["workspace"]

    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return

    col = ws.get_column(script.column)
    target_duration = duration or (col.target_duration if col else 300)

    raw_points = split_script_into_points(script.content, target_duration)
    points = [OutlinePoint(**p) for p in raw_points]
    total = sum(p.end_time - p.start_time for p in points)

    ol = Outline(script_id=script_id, points=points, total_duration=total)
    ws.save_outline(ol)
    echo_success(f"已生成大纲，共 {len(points)} 个讲点，总时长 {format_duration(total)}")

    data = []
    for p in points:
        dur = p.end_time - p.start_time
        kws = "、".join(p.key_words[:3]) if p.key_words else "-"
        data.append([
            p.index + 1,
            p.title,
            f"{format_duration(p.start_time)} - {format_duration(p.end_time)}",
            format_duration(dur),
            kws
        ])
    click.echo()
    click.echo(get_table(data, ["序号", "讲点", "时间段", "时长", "关键词"]))

    if edit:
        click.echo("\n" + click.style("交互编辑模式", fg="yellow", bold=True))
        for i, p in enumerate(ol.points):
            click.echo(f"\n讲点 {i+1}: {p.title}")
            new_title = click.prompt(f"  标题（回车保持）", default=p.title, show_default=False)
            new_start = click.prompt(f"  开始时间（秒）", default=p.start_time, type=int, show_default=True)
            new_end = click.prompt(f"  结束时间（秒）", default=p.end_time, type=int, show_default=True)
            kw_input = click.prompt(f"  关键词（逗号分隔，回车保持）",
                                    default=",".join(p.key_words), show_default=False)
            p.title = new_title
            p.start_time = new_start
            p.end_time = new_end
            p.key_words = [k.strip() for k in kw_input.split(",") if k.strip()]
        ol.total_duration = sum(p.end_time - p.start_time for p in ol.points)
        ws.save_outline(ol)
        echo_success("大纲已更新")

    if output:
        import json as _json
        with open(output, "w", encoding="utf-8") as f:
            _json.dump(ol.to_dict(), f, ensure_ascii=False, indent=2)
        echo_success(f"已导出到 {output}")
