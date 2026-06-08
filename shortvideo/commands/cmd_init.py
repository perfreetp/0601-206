import click

from ..storage import Workspace
from ..models import Account, Column
from ..utils import echo_success, echo_error, echo_info, get_table


@click.command()
@click.option("--account", "-a", required=True, help="账号名称")
@click.option("--platform", "-p", required=True, help="平台名称，如 douyin、bilibili、xiaohongshu")
@click.option("--followers", "-f", type=int, default=0, help="粉丝数")
@click.option("--account-desc", default="", help="账号简介")
@click.option("--column", "-c", required=True, help="栏目名称")
@click.option("--column-desc", default="", help="栏目简介")
@click.option("--tags", "-t", multiple=True, help="栏目标签，可多次指定")
@click.option("--frequency", default="weekly", type=click.Choice(["daily", "weekly", "biweekly", "monthly"]),
              help="更新频率")
@click.option("--duration", type=int, default=300, help="目标时长（秒）")
@click.pass_context
def init(ctx, account, platform, followers, account_desc, column, column_desc, tags, frequency, duration):
    """初始化工作区并创建账号和栏目配置"""
    ws: Workspace = ctx.obj["workspace"]

    try:
        ws.initialize()
        echo_info("工作区已初始化")
    except Exception as e:
        echo_error(f"初始化失败: {e}")
        return

    acc = ws.get_account(account)
    if acc is None:
        acc = Account(name=account, platform=platform, followers=followers, description=account_desc)
        ws.save_account(acc)
        echo_success(f"已创建账号: {account} ({platform})")
    else:
        echo_info(f"账号已存在: {account}")

    col = ws.get_column(column)
    if col is None:
        col = Column(
            name=column,
            account=account,
            description=column_desc,
            tags=list(tags),
            frequency=frequency,
            target_duration=duration
        )
        ws.save_column(col)
        echo_success(f"已创建栏目: {column}")
    else:
        echo_info(f"栏目已存在: {column}")

    click.echo()
    data = [
        ["账号", acc.name, acc.platform, f"{acc.followers}粉丝"],
        ["栏目", col.name, f"更新:{col.frequency}", f"{col.target_duration}秒/期"]
    ]
    click.echo(get_table(data, ["类型", "名称", "属性1", "属性2"]))
