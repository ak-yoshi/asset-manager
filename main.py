"""Entry point for the asset-manager CLI application."""
import sys
from pathlib import Path

import click

from src.cli.asset_cli import asset_cli
from src.cli.backup_cli import backup_cli
from src.cli.group_cli import group_cli
from src.cli.member_cli import member_cli
from src.cli.position_cli import position_cli
from src.db.session import create_engine_for, get_session, init_db

DEFAULT_DB_PATH = Path("data/app.db")


@click.group()
@click.option(
    "--db",
    "db_path",
    default=str(DEFAULT_DB_PATH),
    show_default=True,
    help="Path to the SQLite database file.",
    type=click.Path(dir_okay=False, path_type=Path),
)
@click.pass_context
def cli(ctx: click.Context, db_path: Path) -> None:
    """Asset Manager — personnel management CLI."""
    ctx.ensure_object(dict)
    engine = create_engine_for(db_path)
    init_db(engine)
    # Store the session factory context for subcommands
    ctx.obj["engine"] = engine

    # Open a single session for the lifetime of the command
    # (managed via the context's close callbacks)
    session_cm = get_session()
    session = session_cm.__enter__()
    ctx.obj["session"] = session

    def cleanup() -> None:
        exc_type, exc_val, exc_tb = sys.exc_info()
        session_cm.__exit__(exc_type, exc_val, exc_tb)

    ctx.call_on_close(cleanup)


cli.add_command(group_cli)
cli.add_command(position_cli)
cli.add_command(member_cli)
cli.add_command(asset_cli)
cli.add_command(backup_cli)

if __name__ == "__main__":
    cli()
