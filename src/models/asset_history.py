"""ORM model for asset field-level change history."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, _utcnow


class AssetHistory(Base):
    """Stores field-level diff records for every asset update."""

    __tablename__ = "asset_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(256), nullable=False)
    asset_id: Mapped[int] = mapped_column(Integer, nullable=False)
    field_name: Mapped[str] = mapped_column(String(128), nullable=False)
    old_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    new_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    operated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    operator: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (
        Index("ix_asset_history_table_asset", "table_name", "asset_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<AssetHistory id={self.id} table={self.table_name!r} "
            f"asset_id={self.asset_id} field={self.field_name!r}>"
        )