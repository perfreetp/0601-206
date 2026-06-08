import click
from ..storage import Workspace
from ..utils import echo_success, echo_error, echo_warning, echo_info, get_table
from ..models import REVIEW_ITEMS


@click.group(help="发布复核：逐项确认脚本/大纲/字幕/封面/素材/排期")
@click.pass_context
def review(ctx):
    pass


def _print_review_status(ws: Workspace, script_id: str, verbose: bool = False):
    review = ws.get_or_create_review(script_id)
    script = ws.get_script(script_id)
    title = script.title if script else script_id
    rows = []
    for item in review.items:
        status_map = {"approved": "[OK]", "rejected": "[ERROR]", "pending": "[WARN]"}
        status_display = status_map.get(item.status, item.status)
        row = [item.name, status_display, item.comment or "-",
               item.reviewer or "-", item.reviewed_at or "-"]
        rows.append(row)
    echo_info(f"复核状态 - {title} ({script_id})")
    click.echo(get_table(rows, ["项目", "状态", "备注", "审核人", "时间"]))
    if review.is_fully_approved():
        echo_success(f"全部 {len(REVIEW_ITEMS)} 项已通过，可以导出发布包")
    else:
        pending = review.pending_items()
        echo_warning(f"还有 {len(pending)} 项待处理：{', '.join(pending)}")
    if verbose and review.notes:
        echo_info(f"总备注: {review.notes}")
    return review


@review.command("show", help="查看某脚本的复核状态")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--verbose", "-v", is_flag=True, help="显示详细信息")
@click.pass_context
def review_show(ctx, script_id, verbose):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    _print_review_status(ws, script_id, verbose)


@review.command("approve", help="通过某项（或全部）复核")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--item", "-i", "items", multiple=True,
              type=click.Choice(REVIEW_ITEMS + ["all"]),
              help=f"复核项目，可多次指定，可选: {', '.join(REVIEW_ITEMS)}, all")
@click.option("--comment", "-m", default="", help="备注")
@click.option("--reviewer", "-r", default="", help="审核人")
@click.pass_context
def review_approve(ctx, script_id, items, comment, reviewer):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    target_items = list(REVIEW_ITEMS) if "all" in items else list(items)
    if not target_items:
        echo_error("请通过 -i 指定复核项目，或使用 -i all")
        return
    for name in target_items:
        ok = ws.approve_item(script_id, name, comment=comment, reviewer=reviewer)
        if ok:
            echo_success(f"[{name}] 已通过")
        else:
            echo_error(f"[{name}] 设置失败")
    _print_review_status(ws, script_id)


@review.command("reject", help="驳回某项复核")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--item", "-i", "items", multiple=True,
              type=click.Choice(REVIEW_ITEMS), required=True,
              help=f"复核项目，可多次指定，可选: {', '.join(REVIEW_ITEMS)}")
@click.option("--comment", "-m", default="", help="驳回原因")
@click.option("--reviewer", "-r", default="", help="审核人")
@click.pass_context
def review_reject(ctx, script_id, items, comment, reviewer):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    for name in items:
        ok = ws.reject_item(script_id, name, comment=comment, reviewer=reviewer)
        if ok:
            echo_warning(f"[{name}] 已驳回")
        else:
            echo_error(f"[{name}] 设置失败")
    _print_review_status(ws, script_id)


@review.command("reset", help="重置某项复核为待处理")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--item", "-i", "items", multiple=True,
              type=click.Choice(REVIEW_ITEMS + ["all"]), required=True,
              help="复核项目，可多次指定，或 all")
@click.pass_context
def review_reset(ctx, script_id, items):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    target_items = list(REVIEW_ITEMS) if "all" in items else list(items)
    for name in target_items:
        ok = ws.reset_item(script_id, name)
        if ok:
            echo_info(f"[{name}] 已重置为待处理")
        else:
            echo_error(f"[{name}] 重置失败")
    _print_review_status(ws, script_id)


@review.command("note", help="添加/修改总备注")
@click.option("--script-id", "-s", required=True, help="脚本ID")
@click.option("--comment", "-m", required=True, help="备注内容")
@click.pass_context
def review_note(ctx, script_id, comment):
    ws: Workspace = ctx.obj["workspace"]
    if not ws.get_script(script_id):
        echo_error(f"脚本 {script_id} 不存在")
        return
    r = ws.get_or_create_review(script_id)
    r.notes = comment
    ws.save_review(r)
    echo_success("备注已更新")
    _print_review_status(ws, script_id, verbose=True)


@click.command(help="发布复核：快捷查看/确认，等同 sv review")
@click.option("--script-id", "-s", default=None, help="脚本ID")
@click.option("--approve", "-a", "approve_items", multiple=True,
              type=click.Choice(REVIEW_ITEMS + ["all"]),
              help="快捷通过指定项目")
@click.option("--verbose", "-v", is_flag=True, help="显示详情")
@click.pass_context
def approve(ctx, script_id, approve_items, verbose):
    ws: Workspace = ctx.obj["workspace"]
    if not script_id:
        echo_error("请通过 -s 指定脚本ID，或使用 sv review show -s ...")
        return
    if approve_items:
        ctx.invoke(review_approve, script_id=script_id, items=approve_items,
                   comment="", reviewer="")
    else:
        _print_review_status(ws, script_id, verbose)
