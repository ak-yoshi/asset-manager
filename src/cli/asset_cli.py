"""CLI commands for asset management."""
from __future__ import annotations

from pathlib import Path

import click
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.services.csv_import_service import CsvImportService
from src.services.asset_metadata_service import AssetMetadataService
from src.services.asset_service import AssetService
from src.services.exceptions import AssetManagerError, HeaderValidationError, NotFoundError, RowImportError


@click.group("asset")
def asset_cli() -> None:
    """Manage department assets."""


@asset_cli.command("create-table")
@click.option("--name", required=True, help="Asset table name (lowercase, alphanumeric + underscore).")
@click.option("--description", default=None, help="Optional description of this asset table.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def create_table(ctx: click.Context, name: str, description: str | None, operator: str) -> None:
    """Create a new user-defined asset table."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    try:
        record = AssetMetadataService.create_asset_table(
            session, engine, name, description=description, operator=operator
        )
        click.echo(f"Created asset table '{record.table_name}' (schema_version={record.schema_version}).")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@asset_cli.command("add")
@click.option("--table", required=True, help="Asset table name.")
@click.option("--asset-name", required=True, help="Name/label for the asset.")
@click.option("--auth-id", required=True, help="auth_id of the member the asset is assigned to.")
@click.option("--storage-location", default=None, help="Storage location.")
@click.option(
    "--identification-number",
    default=None,
    help="Identification number (alphanumeric and special characters allowed).",
)
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def add_asset(
    ctx: click.Context,
    table: str,
    asset_name: str,
    auth_id: str,
    storage_location: str | None,
    identification_number: str | None,
    operator: str,
) -> None:
    """Add a new asset record to an asset table."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    try:
        asset_id = AssetService.add(
            session,
            engine,
            table_name=table,
            asset_name=asset_name,
            auth_id=auth_id,
            storage_location=storage_location,
            identification_number=identification_number,
            operator=operator,
        )
        click.echo(f"Added asset id={asset_id} to table '{table}'.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@asset_cli.command("update")
@click.option("--table", required=True, help="Asset table name.")
@click.option("--asset-id", required=True, type=int, help="Asset record ID.")
@click.option("--asset-name", default=None, help="New asset name.")
@click.option("--storage-location", default=None, help="New storage location.")
@click.option("--auth-id", default=None, help="New auth_id to reassign this asset to.")
@click.option("--identification-number", default=None, help="New identification number.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def update_asset(
    ctx: click.Context,
    table: str,
    asset_id: int,
    asset_name: str | None,
    storage_location: str | None,
    auth_id: str | None,
    identification_number: str | None,
    operator: str,
) -> None:
    """Update fields on an existing asset record."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    fields: dict = {}
    if asset_name is not None:
        fields["asset_name"] = asset_name
    if storage_location is not None:
        fields["storage_location"] = storage_location
    if auth_id is not None:
        fields["auth_id"] = auth_id
    if identification_number is not None:
        fields["identification_number"] = identification_number
    if not fields:
        click.echo("No fields to update.", err=True)
        ctx.exit(1)
        return
    try:
        AssetService.update(session, engine, table_name=table, asset_id=asset_id, operator=operator, **fields)
        click.echo(f"Updated asset id={asset_id} in table '{table}'.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@asset_cli.command("upgrade-table")
@click.option("--name", required=True, help="Asset table name to upgrade.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def upgrade_table(ctx: click.Context, name: str, operator: str) -> None:
    """Add the identification_number column to an existing asset table (schema v1 -> v2)."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    try:
        record = AssetMetadataService.upgrade_table_schema(session, engine, name, operator=operator)
        click.echo(
            f"Asset table '{record.table_name}' upgraded to schema_version={record.schema_version}."
        )
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@asset_cli.command("delete")
@click.option("--table", required=True, help="Asset table name.")
@click.option("--asset-id", required=True, type=int, help="Asset record ID.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def delete_asset(ctx: click.Context, table: str, asset_id: int, operator: str) -> None:
    """Soft-delete an asset record."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    try:
        AssetService.soft_delete(session, engine, table_name=table, asset_id=asset_id, operator=operator)
        click.echo(f"Deleted asset id={asset_id} from table '{table}'.")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@asset_cli.command("list")
@click.option("--table", required=True, help="Asset table name.")
@click.option("--include-deleted", is_flag=True, default=False, help="Include soft-deleted assets.")
@click.pass_context
def list_assets(ctx: click.Context, table: str, include_deleted: bool) -> None:
    """List assets in an asset table."""
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    try:
        assets = AssetService.list_assets(session, engine, table_name=table, include_deleted=include_deleted)
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)
        return
    if not assets:
        click.echo("No assets found.")
        return
    for asset in assets:
        click.echo("-" * 60)
        for key, val in asset.items():
            click.echo(f"  {key:<20}: {val}")


@asset_cli.command("history")
@click.option("--table", required=True, help="Asset table name.")
@click.option("--asset-id", required=True, type=int, help="Asset record ID.")
@click.pass_context
def asset_history_cmd(ctx: click.Context, table: str, asset_id: int) -> None:
    """Show change history for an asset record."""
    session: Session = ctx.obj["session"]
    try:
        entries = AssetService.get_asset_history(session, table_name=table, asset_id=asset_id)
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)
        return
    if not entries:
        click.echo(f"No history found for asset id={asset_id} in table '{table}'.")
        return
    for entry in entries:
        click.echo(
            f"[{entry.operated_at}] {entry.field_name}: "
            f"{entry.old_value!r} -> {entry.new_value!r}  (by {entry.operator})"
        )


@asset_cli.command("import")
@click.argument("table_name")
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
def import_assets(ctx: click.Context, table_name: str, csv_path: Path, operator: str, overwrite: bool) -> None:
    """Import assets from a CSV file into TABLE_NAME."""
    from src.services.csv_import_service import ImportMode
    session: Session = ctx.obj["session"]
    engine: Engine = ctx.obj["engine"]
    mode = ImportMode.OVERWRITE if overwrite else ImportMode.APPEND
    try:
        result = CsvImportService.import_assets(session, engine, table_name, csv_path, operator=operator, mode=mode)
    except NotFoundError:
        click.echo(f"Asset table '{table_name}' does not exist.", err=True)
        ctx.exit(1)
        return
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