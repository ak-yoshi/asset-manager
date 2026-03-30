from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.api.dependencies import csrf_protect, get_db, require_authenticated_user
from src.api.schemas.group import GroupCreate, GroupResponse, GroupUpdate
from src.services.group_service import GroupService

router = APIRouter(prefix="/api/groups", tags=["groups"])


@router.get("", response_model=list[GroupResponse])
def list_groups(
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
) -> list[GroupResponse]:
    """Return all groups."""
    return GroupService.list_all(session)


@router.post("", response_model=GroupResponse, status_code=201)
def create_group(
    body: GroupCreate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> GroupResponse:
    """Create a new group."""
    return GroupService.create(session, name=body.name)


@router.put("/{group_id}", response_model=GroupResponse)
def update_group(
    group_id: int,
    body: GroupUpdate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> GroupResponse:
    """Rename a group."""
    return GroupService.rename(session, group_id=group_id, new_name=body.name)


@router.delete("/{group_id}", status_code=204)
def delete_group(
    group_id: int,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> None:
    """Delete a group (fails if members are assigned)."""
    GroupService.delete(session, group_id=group_id)
