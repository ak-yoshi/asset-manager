"""Business logic for CRUD operations on dynamic asset tables."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.models.asset_history import AssetHistory
from src.models.base import _utcnow
from src.models.member import Member
from src.services.asset_metadata_service import AssetMetadataService
from src.services.exceptions import NotFoundError, ValidationError


class AssetService:
    """CRUD and history operations for user-defined asset tables."""

    @staticmethod
    def _record_history(
        session: Session,
        table_name: str,
        asset_id: int,
        field_name: str,
        old_value: str | None,
        new_value: str | None,
        operator: str,
    ) -> None:
        entry = AssetHistory(
            table_name=table_name,
            asset_id=asset_id,
            field_name=field_name,
            old_value=str(old_value) if old_value is not None else None,
            new_value=str(new_value) if new_value is not None else None,
            operated_at=_utcnow(),
            operator=operator,
        )
        session.add(entry)

    @staticmethod
    def add(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_name: str,
        auth_id: str,
        storage_location: str | None = None,
        identification_number: str | None = None,
        operator: str = "system",
    ) -> int:
        """Insert a new asset record and return its id."""
        AssetMetadataService.get_table_metadata(session, table_name)

        member = (
            session.query(Member)
            .filter(Member.auth_id == auth_id, Member.deleted_at.is_(None))
            .first()
        )
        if member is None:
            raise NotFoundError(f"Active member with auth_id='{auth_id}' not found.")

        asset_name = asset_name.strip()
        if not asset_name:
            raise ValidationError("asset_name must not be empty.")

        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        now = _utcnow()
        insert_vals: dict = {
            "asset_name": asset_name,
            "auth_id": auth_id,
            "storage_location": storage_location,
            "created_at": now,
            "updated_at": now,
            "deleted_at": None,
        }
        if identification_number is not None:
            if "identification_number" not in {c.key for c in tbl.c}:
                raise ValidationError(
                    f"Table '{table_name}' does not have an identification_number column. "
                    "Run 'asset upgrade-table' first."
                )
            insert_vals["identification_number"] = identification_number

        result = session.execute(tbl.insert().values(**insert_vals))
        session.flush()
        asset_id = result.inserted_primary_key[0]

        history_fields = [
            ("asset_name", asset_name),
            ("auth_id", auth_id),
            ("storage_location", storage_location),
        ]
        if identification_number is not None:
            history_fields.append(("identification_number", identification_number))
        for field, value in history_fields:
            AssetService._record_history(session, table_name, asset_id, field, None, value, operator)

        return asset_id

    @staticmethod
    def _get_active_asset(session: Session, engine: Engine, table_name: str, asset_id: int) -> dict:
        """Return an active asset row as a mapping or raise NotFoundError."""
        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        stmt = select(tbl).where(tbl.c.id == asset_id, tbl.c.deleted_at.is_(None))
        row = session.execute(stmt).mappings().first()
        if row is None:
            raise NotFoundError(
                f"Active asset with id={asset_id} not found in table '{table_name}'."
            )
        return dict(row)

    @staticmethod
    def update(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_id: int,
        operator: str = "system",
        **fields,
    ) -> None:
        """Update asset fields and record diffs in asset_history."""
        AssetMetadataService.get_table_metadata(session, table_name)
        current = AssetService._get_active_asset(session, engine, table_name, asset_id)

        if "auth_id" in fields:
            new_auth_id = fields["auth_id"]
            member = (
                session.query(Member)
                .filter(Member.auth_id == new_auth_id, Member.deleted_at.is_(None))
                .first()
            )
            if member is None:
                raise NotFoundError(f"Active member with auth_id='{new_auth_id}' not found.")

        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        valid_columns = {c.key for c in tbl.c}

        changes: dict = {}
        for field, new_value in fields.items():
            if field not in valid_columns:
                raise ValidationError(
                    f"Column '{field}' does not exist in table '{table_name}'. "
                    "Run 'asset upgrade-table' first if adding identification_number."
                )
            old_value = current.get(field)
            if old_value != new_value:
                changes[field] = (old_value, new_value)

        if not changes:
            return

        update_vals = {field: new_val for field, (_, new_val) in changes.items()}
        update_vals["updated_at"] = _utcnow()
        session.execute(tbl.update().where(tbl.c.id == asset_id).values(**update_vals))
        session.flush()

        for field, (old_val, new_val) in changes.items():
            AssetService._record_history(session, table_name, asset_id, field, old_val, new_val, operator)

    @staticmethod
    def soft_delete(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_id: int,
        operator: str = "system",
    ) -> None:
        """Soft-delete an asset by setting deleted_at."""
        AssetMetadataService.get_table_metadata(session, table_name)
        AssetService._get_active_asset(session, engine, table_name, asset_id)

        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        now = _utcnow()
        session.execute(
            tbl.update().where(tbl.c.id == asset_id).values(deleted_at=now, updated_at=now)
        )
        session.flush()
        AssetService._record_history(session, table_name, asset_id, "deleted_at", None, str(now), operator)

    @staticmethod
    def list_assets(
        session: Session,
        engine: Engine,
        table_name: str,
        include_deleted: bool = False,
    ) -> list:
        """Return asset rows, optionally including soft-deleted ones."""
        AssetMetadataService.get_table_metadata(session, table_name)
        tbl = AssetMetadataService.reflect_asset_table(session, engine, table_name)
        stmt = select(tbl)
        if not include_deleted:
            stmt = stmt.where(tbl.c.deleted_at.is_(None))
        stmt = stmt.order_by(tbl.c.id)
        return [dict(row) for row in session.execute(stmt).mappings().all()]

    @staticmethod
    def get_asset_history(
        session: Session, table_name: str, asset_id: int
    ) -> list[AssetHistory]:
        """Return history entries for one asset, newest first."""
        return (
            session.query(AssetHistory)
            .filter(
                AssetHistory.table_name == table_name,
                AssetHistory.asset_id == asset_id,
            )
            .order_by(AssetHistory.operated_at.desc())
            .all()
        )