"""CLI commands for position management."""
import click
from sqlalchemy.orm import Session

from src.services.exceptions import AssetManagerError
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
