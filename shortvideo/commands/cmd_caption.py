import click

from ..storage import Workspace
from ..models import Caption, CaptionLine
from ..utils import (
    echo_success, echo_error, echo_info, echo_warning,
    get_table, split_into_sentences, detect_typos,
    format_srt_time, parse_srt_time
)


@click.command()
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--chars-per-line", type=int, default=20, help="每行最大字数")
@click.option("--seconds-per-line", type=float, default=3.0, help="每行平均时长（秒）")
@click.option("--from-srt", type=click.Path(exists=True, dir_okay=False), help="从SRT字幕文件导入")
@click.option("--export-srt", type=click.Path(dir_okay=False), help="导出SRT字幕文件")
@click.option("--check-typos/--no-check-typos", default=True, help="是否校对错别字")
@click.option("--fix", "-f", is_flag=True, help="自动修正错别字")
@click.pass_context
def caption(ctx, script_id, chars_per_line, seconds_per_line, from_srt, export_srt, check_typos, fix):
    """生成字幕并校对错字"""
    ws: Workspace = ctx.obj["workspace"]

    if from_srt:
        lines = _parse_srt(from_srt)
        script = ws.get_script(script_id)
        if script is None:
            echo_error(f"脚本不存在: {script_id}")
            return
        cap = Caption(script_id=script_id, lines=lines)
        ws.save_caption(cap)
        echo_success(f"已从 {from_srt} 导入 {len(lines)} 条字幕")
    else:
        script = ws.get_script(script_id)
        if script is None:
            echo_error(f"脚本不存在: {script_id}")
            return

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
                dur = max(seconds_per_line, len(chunk) * 0.15)
                line = CaptionLine(
                    index=idx,
                    start_time=current_time,
                    end_time=current_time + dur,
                    text=chunk,
                    original_text=chunk
                )
                lines.append(line)
                current_time += dur
                idx += 1

        cap = Caption(script_id=script_id, lines=lines)
        ws.save_caption(cap)
        echo_success(f"已生成 {len(lines)} 条字幕，总时长 {current_time:.1f} 秒")

    all_typos = []
    if check_typos:
        for line in cap.lines:
            typos = detect_typos(line.text)
            for pos, typo, suggestion in typos:
                all_typos.append((line.index + 1, typo, suggestion, line.text))
                if fix:
                    line.text = line.text[:pos] + suggestion.split("/")[0] + line.text[pos + len(typo):]
                    line.is_corrected = True

        if all_typos:
            if fix:
                echo_info(f"已自动修正 {len(all_typos)} 处疑似错字")
                ws.save_caption(cap)
            else:
                echo_warning(f"检测到 {len(all_typos)} 处疑似错字，建议使用 --fix 自动修正")
                data = [[t[0], t[1], t[2], t[3][:30]] for t in all_typos[:20]]
                click.echo(get_table(data, ["行号", "原字", "建议", "上下文"]))
                if len(all_typos) > 20:
                    echo_info(f"...还有 {len(all_typos) - 20} 处")
        else:
            echo_success("未检测到明显错别字")

    preview = cap.lines[:10]
    data = []
    for l in preview:
        mark = " *" if l.is_corrected else ""
        data.append([
            l.index + 1,
            f"{format_srt_time(l.start_time)} --> {format_srt_time(l.end_time)}",
            l.text[:30] + mark
        ])
    click.echo()
    click.echo(get_table(data, ["#", "时间轴", "字幕内容"]))

    if export_srt:
        _write_srt(export_srt, cap.lines)
        echo_success(f"已导出 SRT 到 {export_srt}")


def _parse_srt(path: str):
    text = open(path, encoding="utf-8").read()
    blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
    lines = []
    for i, block in enumerate(blocks):
        parts = block.split("\n")
        if len(parts) >= 3:
            time_line = parts[1]
            start_str, end_str = time_line.split("-->")
            start = parse_srt_time(start_str.strip())
            end = parse_srt_time(end_str.strip())
            content = "\n".join(parts[2:])
            lines.append(CaptionLine(
                index=i, start_time=start, end_time=end,
                text=content, original_text=content
            ))
    return lines


def _write_srt(path: str, lines):
    with open(path, "w", encoding="utf-8") as f:
        for l in lines:
            f.write(f"{l.index + 1}\n")
            f.write(f"{format_srt_time(l.start_time)} --> {format_srt_time(l.end_time)}\n")
            f.write(f"{l.text}\n\n")
