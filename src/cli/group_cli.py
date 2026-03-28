"""CLI commands for group management."""
from pathlib import Path

import click
from sqlalchemy.orm import Session

from src.services.csv_import_service import CsvImportService
from src.services.exceptions import AssetManagerError, HeaderValidationError, NotFoundError, RowImportError
from src.services.group_service import GroupService


@click.group("group")
def group_cli() -> None:
    """Manage organisational groups."""


@group_cli.command("create")
@click.argument("name")
@click.pass_context
def create_group(ctx: click.Context, name: str) -> None:
    """Create a new group with the given NAME."""
    session: Session = ctx.obj["session"]
    try:
        group = GroupService.create(session, name)
        click.echo(f"Created group: id={group.id}, name='{group.name}'")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@group_cli.command("list")
@click.pass_context
def list_groups(ctx: click.Context) -> None:
    """List all groups."""
    session: Session = ctx.obj["session"]
    groups = GroupService.list_all(session)
    if not groups:
        click.echo("No groups found.")
        return
    click.echo(f"{'ID':<6} {'Name'}")
    click.echo("-" * 40)
    for g in groups:
        click.echo(f"{g.id:<6} {g.name}")


@group_cli.command("rename")
@click.argument("group_id", type=int)
@click.argument("new_name")
@click.pass_context
def rename_group(ctx: click.Context, group_id: int, new_name: str) -> None:
    """Rename a group identified by GROUP_ID to NEW_NAME."""
    session: Session = ctx.obj["session"]
    try:
        group = GroupService.rename(session, group_id, new_name)
        click.echo(f"Renamed group {group_id} to '{group.name}'.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@group_cli.command("delete")
@click.argument("group_id", type=int)
@click.confirmation_option(prompt="Are you sure you want to delete this group?")
@click.pass_context
def delete_group(ctx: click.Context, group_id: int) -> None:
    """Delete a group by GROUP_ID."""
    session: Session = ctx.obj["session"]
    try:
        GroupService.delete(session, group_id)
        click.echo(f"Deleted group id={group_id}.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@group_cli.command("import")
@click.option(
    "--csv",
    "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file.",
)
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.option("--overwrite/--append", default=False, help="Overwrite existing records (default: append mode, error on conflict).")
@click.pass_context
def import_groups(ctx: click.Context, csv_path: Path, operator: str, overwrite: bool) -> None:
    """Import groups from a CSV file."""
    from src.services.csv_import_service import ImportMode
    session: Session = ctx.obj["session"]
    mode = ImportMode.OVERWRITE if overwrite else ImportMode.APPEND
    try:
        result = CsvImportService.import_groups(session, csv_path, mode=mode)
    except HeaderValidationError as exc:
        click.echo("CSV validation error:", err=True)
        click.echo("Missing required columns:", err=True)
        for col in exc.missing:
            click.echo(f"- {col}", err=True)
        ctx.exit(1)
        return
    except RowImportError as exc:
        click.echo(f"Import failed at row {exc.row_number}:", err=True)
        click.echo(f"Reason: {exc.reason}", err=True)
        ctx.exit(1)
        return
    click.echo("Import completed.")
    click.echo(f"Total rows: {result.total}")
    click.echo(f"Inserted: {result.inserted}")
    if result.updated:
        click.echo(f"Updated: {result.updated}")
    if result.skipped:
        click.echo(f"Skipped: {result.skipped}")
    click.echo(f"Failed: {result.failed}")
