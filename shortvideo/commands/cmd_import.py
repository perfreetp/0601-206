import click
from pathlib import Path

from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_info, get_table


@click.group()
def import_cmd():
    """导入脚本、图片和素材"""
    pass


@import_cmd.command("script")
@click.argument("file_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--title", "-t", required=True, help="脚本标题")
@click.option("--column", "-c", required=True, help="所属栏目")
@click.option("--summary", "-s", default="", help="脚本摘要")
@click.pass_context
def import_script(ctx, file_path, title, column, summary):
    """导入脚本文本文件"""
    ws: Workspace = ctx.obj["workspace"]
    try:
        col = ws.get_column(column)
        if col is None:
            echo_error(f"栏目不存在: {column}，请先运行 sv init 创建栏目")
            return
        script = ws.import_script_file(file_path, title, column, summary)
        echo_success(f"已导入脚本: {script.id} - {script.title}")
        echo_info(f"所属栏目: {script.column}，字数: {len(script.content)}")
    except Exception as e:
        echo_error(f"导入失败: {e}")


@import_cmd.command("material")
@click.argument("file_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--type", "mtype", required=True,
              type=click.Choice(["image", "video", "audio", "document", "other"]),
              help="素材类型")
@click.option("--description", "-d", default="", help="素材描述")
@click.option("--tag", "-t", "tags", multiple=True, help="素材标签，可多次指定")
@click.pass_context
def import_material(ctx, file_path, mtype, description, tags):
    """导入素材文件（图片、视频、音频等）"""
    ws: Workspace = ctx.obj["workspace"]
    try:
        mat = ws.import_material_file(file_path, mtype, description, list(tags))
        echo_success(f"已导入素材: {mat.id}")
        echo_info(f"类型: {mat.type}，路径: {mat.path}")
    except Exception as e:
        echo_error(f"导入失败: {e}")


@import_cmd.command("list")
@click.option("--type", "mtype", default=None, type=click.Choice(["script", "image", "video", "audio", "document", "other"]),
              help="按类型过滤")
@click.pass_context
def list_imports(ctx, mtype):
    """列出已导入的脚本和素材"""
    ws: Workspace = ctx.obj["workspace"]
    if mtype is None or mtype == "script":
        scripts = ws.list_scripts()
        if scripts:
            click.echo(click.style("\n=== 脚本列表 ===", fg="cyan", bold=True))
            data = [[s.id, s.title, s.column, f"{len(s.content)}字", s.imported_at[:10]]
                    for s in scripts]
            click.echo(get_table(data, ["ID", "标题", "栏目", "字数", "导入日期"]))
        else:
            echo_info("暂无脚本")

    if mtype != "script":
        mats = ws.list_materials(mtype)
        if mats:
            click.echo(click.style(f"\n=== 素材列表 ({mtype or '全部'}) ===", fg="cyan", bold=True))
            data = [[m.id, m.type, m.description or "-", m.path, m.imported_at[:10]]
                    for m in mats]
            click.echo(get_table(data, ["ID", "类型", "描述", "路径", "导入日期"]))
        else:
            echo_info("暂无素材")
