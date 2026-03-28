"""CSV batch import service for Asset Manager entities."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.models.group import Group
from src.models.member import Member
from src.models.position import Position
from src.services.asset_metadata_service import AssetMetadataService
from src.services.asset_service import AssetService
from src.services.exceptions import (
    AssetManagerError,
    DuplicateError,
    HeaderValidationError,
    NotFoundError,
    RowImportError,
    ValidationError,
)
from src.services.group_service import GroupService
from src.services.member_service import MemberService
from src.services.position_service import PositionService


class ImportMode(str, Enum):
    """Controls behaviour when a CSV row conflicts with existing data."""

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
    def _clean_headers(reader: csv.DictReader) -> set[str]:
        """Return fieldnames with empty/whitespace-only names removed."""
        return {h for h in (reader.fieldnames or []) if h and h.strip()}

    @staticmethod
    def _validate_headers(headers: set[str], required: list[str]) -> None:
        """Raise HeaderValidationError listing all missing required columns."""
        missing = [col for col in required if col not in headers]
        if missing:
            raise HeaderValidationError(missing)

    @staticmethod
    def _validate_member_headers(headers: set[str]) -> None:
        """Validate member CSV headers with either-or group/position columns."""
        fixed_required = ["auth_id", "last_name", "first_name", "email"]
        missing = [col for col in fixed_required if col not in headers]
        if "group_id" not in headers and "group" not in headers:
            missing.append("group_id or group")
        if "position_id" not in headers and "position" not in headers:
            missing.append("position_id or position")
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
    def _find_group_admin(session: Session, group_id: int) -> str | None:
        """Return the auth_id of the single active admin in the group.

        Returns None if no admin exists.
        Raises ValidationError if multiple admins exist (one admin per group invariant).
        """
        admins = (
            session.query(Member)
            .join(Position, Member.position_id == Position.id)
            .filter(
                Member.group_id == group_id,
                Position.is_admin.is_(True),
                Member.deleted_at.is_(None),
            )
            .all()
        )
        if len(admins) > 1:
            auth_ids = ", ".join(a.auth_id for a in admins)
            raise ValidationError(
                f"Group id={group_id} has multiple admin members ({auth_ids}). "
                "Only one admin per group is allowed for auto-supervisor assignment."
            )
        return admins[0].auth_id if admins else None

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
        APPEND mode:    conflict (name exists) -> RowImportError
        OVERWRITE mode: conflict (name exists) -> skip (name IS the key; nothing to update)
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = CsvImportService._clean_headers(reader)
            CsvImportService._validate_headers(headers, ["name"])

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    name = row["name"].strip()
                    existing = (
                        session.query(Group).filter(Group.name == name).first()
                    )
                    if existing is not None:
                        if mode == ImportMode.APPEND:
                            raise DuplicateError(f"Group '{name}' already exists.")
                        # OVERWRITE: nothing to update (name is the unique key)
                        result.skipped += 1
                        continue
                    GroupService.create(session, name=name)
                    result.inserted += 1
                except AssetManagerError as exc:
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
        APPEND mode:    conflict (name exists) -> RowImportError
        OVERWRITE mode: conflict (name exists) -> update is_admin flag
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = CsvImportService._clean_headers(reader)
            CsvImportService._validate_headers(headers, ["name", "is_admin"])

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    name = row["name"].strip()
                    is_admin = CsvImportService._parse_bool(row["is_admin"])
                    existing = (
                        session.query(Position).filter(Position.name == name).first()
                    )
                    if existing is not None:
                        if mode == ImportMode.APPEND:
                            raise DuplicateError(f"Position '{name}' already exists.")
                        # OVERWRITE: update is_admin if changed
                        if existing.is_admin != is_admin:
                            PositionService.update(session, existing.id, is_admin=is_admin)
                            result.updated += 1
                        else:
                            result.skipped += 1
                        continue
                    PositionService.create(session, name=name, is_admin=is_admin)
                    result.inserted += 1
                except AssetManagerError as exc:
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
        Required (either-or): group_id OR group (name),  position_id OR position (name)
        Optional columns: supervisor (explicit auth_id), operator (per-row override)

        Name resolution:
        - If 'group' column present (and no 'group_id'): resolve group name -> group_id
        - If 'position' column present (and no 'position_id'): resolve position name -> position_id
        - If both 'group' and 'group_id' present: group_id takes precedence

        Auto-supervisor:
        - If 'supervisor' column is absent or empty AND position is not admin:
          find the single admin member in the same group and assign as supervisor.
        - Error if multiple admins exist in the same group.

        APPEND mode:    auth_id already exists -> RowImportError
        OVERWRITE mode: auth_id already exists -> update member fields
        """
        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = CsvImportService._clean_headers(reader)
            CsvImportService._validate_member_headers(headers)

            # Determine resolution strategy once (not per row)
            use_group_by_name = "group" in headers and "group_id" not in headers
            use_position_by_name = "position" in headers and "position_id" not in headers
            has_supervisor_col = "supervisor" in headers
            has_operator_col = "operator" in headers

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    # --- Resolve group_id ---
                    if use_group_by_name:
                        group_name = row.get("group", "").strip()
                        if not group_name:
                            raise ValueError("'group' column is empty.")
                        grp = GroupService.get_by_name(session, group_name)
                        group_id = grp.id
                    else:
                        group_id = CsvImportService._parse_int(
                            row["group_id"], "group_id"
                        )

                    # --- Resolve position_id and get Position object ---
                    if use_position_by_name:
                        pos_name = row.get("position", "").strip()
                        if not pos_name:
                            raise ValueError("'position' column is empty.")
                        pos_obj = PositionService.get_by_name(session, pos_name)
                        position_id = pos_obj.id
                    else:
                        position_id = CsvImportService._parse_int(
                            row["position_id"], "position_id"
                        )
                        pos_obj = PositionService.get_by_id(session, position_id)

                    # --- Resolve supervisor_auth_id ---
                    explicit_supervisor: str | None = None
                    if has_supervisor_col:
                        explicit_supervisor = CsvImportService._coerce_optional(
                            row.get("supervisor", "")
                        )

                    if explicit_supervisor is not None:
                        # Explicit supervisor provided in CSV row
                        supervisor_auth_id: str | None = explicit_supervisor
                    elif pos_obj.is_admin:
                        # Admin positions must not have a supervisor
                        supervisor_auth_id = None
                    else:
                        # Auto-assign: find single admin in same group
                        # Raises ValidationError if multiple admins found
                        supervisor_auth_id = CsvImportService._find_group_admin(
                            session, group_id
                        )
                        # supervisor_auth_id may be None here if no admin exists yet;
                        # MemberService.create/update will raise SupervisorConstraintError

                    # --- Row-level operator ---
                    if has_operator_col:
                        row_operator = (
                            CsvImportService._coerce_optional(row.get("operator", ""))
                            or operator
                        )
                    else:
                        row_operator = operator

                    auth_id = row["auth_id"].strip()

                    # --- Mode handling ---
                    existing = (
                        session.query(Member)
                        .filter(
                            Member.auth_id == auth_id,
                            Member.deleted_at.is_(None),
                        )
                        .first()
                    )

                    if existing is not None:
                        if mode == ImportMode.APPEND:
                            raise DuplicateError(
                                f"Member with auth_id='{auth_id}' already exists."
                            )
                        # OVERWRITE: update existing member
                        MemberService.update(
                            session,
                            auth_id=auth_id,
                            operator=row_operator,
                            last_name=row["last_name"].strip(),
                            first_name=row["first_name"].strip(),
                            email=row["email"].strip(),
                            group_id=group_id,
                            position_id=position_id,
                            supervisor_auth_id=supervisor_auth_id,
                        )
                        result.updated += 1
                    else:
                        MemberService.create(
                            session,
                            auth_id=auth_id,
                            last_name=row["last_name"].strip(),
                            first_name=row["first_name"].strip(),
                            email=row["email"].strip(),
                            group_id=group_id,
                            position_id=position_id,
                            supervisor_auth_id=supervisor_auth_id,
                            operator=row_operator,
                        )
                        result.inserted += 1

                except AssetManagerError as exc:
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
        Required columns: asset_name, auth_id
        Optional columns: storage_location, identification_number

        APPEND and OVERWRITE modes both insert new rows (assets have no natural
        unique key other than id, so no conflict detection is applied).
        """
        # Validate table existence BEFORE opening CSV
        try:
            AssetMetadataService.get_table_metadata(session, table_name)
        except NotFoundError:
            raise NotFoundError(f"Asset table '{table_name}' does not exist.")

        result = ImportResult()
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = CsvImportService._clean_headers(reader)
            CsvImportService._validate_headers(headers, ["asset_name", "auth_id"])

            has_storage = "storage_location" in headers
            has_identification = "identification_number" in headers

            for row_num, row in enumerate(reader, start=2):
                result.total += 1
                try:
                    kwargs: dict = {
                        "session": session,
                        "engine": engine,
                        "table_name": table_name,
                        "asset_name": row["asset_name"],
                        "auth_id": row["auth_id"],
                        "operator": operator,
                    }
                    if has_storage:
                        kwargs["storage_location"] = CsvImportService._coerce_optional(
                            row.get("storage_location", "")
                        )
                    if has_identification:
                        kwargs["identification_number"] = CsvImportService._coerce_optional(
                            row.get("identification_number", "")
                        )
                    AssetService.add(**kwargs)
                    result.inserted += 1
                except AssetManagerError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc
                except ValueError as exc:
                    result.failed += 1
                    raise RowImportError(row_num, str(exc)) from exc

        return result
