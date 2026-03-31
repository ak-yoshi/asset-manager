"""ORM model for the groups table."""
from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base


class Group(Base):
    """Represents an organisational group (department/team)."""

    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)

    def __repr__(self) -> str:  # noqa: D105
        return f"<Group id={self.id} name={self.name!r}>"
