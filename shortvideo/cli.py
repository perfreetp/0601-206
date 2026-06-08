import os
import sys
import click

from .storage import Workspace
from .utils import echo_error

from .commands.cmd_init import init
from .commands.cmd_import import import_cmd
from .commands.cmd_outline import outline
from .commands.cmd_caption import caption
from .commands.cmd_cover import cover
from .commands.cmd_schedule import schedule
from .commands.cmd_stats import stats
from .commands.cmd_export import export
from .commands.cmd_workflow import workflow
from .commands.cmd_review import review, approve
from .commands.cmd_dashboard import dashboard, board
from .commands.cmd_calendar import calendar
from .commands.cmd_platform import platform
from .commands.cmd_publish import publish, queue


def _setup_encoding():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass


_setup_encoding()


@click.group(
    help="短视频平台知识类账号运营命令行工具\n\n"
         "用于在终端整理、编排和管理短视频发布材料。",
    context_settings={"help_option_names": ["-h", "--help"]}
)
@click.version_option(package_name="shortvideo-cli", prog_name="sv")
@click.option("--workspace", "-w", default=None,
              type=click.Path(file_okay=False, exists=False),
              help="工作区目录，默认为当前目录")
@click.pass_context
def cli(ctx, workspace):
    base_path = workspace or os.getcwd()
    ws = Workspace(base_path)
    ctx.obj = {"workspace": ws}


cli.add_command(init)
cli.add_command(import_cmd, name="import")
cli.add_command(outline)
cli.add_command(caption)
cli.add_command(cover)
cli.add_command(schedule)
cli.add_command(stats)
cli.add_command(export)
cli.add_command(workflow)
cli.add_command(workflow, name="plan")
cli.add_command(review)
cli.add_command(approve)
cli.add_command(dashboard)
cli.add_command(dashboard, name="board")
cli.add_command(calendar)
cli.add_command(platform)
cli.add_command(publish)
cli.add_command(queue)


def main():
    try:
        cli(standalone_mode=False)
    except RuntimeError as e:
        echo_error(str(e))
        sys.exit(1)
    except click.exceptions.ClickException as e:
        e.show()
        sys.exit(e.exit_code)


if __name__ == "__main__":
    main()
