"""Schema registry: runtime reflection of the database schema."""
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.engine import Engine


@dataclass
class ColumnInfo:
    """Metadata for a single database column."""

    name: str
    type: str
    nullable: bool
    primary_key: bool
    default: Any = None


class SchemaRegistry:
    """Read-only registry that reflects the live SQLite schema."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._inspector = inspect(engine)

    def refresh(self) -> None:
        """Re-inspect the engine (call after migrations)."""
        self._inspector = inspect(self._engine)

    def get_table_names(self) -> list[str]:
        """Return all user table names in the database."""
        return self._inspector.get_table_names()

    def table_exists(self, table_name: str) -> bool:
        """Return True if the named table exists."""
        return table_name in self.get_table_names()

    def get_columns(self, table_name: str) -> list[ColumnInfo]:
        """Return column metadata for *table_name*."""
        raw_cols = self._inspector.get_columns(table_name)
        pks = set(self._inspector.get_pk_constraint(table_name).get("constrained_columns", []))
        return [
            ColumnInfo(
                name=col["name"],
                type=str(col["type"]),
                nullable=col.get("nullable", True),
                primary_key=col["name"] in pks,
                default=col.get("default"),
            )
            for col in raw_cols
        ]
