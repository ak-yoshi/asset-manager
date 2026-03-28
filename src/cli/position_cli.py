"""CLI commands for position management."""
from pathlib import Path

import click
from sqlalchemy.orm import Session

from src.services.csv_import_service import CsvImportService
from src.services.exceptions import AssetManagerError, HeaderValidationError, RowImportError
from src.services.position_service import PositionService


@click.group("position")
def position_cli() -> None:
    """Manage job positions."""


@position_cli.command("create")
@click.argument("name")
@click.option("--admin", "is_admin", is_flag=True, default=False, help="Mark as admin position.")
@click.pass_context
def create_position(ctx: click.Context, name: str, is_admin: bool) -> None:
    """Create a new position with the given NAME."""
    session: Session = ctx.obj["session"]
    try:
        pos = PositionService.create(session, name, is_admin)
        click.echo(f"Created position: id={pos.id}, name='{pos.name}', is_admin={pos.is_admin}")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@position_cli.command("list")
@click.pass_context
def list_positions(ctx: click.Context) -> None:
    """List all positions."""
    session: Session = ctx.obj["session"]
    positions = PositionService.list_all(session)
    if not positions:
        click.echo("No positions found.")
        return
    click.echo(f"{'ID':<6} {'Name':<30} {'Admin'}")
    click.echo("-" * 50)
    for p in positions:
        click.echo(f"{p.id:<6} {p.name:<30} {p.is_admin}")


@position_cli.command("update")
@click.argument("position_id", type=int)
@click.option("--name", default=None, help="New position name.")
@click.option("--admin/--no-admin", "is_admin", default=None, help="Set admin flag.")
@click.pass_context
def update_position(
    ctx: click.Context,
    position_id: int,
    name: str | None,
    is_admin: bool | None,
) -> None:
    """Update a position identified by POSITION_ID."""
    session: Session = ctx.obj["session"]
    try:
        pos = PositionService.update(session, position_id, name=name, is_admin=is_admin)
        click.echo(f"Updated position: id={pos.id}, name='{pos.name}', is_admin={pos.is_admin}")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@position_cli.command("delete")
@click.argument("position_id", type=int)
@click.confirmation_option(prompt="Are you sure you want to delete this position?")
@click.pass_context
def delete_position(ctx: click.Context, position_id: int) -> None:
    """Delete a position by POSITION_ID."""
    session: Session = ctx.obj["session"]
    try:
        PositionService.delete(session, position_id)
        click.echo(f"Deleted position id={position_id}.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@position_cli.command("import")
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
def import_positions(ctx: click.Context, csv_path: Path, operator: str, overwrite: bool) -> None:
    """Import positions from a CSV file."""
    from src.services.csv_import_service import ImportMode
    session: Session = ctx.obj["session"]
    mode = ImportMode.OVERWRITE if overwrite else ImportMode.APPEND
    try:
        result = CsvImportService.import_positions(session, csv_path, mode=mode)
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
