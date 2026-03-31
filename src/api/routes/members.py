from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.api.dependencies import csrf_protect, get_db, require_authenticated_user
from src.api.schemas.member import MemberCreate, MemberResponse, MemberUpdate
from src.services.member_service import MemberService, _UNSET

router = APIRouter(prefix="/api/members", tags=["members"])


def _build_update_kwargs(body: MemberUpdate) -> dict:
    """Map Pydantic update model to MemberService.update kwargs.

    Uses model_fields_set to distinguish 'not provided' (-> _UNSET)
    from 'explicitly set to None' (-> clear supervisor).
    """
    kwargs: dict = {}
    for field in ("last_name", "first_name", "email", "group_name", "position_name"):
        if field in body.model_fields_set:
            kwargs[field] = getattr(body, field)
    if "supervisor_auth_id" in body.model_fields_set:
        kwargs["supervisor_auth_id"] = body.supervisor_auth_id  # may be None = clear
    else:
        kwargs["supervisor_auth_id"] = _UNSET
    return kwargs


@router.get("", response_model=list[MemberResponse])
def list_members(
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
) -> list[MemberResponse]:
    """Return all active members."""
    return MemberService.list_active(session)


@router.post("", response_model=MemberResponse, status_code=201)
def create_member(
    body: MemberCreate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> MemberResponse:
    """Create a new member."""
    return MemberService.create(
        session,
        auth_id=body.auth_id,
        last_name=body.last_name,
        first_name=body.first_name,
        email=body.email,
        group_name=body.group_name,
        position_name=body.position_name,
        supervisor_auth_id=body.supervisor_auth_id,
        operator=current_user,
    )


@router.put("/{auth_id}", response_model=MemberResponse)
def update_member(
    auth_id: str,
    body: MemberUpdate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> MemberResponse:
    """Update an existing member."""
    kwargs = _build_update_kwargs(body)
    return MemberService.update(session, auth_id=auth_id, operator=current_user, **kwargs)


@router.delete("/{auth_id}", status_code=204)
def delete_member(
    auth_id: str,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> None:
    """Soft-delete a member."""
    from src.api.dependencies import get_engine as _get_engine

    engine = _get_engine()
    MemberService.soft_delete(
        session, auth_id=auth_id, operator=current_user, engine=engine
    )
