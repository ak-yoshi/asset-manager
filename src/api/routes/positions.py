from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.api.dependencies import csrf_protect, get_db, require_authenticated_user
from src.api.schemas.position import PositionCreate, PositionResponse, PositionUpdate
from src.services.position_service import PositionService

router = APIRouter(prefix="/api/positions", tags=["positions"])


@router.get("", response_model=list[PositionResponse])
def list_positions(
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
) -> list[PositionResponse]:
    """Return all positions."""
    return PositionService.list_all(session)


@router.post("", response_model=PositionResponse, status_code=201)
def create_position(
    body: PositionCreate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> PositionResponse:
    """Create a new position."""
    return PositionService.create(session, name=body.name, is_admin=body.is_admin)


@router.put("/{position_id}", response_model=PositionResponse)
def update_position(
    position_id: int,
    body: PositionUpdate,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> PositionResponse:
    """Update a position."""
    return PositionService.update(
        session, position_id=position_id, name=body.name, is_admin=body.is_admin
    )


@router.delete("/{position_id}", status_code=204)
def delete_position(
    position_id: int,
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> None:
    """Delete a position (fails if members are assigned)."""
    PositionService.delete(session, position_id=position_id)
