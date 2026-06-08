import click
from pathlib import Path

from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_info, echo_warning, get_table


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
@click.option("--script-id", "-s", default=None, help="导入时直接关联到脚本ID")
@click.pass_context
def import_material(ctx, file_path, mtype, description, tags, script_id):
    """导入素材文件（图片、视频、音频等）"""
    ws: Workspace = ctx.obj["workspace"]
    try:
        if script_id:
            script = ws.get_script(script_id)
            if script is None:
                echo_error(f"脚本不存在: {script_id}")
                return
        mat = ws.import_material_file(file_path, mtype, description, list(tags))
        echo_success(f"已导入素材: {mat.id}")
        echo_info(f"类型: {mat.type}，路径: {mat.path}")

        if script_id:
            ok = ws.attach_material_to_script(script_id, mat.id)
            if ok:
                echo_success(f"已关联到脚本: {script_id}")
            else:
                echo_error("关联失败")
    except Exception as e:
        echo_error(f"导入失败: {e}")


@import_cmd.command("attach")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--material-id", "-m", "material_ids", multiple=True, required=True,
              help="素材ID，可多次指定")
@click.pass_context
def attach_material(ctx, script_id, material_ids):
    """将已有素材关联到脚本"""
    ws: Workspace = ctx.obj["workspace"]
    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return
    ok_cnt = 0
    for mid in material_ids:
        if ws.attach_material_to_script(script_id, mid):
            ok_cnt += 1
            echo_success(f"已关联: {mid}")
        else:
            echo_error(f"素材不存在或关联失败: {mid}")
    echo_info(f"脚本 {script_id} 当前关联素材数: {len(ws.list_script_materials(script_id))}")


@import_cmd.command("detach")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--material-id", "-m", "material_ids", multiple=True, required=True,
              help="素材ID，可多次指定")
@click.pass_context
def detach_material(ctx, script_id, material_ids):
    """解除素材与脚本的关联"""
    ws: Workspace = ctx.obj["workspace"]
    script = ws.get_script(script_id)
    if script is None:
        echo_error(f"脚本不存在: {script_id}")
        return
    for mid in material_ids:
        if ws.detach_material_from_script(script_id, mid):
            echo_success(f"已解除关联: {mid}")
        else:
            echo_warning(f"未关联或失败: {mid}")
    echo_info(f"脚本 {script_id} 当前关联素材数: {len(ws.list_script_materials(script_id))}")


@import_cmd.command("list")
@click.option("--type", "mtype", default=None, type=click.Choice(["script", "image", "video", "audio", "document", "other"]),
              help="按类型过滤")
@click.option("--script-id", "-s", default=None, help="查看某脚本关联的素材")
@click.pass_context
def list_imports(ctx, mtype, script_id):
    """列出已导入的脚本和素材"""
    ws: Workspace = ctx.obj["workspace"]

    if script_id:
        script = ws.get_script(script_id)
        if script is None:
            echo_error(f"脚本不存在: {script_id}")
            return
        mats = ws.list_script_materials(script_id)
        click.echo(click.style(f"\n=== 脚本 {script.title} 关联素材 ===", fg="cyan", bold=True))
        if mats:
            data = [[m.id, m.type, m.description or "-", m.path, ", ".join(m.tags) or "-"]
                    for m in mats]
            click.echo(get_table(data, ["ID", "类型", "描述", "路径", "标签"]))
        else:
            echo_info("暂无关联素材，使用 sv import attach 或 sv import material -s 关联")
        return

    if mtype is None or mtype == "script":
        scripts = ws.list_scripts()
        if scripts:
            click.echo(click.style("\n=== 脚本列表 ===", fg="cyan", bold=True))
            data = [[s.id, s.title, s.column, f"{len(s.content)}字",
                     f"{len(s.materials)}素材", s.imported_at[:10]]
                    for s in scripts]
            click.echo(get_table(data, ["ID", "标题", "栏目", "字数", "素材", "导入日期"]))
        else:
            echo_info("暂无脚本")

    if mtype != "script":
        mats = ws.list_materials(mtype)
        if mats:
            click.echo(click.style(f"\n=== 素材列表 ({mtype or '全部'}) ===", fg="cyan", bold=True))
            data = [[m.id, m.type, m.description or "-", ", ".join(m.tags) or "-",
                     m.path, m.imported_at[:10]]
                    for m in mats]
            click.echo(get_table(data, ["ID", "类型", "描述", "标签", "路径", "导入日期"]))
        else:
            echo_info("暂无素材")
