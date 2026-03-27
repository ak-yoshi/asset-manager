"""ORM model for member update history."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, _utcnow


class MemberHistory(Base):
    """Stores field-level diff records for every member update."""

    __tablename__ = "member_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    auth_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("members.auth_id", ondelete="CASCADE"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(128), nullable=False)
    old_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    new_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    changed_by: Mapped[str] = mapped_column(String(128), nullable=False)

    member: Mapped["Member"] = relationship("Member", back_populates="history")

    __table_args__ = (Index("ix_member_history_auth_id", "auth_id"),)

    def __repr__(self) -> str:  # noqa: D105
        return (
            f"<MemberHistory id={self.id} auth_id={self.auth_id!r} "
            f"field={self.field_name!r} {self.old_value!r}->{self.new_value!r}>"
        )
