"""Business logic for managing dynamic asset table metadata."""
from __future__ import annotations

import re

from sqlalchemy import Column, DateTime, ForeignKey, Integer, MetaData, String, Table, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.models.asset_table_metadata import AssetTableMetadata
from src.services.exceptions import DuplicateError, NotFoundError, ValidationError

_VALID_TABLE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,54}$")
_RESERVED_NAMES = frozenset(
    {
        "groups",
        "positions",
        "members",
        "member_history",
        "asset_table_metadata",
        "asset_history",
    }
)


class AssetMetadataService:
    """Manages creation and discovery of dynamic asset tables."""

    @staticmethod
    def _validate_table_name(table_name: str) -> None:
        if not _VALID_TABLE_NAME.match(table_name):
            raise ValidationError(
                f"Invalid table name '{table_name}'. "
                "Must start with a lowercase letter, contain only lowercase letters, "
                "digits, or underscores, and be at most 55 characters."
            )
        if table_name in _RESERVED_NAMES:
            raise ValidationError(f"Table name '{table_name}' is reserved and cannot be used.")

    @staticmethod
    def _build_asset_table(table_name: str, metadata: MetaData) -> Table:
        return Table(
            table_name,
            metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("asset_name", String(256), nullable=False),
            Column(
                "auth_id",
                String(128),
                ForeignKey("members.auth_id", ondelete="RESTRICT"),
                nullable=False,
            ),
            Column("storage_location", String(512), nullable=True),
            Column("identification_number", String(256), nullable=True),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
            Column("deleted_at", DateTime(timezone=True), nullable=True),
        )

    @staticmethod
    def create_asset_table(
        session: Session,
        engine: Engine,
        table_name: str,
        description: str | None = None,
        operator: str = "system",
    ) -> AssetTableMetadata:
        """Create a new asset table and register it in asset_table_metadata."""
        del operator
        AssetMetadataService._validate_table_name(table_name)

        existing = (
            session.query(AssetTableMetadata)
            .filter(AssetTableMetadata.table_name == table_name)
            .first()
        )
        if existing is not None:
            raise DuplicateError(f"Asset table '{table_name}' is already registered.")

        from src.db.registry import SchemaRegistry

        registry = SchemaRegistry(engine)
        if registry.table_exists(table_name):
            raise DuplicateError(
                f"Table '{table_name}' already exists in the database but is not registered. "
                "Manual cleanup required."
            )

        meta = MetaData()
        # Ensure FK target metadata is present before constructing dynamic table.
        with engine.connect() as conn:
            meta.reflect(conn, only=["members"])
        table = AssetMetadataService._build_asset_table(table_name, meta)
        table.create(engine)

        record = AssetTableMetadata(
            table_name=table_name,
            description=description,
            schema_version=1,
        )
        session.add(record)
        session.flush()
        return record

    @staticmethod
    def list_tables(session: Session) -> list[AssetTableMetadata]:
        """Return all registered asset table metadata records, ordered by table_name."""
        return session.query(AssetTableMetadata).order_by(AssetTableMetadata.table_name).all()

    @staticmethod
    def get_table_metadata(session: Session, table_name: str) -> AssetTableMetadata:
        """Return metadata for one table or raise ValidationError/NotFoundError."""
        AssetMetadataService._validate_table_name(table_name)
        record = (
            session.query(AssetTableMetadata)
            .filter(AssetTableMetadata.table_name == table_name)
            .first()
        )
        if record is None:
            raise NotFoundError(f"Asset table '{table_name}' is not registered.")
        return record

    @staticmethod
    def reflect_asset_table(session: Session, engine: Engine, table_name: str) -> Table:
        """Reflect a registered asset table from the database. Raises ValidationError or NotFoundError."""
        AssetMetadataService._validate_table_name(table_name)
        # Ensure it's actually registered (raises NotFoundError if not)
        AssetMetadataService.get_table_metadata(session, table_name)
        meta = MetaData()
        with engine.connect() as conn:
            meta.reflect(conn, only=[table_name])
        if table_name not in meta.tables:
            raise NotFoundError(f"Table '{table_name}' does not exist in the database.")
        return meta.tables[table_name]

    @staticmethod
    def upgrade_table_schema(
        session: Session, engine: Engine, table_name: str, operator: str = "system"
    ) -> AssetTableMetadata:
        """Add the identification_number column to an existing asset table (schema v1 -> v2).

        Safe to call on already-upgraded tables: returns the record unchanged if
        identification_number already exists.
        """
        del operator
        record = AssetMetadataService.get_table_metadata(session, table_name)

        # Reflect current columns
        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        existing_columns = {c.key for c in tbl.c}

        if "identification_number" in existing_columns:
            # Already upgraded - nothing to do
            return record

        # table_name is already validated by regex in get_table_metadata / _validate_table_name,
        # so string formatting is safe here (no SQL injection risk).
        with engine.begin() as conn:
            conn.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN identification_number VARCHAR(256)")
            )

        record.schema_version = 2
        session.flush()
        return record

    @staticmethod
    def get_all_active_assets_for_member(
        session: Session, engine: Engine, auth_id: str
    ) -> dict[str, list]:
        """Return all active (non-deleted) assets assigned to a member, keyed by table name."""
        tables = AssetMetadataService.list_tables(session)
        result: dict[str, list] = {}
        for metadata_record in tables:
            try:
                tbl = AssetMetadataService.reflect_asset_table(
                    session, engine, metadata_record.table_name
                )
            except NotFoundError:
                continue
            stmt = select(tbl).where(
                tbl.c.auth_id == auth_id,
                tbl.c.deleted_at.is_(None),
            )
            rows = session.execute(stmt).mappings().all()
            if rows:
                result[metadata_record.table_name] = list(rows)
        return result