"""Business logic for group management."""
from sqlalchemy.orm import Session

from src.models.group import Group
from src.models.member import Member
from src.services.exceptions import DuplicateError, NotFoundError, ReferenceError


class GroupService:
    """CRUD operations for the groups table."""

    @staticmethod
    def create(session: Session, name: str) -> Group:
        """Create a new group. Raises DuplicateError if name already exists."""
        name = name.strip()
        if not name:
            raise ValueError("Group name must not be empty.")
        existing = session.query(Group).filter(Group.name == name).first()
        if existing:
            raise DuplicateError(f"Group '{name}' already exists.")
        group = Group(name=name)
        session.add(group)
        session.flush()  # assign PK without committing
        return group

    @staticmethod
    def get_by_id(session: Session, group_id: int) -> Group:
        """Retrieve a group by ID. Raises NotFoundError if missing."""
        group = session.query(Group).filter(Group.id == group_id).first()
        if group is None:
            raise NotFoundError(f"Group with id={group_id} not found.")
        return group

    @staticmethod
    def get_by_name(session: Session, name: str) -> Group:
        """Retrieve a group by name. Raises NotFoundError if missing."""
        group = session.query(Group).filter(Group.name == name).first()
        if group is None:
            raise NotFoundError(f"Group '{name}' not found.")
        return group

    @staticmethod
    def list_all(session: Session) -> list[Group]:
        """Return all groups ordered by name."""
        return session.query(Group).order_by(Group.name).all()

    @staticmethod
    def rename(session: Session, group_id: int, new_name: str) -> Group:
        """Rename a group. Raises DuplicateError if new_name already exists."""
        new_name = new_name.strip()
        if not new_name:
            raise ValueError("Group name must not be empty.")
        group = GroupService.get_by_id(session, group_id)
        if new_name == group.name:
            return group
        existing = session.query(Group).filter(Group.name == new_name).first()
        if existing:
            raise DuplicateError(f"Group '{new_name}' already exists.")
        group.name = new_name
        session.flush()
        return group

    @staticmethod
    def delete(session: Session, group_id: int) -> None:
        """Delete a group. Raises ReferenceError if active members use it."""
        group = GroupService.get_by_id(session, group_id)
        active_refs = (
            session.query(Member)
            .filter(Member.group_name == group.name, Member.deleted_at.is_(None))
            .count()
        )
        if active_refs > 0:
            raise ReferenceError(
                f"Cannot delete group '{group.name}': {active_refs} active member(s) still use it."
            )
        session.delete(group)
