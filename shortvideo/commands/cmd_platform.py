import click
from pathlib import Path
from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_warning, echo_info, get_table
from ..models import PlatformMaterial, PlatformPackage

PLATFORM_CHOICES = ["douyin", "xiaohongshu", "bilibili", "kuaishou", "wechat"]
USAGE_CHOICES = ["required", "recommended", "optional"]


@click.group(help="平台定制发布包：设置各平台的标题/简介/标签/字幕/必带素材")
@click.pass_context
def platform(ctx):
    pass


def _print_package(ws: Workspace, pkg: PlatformPackage):
    echo_info(f"平台配置: {pkg.platform}  脚本: {pkg.script_id}")
    rows = [
        ["标题", pkg.title or "(未设置，导出时使用封面/脚本标题)"],
        ["简介", pkg.description or "(未设置)"],
        ["标签", ", ".join(pkg.tags) if pkg.tags else "(未设置)"],
        ["字幕文件", pkg.caption_file or "(未设置，导出时使用通用字幕)"],
        ["备注", pkg.notes or "-"],
    ]
    click.echo(get_table(rows, ["项", "值"]))
    mats = ws.list_script_materials(pkg.script_id)
    mat_map = {m.id: m for m in mats}
    if pkg.materials:
        mat_rows = []
        for pm in pkg.materials:
            m = mat_map.get(pm.material_id)
            name = m.description if m else "(素材已删除)"
            usage_zh = {"required": "必带", "recommended": "推荐", "optional": "备用"}.get(pm.usage, pm.usage)
            mat_rows.append([pm.material_id, usage_zh, name])
        click.echo(get_table(mat_rows, ["素材ID", "用途", "描述"]))
    else:
        echo_warning("未配置平台素材，导出时总素材清单中该平台全部标注为备用")


@platform.command("show", help="查看某脚本某平台（或全部平台）的定制配置")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--platform", "-p", "platforms", multiple=True,
              type=click.Choice(PLATFORM_CHOICES),
              help="平台，可多次指定；不指定则显示全部已配置的")
@click.pass_context
def platform_show(ctx, script_id, platforms):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    pkgs = ws.list_platform_packages(script_id=script_id)
    if platforms:
        pkgs = [p for p in pkgs if p.platform in platforms]
        for pl in platforms:
            if not any(p.platform == pl for p in pkgs):
                echo_info(f"平台 {pl} 尚未配置，使用默认值")
    if not pkgs:
        echo_warning("尚无平台定制配置")
        return
    for p in pkgs:
        _print_package(ws, p)


@platform.command("set", help="设置某脚本某平台的标题/简介/标签/字幕/备注")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--platform", "-p", required=True,
              type=click.Choice(PLATFORM_CHOICES), help="平台")
@click.option("--title", "-t", default=None, help="定制标题")
@click.option("--description", "-d", default=None, help="定制简介/描述")
@click.option("--tag", "-g", "tags", multiple=True, help="定制标签，可多次指定")
@click.option("--caption-file", "-c", default=None,
              type=click.Path(dir_okay=False), help="定制字幕文件路径 (.srt / .txt)")
@click.option("--notes", "-n", default=None, help="备注")
@click.option("--clear", is_flag=True, help="清空该平台配置恢复默认")
@click.pass_context
def platform_set(ctx, script_id, platform, title, description, tags,
                 caption_file, notes, clear):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    if clear:
        sid = f"{script_id}_{platform}"
        fp = ws.data_path / "platform_packages" / f"{sid}.json"
        if fp.exists():
            fp.unlink()
            echo_success(f"已清空 {platform} 配置")
        else:
            echo_warning(f"{platform} 本来就没有配置")
        return
    pkg = ws.get_or_create_platform_package(script_id, platform)
    if title is not None:
        pkg.title = title
    if description is not None:
        pkg.description = description
    if tags:
        pkg.tags = list(tags)
    if caption_file is not None:
        cap_path = Path(caption_file)
        if not cap_path.is_absolute():
            cap_path = Path.cwd() / cap_path
        if not cap_path.exists():
            echo_error(f"字幕文件不存在: {cap_path}")
            return
        pkg.caption_file = str(cap_path)
    if notes is not None:
        pkg.notes = notes
    ws.save_platform_package(pkg)
    echo_success(f"[{platform}] 配置已保存")
    _print_package(ws, pkg)


@platform.command("material", help="设置某平台某素材的用途（必带/推荐/备用）")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--platform", "-p", required=True,
              type=click.Choice(PLATFORM_CHOICES), help="平台")
@click.option("--material-id", "-m", "material_ids", multiple=True, required=True,
              help="素材ID，可多次指定")
@click.option("--usage", "-u", default="required",
              type=click.Choice(USAGE_CHOICES), help="用途")
@click.option("--remove", is_flag=True, help="从该平台中移除这些素材的用途配置（回退为备用）")
@click.pass_context
def platform_material(ctx, script_id, platform, material_ids, usage, remove):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    script_mats = {m.id for m in ws.list_script_materials(script_id)}
    for mid in material_ids:
        if mid not in script_mats:
            echo_warning(f"素材 {mid} 未关联到该脚本，请先 sv import attach -s {script_id} -m {mid}")
    pkg = ws.get_or_create_platform_package(script_id, platform)
    if remove:
        pkg.materials = [m for m in pkg.materials if m.material_id not in material_ids]
        echo_success(f"已从 {platform} 中移除 {len(material_ids)} 个素材用途配置")
    else:
        existing = {m.material_id: m for m in pkg.materials}
        for mid in material_ids:
            if mid in existing:
                existing[mid].usage = usage
            else:
                pkg.materials.append(PlatformMaterial(material_id=mid, usage=usage))
        usage_zh = {"required": "必带", "recommended": "推荐", "optional": "备用"}.get(usage, usage)
        echo_success(f"已在 {platform} 中标记 {len(material_ids)} 个素材为 {usage_zh}")
    ws.save_platform_package(pkg)
    _print_package(ws, pkg)
