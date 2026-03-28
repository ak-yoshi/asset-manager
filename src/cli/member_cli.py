"""CLI commands for member management."""
from pathlib import Path

import click
from sqlalchemy.orm import Session

from src.services.csv_import_service import CsvImportService
from src.services.exceptions import AssetManagerError, HeaderValidationError, RowImportError
from src.services.history_service import HistoryService
from src.services.member_service import MemberService, _UNSET


def _display_member(member) -> None:
    """Pretty-print a single member record."""
    click.echo(f"  auth_id         : {member.auth_id}")
    click.echo(f"  name            : {member.last_name} {member.first_name}")
    click.echo(f"  email           : {member.email}")
    click.echo(f"  group_id        : {member.group_id}")
    click.echo(f"  position_id     : {member.position_id}")
    click.echo(f"  supervisor      : {member.supervisor_auth_id or '(none)'}")
    click.echo(f"  created_at      : {member.created_at}")
    click.echo(f"  updated_at      : {member.updated_at}")


@click.group("member")
def member_cli() -> None:
    """Manage department members."""


@member_cli.command("create")
@click.option("--auth-id", required=True, help="Unified auth ID (unique).")
@click.option("--last-name", required=True, help="Family name.")
@click.option("--first-name", required=True, help="Given name.")
@click.option("--email", required=True, help="Email address.")
@click.option("--group-id", required=True, type=int, help="Group ID.")
@click.option("--position-id", required=True, type=int, help="Position ID.")
@click.option("--supervisor", "supervisor_auth_id", default=None, help="Supervisor auth ID.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def create_member(
    ctx: click.Context,
    auth_id: str,
    last_name: str,
    first_name: str,
    email: str,
    group_id: int,
    position_id: int,
    supervisor_auth_id: str | None,
    operator: str,
) -> None:
    """Create a new member."""
    session: Session = ctx.obj["session"]
    try:
        member = MemberService.create(
            session,
            auth_id=auth_id,
            last_name=last_name,
            first_name=first_name,
            email=email,
            group_id=group_id,
            position_id=position_id,
            supervisor_auth_id=supervisor_auth_id,
            operator=operator,
        )
        click.echo(f"Created member '{member.auth_id}':")
        _display_member(member)
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@member_cli.command("list")
@click.pass_context
def list_members(ctx: click.Context) -> None:
    """List all active members."""
    session: Session = ctx.obj["session"]
    members = MemberService.list_active(session)
    if not members:
        click.echo("No active members found.")
        return
    click.echo(f"{'Auth ID':<20} {'Name':<25} {'Email':<35} {'Group':<8} {'Position':<12} {'Supervisor'}")
    click.echo("-" * 115)
    for m in members:
        click.echo(
            f"{m.auth_id:<20} {m.last_name + ' ' + m.first_name:<25} "
            f"{m.email:<35} {m.group_id:<8} {m.position_id:<12} {m.supervisor_auth_id or '(none)'}"
        )


@member_cli.command("search")
@click.argument("query")
@click.pass_context
def search_members(ctx: click.Context, query: str) -> None:
    """Search active members by auth_id, name, or email."""
    session: Session = ctx.obj["session"]
    members = MemberService.search(session, query)
    if not members:
        click.echo(f"No members found matching '{query}'.")
        return
    for m in members:
        click.echo("-" * 60)
        _display_member(m)


@member_cli.command("update")
@click.argument("auth_id")
@click.option("--last-name", default=None, help="New family name.")
@click.option("--first-name", default=None, help="New given name.")
@click.option("--email", default=None, help="New email address.")
@click.option("--group-id", default=None, type=int, help="New group ID.")
@click.option("--position-id", default=None, type=int, help="New position ID.")
@click.option("--supervisor", "supervisor_auth_id", default=None, help="New supervisor auth ID.")
@click.option("--clear-supervisor", is_flag=True, default=False, help="Clear supervisor field.")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.pass_context
def update_member(
    ctx: click.Context,
    auth_id: str,
    last_name: str | None,
    first_name: str | None,
    email: str | None,
    group_id: int | None,
    position_id: int | None,
    supervisor_auth_id: str | None,
    clear_supervisor: bool,
    operator: str,
) -> None:
    """Update fields on a member identified by AUTH_ID."""
    session: Session = ctx.obj["session"]

    # Resolve _UNSET vs explicit None for supervisor
    if clear_supervisor:
        resolved_supervisor = None
    elif supervisor_auth_id is not None:
        resolved_supervisor = supervisor_auth_id
    else:
        resolved_supervisor = _UNSET

    try:
        member = MemberService.update(
            session,
            auth_id=auth_id,
            operator=operator,
            last_name=last_name,
            first_name=first_name,
            email=email,
            group_id=group_id,
            position_id=position_id,
            supervisor_auth_id=resolved_supervisor,
        )
        click.echo(f"Updated member '{auth_id}':")
        _display_member(member)
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@member_cli.command("delete")
@click.argument("auth_id")
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.confirmation_option(prompt="Are you sure you want to soft-delete this member?")
@click.pass_context
def delete_member(ctx: click.Context, auth_id: str, operator: str) -> None:
    """Soft-delete a member identified by AUTH_ID."""
    session: Session = ctx.obj["session"]
    try:
        MemberService.soft_delete(
            session,
            auth_id=auth_id,
            operator=operator,
            engine=ctx.obj["engine"],
        )
        click.echo(f"Member '{auth_id}' has been soft-deleted.")
    except AssetManagerError as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@member_cli.command("history")
@click.argument("auth_id")
@click.pass_context
def member_history(ctx: click.Context, auth_id: str) -> None:
    """Display update history for a member identified by AUTH_ID."""
    session: Session = ctx.obj["session"]
    entries = HistoryService.get_history_for_member(session, auth_id)
    if not entries:
        click.echo(f"No history found for '{auth_id}'.")
        return
    click.echo(f"History for member '{auth_id}':")
    click.echo(f"{'Timestamp':<35} {'Field':<25} {'Old Value':<30} {'New Value':<30} {'By'}")
    click.echo("-" * 130)
    for e in entries:
        click.echo(
            f"{str(e.changed_at):<35} {e.field_name:<25} "
            f"{str(e.old_value or ''):<30} {str(e.new_value or ''):<30} {e.changed_by}"
        )


@member_cli.command("import")
@click.option(
    "--csv",
    "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file.",
)
@click.option("--operator", default="system", help="Operator auth ID (for audit log).")
@click.option(
    "--overwrite/--append",
    default=False,
    help="Overwrite existing records (default: append mode, error on conflict).",
)
@click.pass_context
def import_members(ctx: click.Context, csv_path: Path, operator: str, overwrite: bool) -> None:
    """Import members from a CSV file.

    Supports group/position resolution by name (group, position columns) or by ID
    (group_id, position_id columns). Supervisor is auto-assigned from the single
    admin member in the same group when not explicitly specified.
    """
    from src.services.csv_import_service import ImportMode
    session: Session = ctx.obj["session"]
    mode = ImportMode.OVERWRITE if overwrite else ImportMode.APPEND
    try:
        result = CsvImportService.import_members(session, csv_path, operator=operator, mode=mode)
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
