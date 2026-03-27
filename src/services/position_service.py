"""Business logic for position management."""
from sqlalchemy.orm import Session

from src.models.member import Member
from src.models.position import Position
from src.services.exceptions import DuplicateError, NotFoundError, ReferenceError


class PositionService:
    """CRUD operations for the positions table."""

    @staticmethod
    def create(session: Session, name: str, is_admin: bool) -> Position:
        """Create a new position. Raises DuplicateError if name already exists."""
        name = name.strip()
        if not name:
            raise ValueError("Position name must not be empty.")
        if not isinstance(is_admin, bool):
            raise ValueError("is_admin must be True or False.")
        existing = session.query(Position).filter(Position.name == name).first()
        if existing:
            raise DuplicateError(f"Position '{name}' already exists.")
        position = Position(name=name, is_admin=is_admin)
        session.add(position)
        session.flush()
        return position

    @staticmethod
    def get_by_id(session: Session, position_id: int) -> Position:
        """Retrieve a position by ID. Raises NotFoundError if missing."""
        pos = session.query(Position).filter(Position.id == position_id).first()
        if pos is None:
            raise NotFoundError(f"Position with id={position_id} not found.")
        return pos

    @staticmethod
    def get_by_name(session: Session, name: str) -> Position:
        """Retrieve a position by name. Raises NotFoundError if missing."""
        pos = session.query(Position).filter(Position.name == name).first()
        if pos is None:
            raise NotFoundError(f"Position '{name}' not found.")
        return pos

    @staticmethod
    def list_all(session: Session) -> list[Position]:
        """Return all positions ordered by name."""
        return session.query(Position).order_by(Position.name).all()

    @staticmethod
    def update(
        session: Session,
        position_id: int,
        name: str | None = None,
        is_admin: bool | None = None,
    ) -> Position:
        """Update a position's name and/or is_admin flag."""
        pos = PositionService.get_by_id(session, position_id)
        if name is not None:
            name = name.strip()
            if not name:
                raise ValueError("Position name must not be empty.")
            if name != pos.name:
                existing = session.query(Position).filter(Position.name == name).first()
                if existing:
                    raise DuplicateError(f"Position '{name}' already exists.")
                pos.name = name
        if is_admin is not None:
            if not isinstance(is_admin, bool):
                raise ValueError("is_admin must be True or False.")
            pos.is_admin = is_admin
        session.flush()
        return pos

    @staticmethod
    def delete(session: Session, position_id: int) -> None:
        """Delete a position. Raises ReferenceError if active members use it."""
        pos = PositionService.get_by_id(session, position_id)
        active_refs = (
            session.query(Member)
            .filter(Member.position_id == position_id, Member.deleted_at.is_(None))
            .count()
        )
        if active_refs > 0:
            raise ReferenceError(
                f"Cannot delete position '{pos.name}': {active_refs} active member(s) still use it."
            )
        session.delete(pos)
