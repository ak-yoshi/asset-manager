"""ORM model for the positions table."""
from __future__ import annotations

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base


class Position(Base):
    """Represents a job position/title with an admin flag."""

    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False)

    def __repr__(self) -> str:  # noqa: D105
        return f"<Position id={self.id} name={self.name!r} is_admin={self.is_admin}>"
