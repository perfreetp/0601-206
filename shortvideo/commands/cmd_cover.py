import click

from ..storage import Workspace
from ..models import Cover, CoverOption
from ..utils import echo_success, echo_error, echo_info, get_table, generate_cover_options


@click.command()
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--count", "-n", type=int, default=5, help="生成封面方案数量")
@click.option("--select", type=int, help="选择一个方案编号（从1开始）")
@click.option("--add", "-a", nargs=2, type=(str, str), multiple=True,
              metavar="<TITLE> <SUBTITLE>", help="手动添加封面方案")
@click.option("--list", "show_list", is_flag=True, help="只列出已有的封面方案")
@click.pass_context
def cover(ctx, script_id, count, select, add, show_list):
    """生成封面文案清单"""
    ws: Workspace = ctx.obj["workspace"]

    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return

    existing = ws.get_cover(script_id)

    if show_list:
        if existing is None:
            echo_info("暂无封面方案，请先生成")
            return
        _display_covers(existing.options)
        selected = [o for o in existing.options if o.is_selected]
        if selected:
            echo_info(f"\n已选方案: #{selected[0].id.replace('cover_', '')} - {selected[0].title}")
        return

    if existing:
        options = list(existing.options)
    else:
        options = []

    if add:
        for i, (t, s) in enumerate(add):
            opt = CoverOption(
                id=f"cover_{len(options) + 1}",
                title=t,
                subtitle=s,
                keywords=[]
            )
            options.append(opt)
        echo_success(f"已添加 {len(add)} 个手动方案")

    if not options:
        opts_data = generate_cover_options(script.title, script.summary, count)
        options = [CoverOption(**d) for d in opts_data]
        echo_success(f"已生成 {len(options)} 个封面方案")

    cv = Cover(script_id=script_id, options=options)

    if select is not None:
        if 1 <= select <= len(options):
            for i, o in enumerate(cv.options):
                o.is_selected = (i == select - 1)
            echo_success(f"已选择方案 #{select}")
        else:
            echo_error(f"选择编号超出范围 (1-{len(options)})")
            return

    ws.save_cover(cv)
    _display_covers(cv.options)


def _display_covers(options):
    data = []
    for o in options:
        mark = " [*]" if o.is_selected else ""
        kw = "、".join(o.keywords[:3]) if o.keywords else "-"
        data.append([
            o.id.replace("cover_", "#"),
            o.title,
            o.subtitle,
            kw,
            mark.strip()
        ])
    click.echo()
    click.echo(get_table(data, ["编号", "主标题", "副标题", "关键词", "选中"]))
