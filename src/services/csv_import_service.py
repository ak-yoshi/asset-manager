"""CSV batch import service for Asset Manager entities."""
from __future__ import annotations

import csv
from enum import Enum
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.services.asset_metadata_service import AssetMetadataService
from src.services.asset_service import AssetService
from src.services.exceptions import (
    AssetManagerError,
    DuplicateError,
    HeaderValidationError,
    NotFoundError,
    RowImportError,
)
from src.services.group_service import GroupService
from src.services.member_service import MemberService
from src.services.position_service import PositionService


class ImportMode(str, Enum):
    APPEND = "append"
    OVERWRITE = "overwrite"


@dataclass
class ImportResult:
    """Result summary from a CSV import operation."""

    total: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0


class CsvImportService:
    """CSV-based batch import for Asset Manager entities.

    All methods share the same session that the CLI layer manages.
    None of these methods commit - the CLI's get_session() context manager
    handles commit-on-success / rollback-on-exception.
    """

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_headers(reader: csv.DictReader, required: list[str]) -> None:
        """Raise HeaderValidationError listing all missing required columns."""
        headers = set(reader.fieldnames or [])
        missing = [col for col in required if col not in headers]
        if missing:
            raise HeaderValidationError(missing)

    @staticmethod
    def _parse_bool(value: str) -> bool:
        """Convert common truthy strings to bool. Raises ValueError on unknown input."""
        normalized = value.strip().lower()
        if normalized in ("true", "1", "yes"):
            return True
        if normalized in ("false", "0", "no"):
            return False
        raise ValueError(f"Cannot parse '{value}' as boolean. Use true/false/1/0/yes/no.")

    @staticmethod
    def _parse_int(value: str, field_name: str) -> int:
        """Convert string to int. Raises ValueError with a descriptive message."""
        try:
            return int(value.strip())
        except ValueError:
            raise ValueError(f"Field '{field_name}' must be an integer, got '{value}'.")

    @staticmethod
    def _coerce_optional(value: str) -> str | None:
        """Return None for empty/whitespace-only strings, otherwise strip and return."""
        stripped = value.strip()
        return stripped if stripped else None

    @staticmethod
    def _resolve_supervisor(
        session: Session, group_name: str | None, position_name: str | None
    ) -> str | None:
        """Return admin member's auth_id in the group when position is non-admin, else None."""
        if not group_name or not position_name:
            return None
        from src.models.member import Member
        from src.models.position import Position as PositionModel
        try:
            position_obj = PositionService.get_by_name(session, position_name)
        except Exception:
            return None
        if position_obj.is_admin:
            return None
        admin_member = (
            session.query(Member)
            .join(PositionModel, Member.position_name == PositionModel.name)
            .filter(
                Member.group_name == group_name,
                PositionModel.is_admin.is_(True),
                Member.deleted_at.is_(None),
            )
            .first()
        )
        return admin_member.auth_id if admin_member else None

    # ------------------------------------------------------------------
    # Public import methods
    # ------------------------------------------------------------------

    @staticmethod
    def import_groups(
        session: Session,
        csv_path: Path,
        mode: ImportMode = ImportMode.APPEND,
    ) -> ImportResult:
        """Import groups from a CSV file.

        Required columns: name
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            CsvImportService._validate_headers(reader, ["name"])

            for row_num, row in enumerate(reader, start=2):  # row 1 = header
                result.total += 1
                try:
                    GroupService.create(session, name=row["name"])
                    result.inserted += 1
                except AssetManagerError as exc:
                    if mode == ImportMode.OVERWRITE and isinstance(exc, DuplicateError):
                        result.skipped += 1
                        continue
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc
                except ValueError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc

        return result

    @staticmethod
    def import_positions(
        session: Session,
        csv_path: Path,
        mode: ImportMode = ImportMode.APPEND,
    ) -> ImportResult:
        """Import positions from a CSV file.

        Required columns: name, is_admin
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            CsvImportService._validate_headers(reader, ["name", "is_admin"])

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    is_admin = CsvImportService._parse_bool(row["is_admin"])
                    PositionService.create(session, name=row["name"], is_admin=is_admin)
                    result.inserted += 1
                except AssetManagerError as exc:
                    if mode == ImportMode.OVERWRITE and isinstance(exc, DuplicateError):
                        existing = PositionService.get_by_name(session, row["name"].strip())
                        PositionService.update(session, existing.id, is_admin=is_admin)
                        result.updated += 1
                        continue
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc
                except ValueError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc

        return result

    @staticmethod
    def import_members(
        session: Session,
        csv_path: Path,
        operator: str = "system",
        mode: ImportMode = ImportMode.APPEND,
    ) -> ImportResult:
        """Import members from a CSV file.

        Required columns: auth_id, last_name, first_name, email
        Optional columns: supervisor (maps to supervisor_auth_id), operator (per-row override)
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            CsvImportService._validate_headers(
                reader,
                ["auth_id", "last_name", "first_name", "email"],
            )

            has_supervisor_col = "supervisor" in (reader.fieldnames or [])
            has_operator_col = "operator" in (reader.fieldnames or [])

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    group_name = CsvImportService._coerce_optional(row.get("group", ""))
                    position_name = CsvImportService._coerce_optional(row.get("position", ""))
                    supervisor_auth_id = (
                        CsvImportService._coerce_optional(row.get("supervisor", ""))
                        if has_supervisor_col
                        else None
                    )
                    if supervisor_auth_id is None:
                        supervisor_auth_id = CsvImportService._resolve_supervisor(
                            session, group_name, position_name
                        )
                    row_operator = (
                        CsvImportService._coerce_optional(row.get("operator", "")) or operator
                        if has_operator_col
                        else operator
                    )
                    MemberService.create(
                        session,
                        auth_id=row["auth_id"],
                        last_name=row["last_name"],
                        first_name=row["first_name"],
                        email=row["email"],
                        group_name=group_name,
                        position_name=position_name,
                        supervisor_auth_id=supervisor_auth_id,
                        operator=row_operator,
                    )
                    result.inserted += 1
                except AssetManagerError as exc:
                    if mode == ImportMode.OVERWRITE and isinstance(exc, DuplicateError):
                        MemberService.update(
                            session,
                            auth_id=row["auth_id"],
                            operator=row_operator,
                            last_name=row["last_name"],
                            first_name=row["first_name"],
                            email=row["email"],
                            group_name=group_name,
                            position_name=position_name,
                            supervisor_auth_id=supervisor_auth_id,
                        )
                        result.updated += 1
                        continue
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc
                except ValueError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc

        return result

    @staticmethod
    def import_assets(
        session: Session,
        engine: Engine,
        table_name: str,
        csv_path: Path,
        operator: str = "system",
        mode: ImportMode = ImportMode.APPEND,
    ) -> ImportResult:
        """Import assets from a CSV file into a dynamic asset table.

        Validates the table exists before reading any rows.
        Required columns: asset_name, auth_id, identification_number
        Optional columns: storage_location
        """
        # Validate table existence BEFORE opening CSV
        try:
            AssetMetadataService.get_table_metadata(session, table_name)
        except NotFoundError:
            raise NotFoundError(f"Asset table '{table_name}' does not exist.")

        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            CsvImportService._validate_headers(
                reader, ["asset_name", "auth_id", "identification_number"]
            )

            headers = set(reader.fieldnames or [])
            has_storage = "storage_location" in headers

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    kwargs: dict = {
                        "session": session,
                        "engine": engine,
                        "table_name": table_name,
                        "asset_name": row["asset_name"],
                        "auth_id": row["auth_id"],
                        "identification_number": row["identification_number"],
                        "operator": operator,
                    }
                    if has_storage:
                        kwargs["storage_location"] = CsvImportService._coerce_optional(
                            row.get("storage_location", "")
                        )
                    AssetService.add(**kwargs)
                    result.inserted += 1
                except AssetManagerError as exc:
                    if mode == ImportMode.OVERWRITE and isinstance(exc, DuplicateError):
                        result.skipped += 1
                        continue
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc
                except ValueError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc

        return result