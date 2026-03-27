"""Service for recording and querying member update history."""
from sqlalchemy.orm import Session

from src.models.base import _utcnow
from src.models.member_history import MemberHistory


class HistoryService:
    """Records field-level diffs for member updates."""

    @staticmethod
    def record_change(
        session: Session,
        auth_id: str,
        field_name: str,
        old_value: str | None,
        new_value: str | None,
        changed_by: str,
    ) -> MemberHistory:
        """Persist a single field change entry."""
        entry = MemberHistory(
            auth_id=auth_id,
            field_name=field_name,
            old_value=str(old_value) if old_value is not None else None,
            new_value=str(new_value) if new_value is not None else None,
            changed_at=_utcnow(),
            changed_by=changed_by,
        )
        session.add(entry)
        return entry

    @staticmethod
    def get_history_for_member(session: Session, auth_id: str) -> list[MemberHistory]:
        """Return all history entries for a member, ordered by most recent first."""
        return (
            session.query(MemberHistory)
            .filter(MemberHistory.auth_id == auth_id)
            .order_by(MemberHistory.changed_at.desc())
            .all()
        )
