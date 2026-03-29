"""CLI commands for database backup and restore."""
from pathlib import Path

import click
from sqlalchemy.engine import Engine

from src.db.session import create_engine_for, init_db, get_session
from src.services.backup_service import BackupService
from src.services.exceptions import BackupError


@click.group("backup")
def backup_cli() -> None:
    """Database backup and restore operations."""


@backup_cli.command("create")
@click.argument("output_path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def backup_create(ctx: click.Context, output_path: Path) -> None:
    """Create a backup of the current database to OUTPUT_PATH."""
    engine: Engine = ctx.obj["engine"]
    db_path = Path(engine.url.database)

    if not db_path.exists():
        click.echo("Database file not found.", err=True)
        ctx.exit(1)
        return

    if output_path.exists():
        click.confirm(
            "Backup file already exists.\nOverwrite?",
            default=False,
            abort=True,
        )

    try:
        BackupService.create_backup(db_path, output_path)
        click.echo("Backup completed successfully.")
        click.echo(f"Output: {output_path}")
    except BackupError as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@backup_cli.command("restore")
@click.argument("backup_file", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def backup_restore(ctx: click.Context, backup_file: Path) -> None:
    """Restore the database from BACKUP_FILE."""
    engine: Engine = ctx.obj["engine"]
    db_path = Path(engine.url.database)

    # Validate before prompting (fast-fail on obvious errors)
    if not backup_file.exists():
        click.echo(f"Error: Backup file not found: {backup_file}", err=True)
        ctx.exit(1)
        return

    click.echo("WARNING:")
    click.echo("Current database will be overwritten.")
    click.confirm("Continue?", default=False, abort=True)

    # Release SQLAlchemy connections before touching the file
    session = ctx.obj.get("session")
    if session is not None:
        session.close()
    engine.dispose()

    try:
        BackupService.restore_backup(db_path, backup_file)
    except BackupError as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)
        return

    # Re-initialise engine and session on the restored database
    new_engine = create_engine_for(db_path)
    init_db(new_engine)
    new_session_cm = get_session()
    new_session = new_session_cm.__enter__()

    ctx.obj["engine"] = new_engine
    ctx.obj["session"] = new_session

    def new_cleanup() -> None:
        import sys as _sys
        exc_type, exc_val, exc_tb = _sys.exc_info()
        new_session_cm.__exit__(exc_type, exc_val, exc_tb)

    ctx.call_on_close(new_cleanup)

    click.echo("Restore completed successfully.")
    click.echo("Database restarted.")
