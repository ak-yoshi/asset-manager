"""Business logic for member management."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.models.member import Member
from src.models.position import Position
from src.services.exceptions import (
    DuplicateError,
    NotFoundError,
    ReferenceError,
    SupervisorConstraintError,
    ValidationError,
)
from src.services.history_service import HistoryService

# Sentinel to distinguish "not passed" from "explicitly set to None"
_UNSET = object()


class MemberService:
    """Full CRUD operations for the members table."""

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_active(session: Session, auth_id: str) -> Member:
        """Return an active (non-deleted) member or raise NotFoundError."""
        member = (
            session.query(Member)
            .filter(Member.auth_id == auth_id, Member.deleted_at.is_(None))
            .first()
        )
        if member is None:
            raise NotFoundError(f"Active member with auth_id='{auth_id}' not found.")
        return member

    @staticmethod
    def _check_no_duplicate_name(
        session: Session, last_name: str, first_name: str, exclude_auth_id: str | None = None
    ) -> None:
        """Raise DuplicateError if full name already exists among active members."""
        q = session.query(Member).filter(
            func.lower(Member.last_name) == last_name.lower(),
            func.lower(Member.first_name) == first_name.lower(),
            Member.deleted_at.is_(None),
        )
        if exclude_auth_id:
            q = q.filter(Member.auth_id != exclude_auth_id)
        if q.first():
            raise DuplicateError(
                f"An active member named '{last_name} {first_name}' already exists."
            )

    @staticmethod
    def _check_no_duplicate_email(
        session: Session, email: str, exclude_auth_id: str | None = None
    ) -> None:
        """Raise DuplicateError if email already exists among active members."""
        q = session.query(Member).filter(
            func.lower(Member.email) == email.lower(),
            Member.deleted_at.is_(None),
        )
        if exclude_auth_id:
            q = q.filter(Member.auth_id != exclude_auth_id)
        if q.first():
            raise DuplicateError(f"Email '{email}' is already in use by another active member.")

    @staticmethod
    def _validate_supervisor(
        session: Session, position: Position | None, supervisor_auth_id: str | None
    ) -> None:
        """Enforce the supervisor constraint relative to the admin flag."""
        if position is None:
            return  # no position set; skip admin/supervisor constraint
        if position.is_admin:
            if supervisor_auth_id is not None:
                raise SupervisorConstraintError(
                    "Admin positions must not have a supervisor. "
                    "Set supervisor_auth_id to None."
                )
        else:
            if supervisor_auth_id is None:
                raise SupervisorConstraintError(
                    "Non-admin members must have a supervisor (supervisor_auth_id required)."
                )
            # Verify the supervisor exists and is active
            sup = (
                session.query(Member)
                .filter(Member.auth_id == supervisor_auth_id, Member.deleted_at.is_(None))
                .first()
            )
            if sup is None:
                raise NotFoundError(
                    f"Supervisor with auth_id='{supervisor_auth_id}' not found or is deleted."
                )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def create(
        session: Session,
        auth_id: str,
        last_name: str,
        first_name: str,
        email: str,
        group_name: str | None = None,
        position_name: str | None = None,
        supervisor_auth_id: str | None = None,
        operator: str = "system",
    ) -> Member:
        """Create and persist a new member."""
        auth_id = auth_id.strip()
        last_name = last_name.strip()
        first_name = first_name.strip()
        email = email.strip().lower()
        group_name = (group_name.strip() or None) if group_name is not None else None
        position_name = (position_name.strip() or None) if position_name is not None else None

        if not auth_id:
            raise ValidationError("auth_id must not be empty.")
        if not last_name or not first_name:
            raise ValidationError("last_name and first_name must not be empty.")
        if not email or "@" not in email:
            raise ValidationError(f"'{email}' is not a valid email address.")

        # Duplicate checks
        if session.query(Member).filter(Member.auth_id == auth_id).first():
            raise DuplicateError(f"Member with auth_id='{auth_id}' already exists.")
        MemberService._check_no_duplicate_name(session, last_name, first_name)
        MemberService._check_no_duplicate_email(session, email)

        # Resolve FK references (raises NotFoundError if not found)
        from src.services.group_service import GroupService
        from src.services.position_service import PositionService

        if group_name is not None:
            GroupService.get_by_name(session, group_name)
        position: Position | None = None
        if position_name is not None:
            position = PositionService.get_by_name(session, position_name)

        # Supervisor constraint
        MemberService._validate_supervisor(session, position, supervisor_auth_id)

        member = Member(
            auth_id=auth_id,
            last_name=last_name,
            first_name=first_name,
            email=email,
            group_name=group_name,
            position_name=position_name,
            supervisor_auth_id=supervisor_auth_id,
        )
        session.add(member)
        session.flush()
        return member

    @staticmethod
    def get_by_auth_id(session: Session, auth_id: str) -> Member:
        """Return an active member by auth_id."""
        return MemberService._get_active(session, auth_id)

    @staticmethod
    def list_active(session: Session) -> list[Member]:
        """Return all active (non-deleted) members ordered by last_name, first_name."""
        return (
            session.query(Member)
            .filter(Member.deleted_at.is_(None))
            .order_by(Member.last_name, Member.first_name)
            .all()
        )

    @staticmethod
    def search(session: Session, query: str) -> list[Member]:
        """Search active members by auth_id, full name, or email (case-insensitive)."""
        q_lower = query.strip().lower()
        return (
            session.query(Member)
            .filter(
                Member.deleted_at.is_(None),
                (
                    func.lower(Member.auth_id).contains(q_lower)
                    | (func.lower(Member.last_name + Member.first_name)).contains(q_lower)
                    | func.lower(Member.email).contains(q_lower)
                ),
            )
            .order_by(Member.last_name, Member.first_name)
            .all()
        )

    @staticmethod
    def update(
        session: Session,
        auth_id: str,
        operator: str = "system",
        last_name: str | None = None,
        first_name: str | None = None,
        email: str | None = None,
        group_name: str | None = None,
        position_name: str | None = None,
        supervisor_auth_id: object = _UNSET,
    ) -> Member:
        """
        Update member fields and record diffs in member_history.
        Pass only the fields you want to change; omit others.
        Pass supervisor_auth_id=None explicitly to clear it.
        """
        member = MemberService._get_active(session, auth_id)

        from src.services.group_service import GroupService
        from src.services.position_service import PositionService

        changes: dict[str, tuple[str | None, str | None]] = {}  # field -> (old, new)

        if last_name is not None:
            last_name = last_name.strip()
            if not last_name:
                raise ValidationError("last_name must not be empty.")
            if last_name != member.last_name:
                changes["last_name"] = (member.last_name, last_name)

        if first_name is not None:
            first_name = first_name.strip()
            if not first_name:
                raise ValidationError("first_name must not be empty.")
            if first_name != member.first_name:
                changes["first_name"] = (member.first_name, first_name)

        effective_last = (
            changes.get("last_name", (member.last_name,))[1]
            if "last_name" in changes
            else member.last_name
        )
        effective_first = (
            changes.get("first_name", (member.first_name,))[1]
            if "first_name" in changes
            else member.first_name
        )

        if "last_name" in changes or "first_name" in changes:
            MemberService._check_no_duplicate_name(
                session,
                effective_last,
                effective_first,
                exclude_auth_id=auth_id,
            )

        if email is not None:
            email = email.strip().lower()
            if not email or "@" not in email:
                raise ValidationError(f"'{email}' is not a valid email address.")
            if email != member.email:
                MemberService._check_no_duplicate_email(session, email, exclude_auth_id=auth_id)
                changes["email"] = (member.email, email)

        if group_name is not None:
            group_name = group_name.strip() or None
            if group_name is not None:
                GroupService.get_by_name(session, group_name)
            if group_name != member.group_name:
                changes["group_name"] = (member.group_name, group_name)

        new_position: Position | None = None
        if position_name is not None:
            position_name = position_name.strip() or None
            if position_name is not None:
                if position_name != member.position_name:
                    new_position = PositionService.get_by_name(session, position_name)
                    changes["position_name"] = (member.position_name, position_name)
                else:
                    new_position = PositionService.get_by_name(session, member.position_name)
            else:
                # explicitly clearing position_name
                if member.position_name is not None:
                    changes["position_name"] = (member.position_name, None)
                new_position = None
        else:
            new_position = (
                PositionService.get_by_name(session, member.position_name)
                if member.position_name
                else None
            )

        # Handle supervisor_auth_id
        new_supervisor_auth_id = _UNSET
        if supervisor_auth_id is not _UNSET:
            # Auto-clear if position changed to admin
            if new_position is not None:
                if new_position.is_admin and supervisor_auth_id is not None:
                    raise SupervisorConstraintError(
                        "Admin positions must not have a supervisor."
                    )
                if not new_position.is_admin and supervisor_auth_id is None:
                    raise SupervisorConstraintError(
                        "Non-admin members must have a supervisor."
                    )
            if supervisor_auth_id != member.supervisor_auth_id:
                if supervisor_auth_id is not None:
                    sup = (
                        session.query(Member)
                        .filter(Member.auth_id == supervisor_auth_id, Member.deleted_at.is_(None))
                        .first()
                    )
                    if sup is None:
                        raise NotFoundError(
                            f"Supervisor with auth_id='{supervisor_auth_id}' not found."
                        )
                changes["supervisor_auth_id"] = (member.supervisor_auth_id, supervisor_auth_id)
                new_supervisor_auth_id = supervisor_auth_id
        elif (
            "position_name" in changes
            and new_position is not None
            and new_position.is_admin
            and member.supervisor_auth_id is not None
        ):
            # Position changed to admin -> automatically clear supervisor
            changes["supervisor_auth_id"] = (member.supervisor_auth_id, None)
            new_supervisor_auth_id = None

        # Validate final post-update supervisor invariant.
        if new_supervisor_auth_id is not _UNSET:
            effective_supervisor = new_supervisor_auth_id
        else:
            effective_supervisor = member.supervisor_auth_id

        if new_position is not None:
            if new_position.is_admin and effective_supervisor is not None:
                raise SupervisorConstraintError("Admin positions must not have a supervisor.")
            if not new_position.is_admin and effective_supervisor is None:
                raise SupervisorConstraintError(
                    "Non-admin members must have a supervisor (supervisor_auth_id required). "
                    "Use --supervisor or --clear-supervisor to set it."
                )

        if not changes:
            return member  # nothing to do

        # Apply changes
        for field, (old_val, new_val) in changes.items():
            setattr(member, field, new_val)
            HistoryService.record_change(session, auth_id, field, old_val, new_val, operator)

        if new_supervisor_auth_id is not _UNSET:
            member.supervisor_auth_id = new_supervisor_auth_id

        from src.models.base import _utcnow

        member.updated_at = _utcnow()
        session.flush()
        return member

    @staticmethod
    def soft_delete(
        session: Session, auth_id: str, operator: str = "system", engine=None
    ) -> None:
        """Soft-delete a member by setting deleted_at.

        Raises ReferenceError if the member still has active assets assigned.
        """
        member = MemberService._get_active(session, auth_id)

        if engine is not None:
            from src.services.asset_metadata_service import AssetMetadataService

            active_assets = AssetMetadataService.get_all_active_assets_for_member(
                session, engine, auth_id
            )
            blocking = {
                tbl: [r["id"] for r in rows]
                for tbl, rows in active_assets.items()
                if rows
            }
            if blocking:
                details = "; ".join(
                    f"{tbl} (id={ids})" for tbl, ids in blocking.items()
                )
                raise ReferenceError(
                    f"Deletion denied: Active assets still assigned to user. "
                    f"Resolve the following before deleting: {details}"
                )

        from src.models.base import _utcnow

        now = _utcnow()
        member.deleted_at = now
        member.updated_at = now
        HistoryService.record_change(session, auth_id, "deleted_at", None, str(now), operator)
        session.flush()
