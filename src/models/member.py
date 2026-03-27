"""ORM model for the members table."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin


class Member(Base, TimestampMixin):
    """Represents a department member (employee)."""

    __tablename__ = "members"

    auth_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    last_name: Mapped[str] = mapped_column(String(128), nullable=False)
    first_name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)

    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="RESTRICT"), nullable=False
    )
    position_id: Mapped[int] = mapped_column(
        ForeignKey("positions.id", ondelete="RESTRICT"), nullable=False
    )
    supervisor_auth_id: Mapped[str | None] = mapped_column(
        String(128),
        ForeignKey("members.auth_id", ondelete="SET NULL"),
        nullable=True,
    )

    # Soft-delete sentinel
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # Relationships
    group: Mapped["Group"] = relationship("Group", back_populates="members")
    position: Mapped["Position"] = relationship("Position", back_populates="members")
    supervisor: Mapped["Member | None"] = relationship(
        "Member", remote_side="Member.auth_id", foreign_keys="[Member.supervisor_auth_id]"
    )
    history: Mapped[list["MemberHistory"]] = relationship(
        "MemberHistory", back_populates="member", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_members_email", "email"),
        Index("ix_members_deleted_at", "deleted_at"),
    )

    def __repr__(self) -> str:  # noqa: D105
        return f"<Member auth_id={self.auth_id!r} name={self.last_name}{self.first_name}>"
