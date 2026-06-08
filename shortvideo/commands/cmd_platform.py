import click
from pathlib import Path
import json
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


@platform.command("clone", help="把某平台配置复制到另一个平台（可再微调）")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--from", "src_platform", required=True,
              type=click.Choice(PLATFORM_CHOICES), help="源平台")
@click.option("--to", "dst_platforms", multiple=True, required=True,
              type=click.Choice(PLATFORM_CHOICES), help="目标平台，可多次指定")
@click.option("--override/--merge", default=True, help="--override 覆盖目标平台 / --merge 只填空字段（默认覆盖）")
@click.pass_context
def platform_clone(ctx, script_id, src_platform, dst_platforms, override):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    src = ws.get_platform_package(script_id, src_platform)
    if not src:
        echo_error(f"源平台 {src_platform} 尚未配置，无法复制")
        return
    for dst_platform in dst_platforms:
        if override:
            dst = PlatformPackage(
                script_id=script_id, platform=dst_platform,
                title=src.title, description=src.description,
                tags=list(src.tags), caption_file=src.caption_file,
                materials=[PlatformMaterial(material_id=m.material_id, usage=m.usage)
                           for m in src.materials],
                notes=src.notes
            )
        else:
            dst = ws.get_or_create_platform_package(script_id, dst_platform)
            if not dst.title and src.title:
                dst.title = src.title
            if not dst.description and src.description:
                dst.description = src.description
            if not dst.tags and src.tags:
                dst.tags = list(src.tags)
            if not dst.caption_file and src.caption_file:
                dst.caption_file = src.caption_file
            existing_ids = {m.material_id for m in dst.materials}
            for m in src.materials:
                if m.material_id not in existing_ids:
                    dst.materials.append(PlatformMaterial(material_id=m.material_id, usage=m.usage))
            if not dst.notes and src.notes:
                dst.notes = src.notes
        ws.save_platform_package(dst)
        echo_success(f"已从 {src_platform} 复制到 {dst_platform}" + ("（覆盖模式）" if override else "（合并模式）"))
        _print_package(ws, dst)


@platform.command("batch", help="从 JSON/YAML 模板文件批量设置多条脚本的多平台配置")
@click.option("--file", "-f", "template_file", required=True,
              type=click.Path(exists=True, dir_okay=False),
              help="模板文件 (JSON 或 YAML)")
@click.option("--dry-run", is_flag=True, help="只预览不写入")
@click.pass_context
def platform_batch(ctx, template_file, dry_run):
    ws: Workspace = ctx.obj["workspace"]
    path = Path(template_file)
    raw = path.read_text(encoding="utf-8")
    try:
        import yaml
        try:
            data = yaml.safe_load(raw)
        except Exception:
            data = json.loads(raw)
    except ImportError:
        try:
            data = json.loads(raw)
        except Exception as e:
            echo_error(f"模板解析失败（未安装 PyYAML 且不是合法 JSON）: {e}")
            return
    except Exception as e:
        echo_error(f"模板解析失败: {e}")
        return

    if not isinstance(data, list):
        echo_error("模板顶层必须是数组，每一项包含 script_id 和 platforms 配置")
        return

    total_ok = 0
    for idx, item in enumerate(data, 1):
        sid = item.get("script_id")
        if not sid or not ws.get_script(sid):
            echo_warning(f"第 {idx} 项脚本无效或不存在，跳过: {sid}")
            continue
        platforms_cfg = item.get("platforms", {})
        if not isinstance(platforms_cfg, dict):
            echo_warning(f"第 {idx} 项 platforms 必须是字典，跳过")
            continue
        for pl_name, pl_cfg in platforms_cfg.items():
            if pl_name not in PLATFORM_CHOICES:
                echo_warning(f"脚本 {sid} 的平台 {pl_name} 不合法，跳过")
                continue
            pkg = ws.get_or_create_platform_package(sid, pl_name)
            if "title" in pl_cfg:
                pkg.title = str(pl_cfg["title"])
            if "description" in pl_cfg:
                pkg.description = str(pl_cfg["description"])
            if "tags" in pl_cfg and isinstance(pl_cfg["tags"], list):
                pkg.tags = [str(t) for t in pl_cfg["tags"]]
            if "caption_file" in pl_cfg:
                cap_path = Path(pl_cfg["caption_file"])
                if not cap_path.is_absolute():
                    cap_path = path.parent / cap_path
                pkg.caption_file = str(cap_path)
            if "notes" in pl_cfg:
                pkg.notes = str(pl_cfg["notes"])
            if "materials" in pl_cfg and isinstance(pl_cfg["materials"], list):
                mat_ids = {m.id for m in ws.list_script_materials(sid)}
                pkg.materials = []
                for m_cfg in pl_cfg["materials"]:
                    mid = m_cfg.get("material_id")
                    usage = m_cfg.get("usage", "required")
                    if not mid or mid not in mat_ids:
                        echo_warning(f"脚本 {sid} 的素材 {mid} 不存在或未关联，跳过")
                        continue
                    if usage not in USAGE_CHOICES:
                        usage = "required"
                    pkg.materials.append(PlatformMaterial(material_id=mid, usage=usage))
            if dry_run:
                echo_info(f"[DRY] {sid} / {pl_name}: title='{pkg.title[:20]}...' tags={pkg.tags} mats={len(pkg.materials)}")
            else:
                ws.save_platform_package(pkg)
                total_ok += 1
    if dry_run:
        echo_success(f"预览完成，共 {len(data)} 项")
    else:
        echo_success(f"批量设置完成，共写入 {total_ok} 条平台配置")

