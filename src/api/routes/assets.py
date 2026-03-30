from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.api.dependencies import csrf_protect, get_db, get_engine, require_authenticated_user
from src.api.schemas.asset import (
    AssetCreate,
    AssetTableCreate,
    AssetTableResponse,
    AssetUpdate,
)
from src.services.asset_metadata_service import AssetMetadataService
from src.services.asset_service import AssetService

router = APIRouter(prefix="/api", tags=["assets"])


@router.get("/asset-tables", response_model=list[AssetTableResponse])
def list_asset_tables(
    session: Session = Depends(get_db),
    current_user: str = Depends(require_authenticated_user),
) -> list[AssetTableResponse]:
    """Return all registered asset table definitions."""
    return AssetMetadataService.list_tables(session)


@router.post("/asset-tables", response_model=AssetTableResponse, status_code=201)
def create_asset_table(
    body: AssetTableCreate,
    session: Session = Depends(get_db),
    engine: Engine = Depends(get_engine),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> AssetTableResponse:
    """Register and create a new dynamic asset table."""
    return AssetMetadataService.create_asset_table(
        session,
        engine=engine,
        table_name=body.table_name,
        description=body.description,
        operator=current_user,
    )


@router.get("/assets/{table_name}", response_model=list[dict[str, Any]])
def list_assets(
    table_name: str,
    session: Session = Depends(get_db),
    engine: Engine = Depends(get_engine),
    current_user: str = Depends(require_authenticated_user),
) -> list[dict[str, Any]]:
    """Return all active assets from the specified table."""
    return AssetService.list_assets(session, engine=engine, table_name=table_name)


@router.post("/assets/{table_name}", status_code=201)
def create_asset(
    table_name: str,
    body: AssetCreate,
    session: Session = Depends(get_db),
    engine: Engine = Depends(get_engine),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> dict[str, Any]:
    """Add a new asset record to the specified table."""
    asset_id = AssetService.add(
        session,
        engine=engine,
        table_name=table_name,
        asset_name=body.asset_name,
        auth_id=body.auth_id,
        identification_number=body.identification_number,
        storage_location=body.storage_location,
        operator=current_user,
    )
    assets = AssetService.list_assets(
        session, engine=engine, table_name=table_name, include_deleted=True
    )
    for asset in assets:
        if asset.get("id") == asset_id:
            return asset
    return {"id": asset_id}


@router.put("/assets/{table_name}/{asset_id}")
def update_asset(
    table_name: str,
    asset_id: int,
    body: AssetUpdate,
    session: Session = Depends(get_db),
    engine: Engine = Depends(get_engine),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> dict[str, Any]:
    """Update an asset record."""
    fields = {
        k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None
    }
    AssetService.update(
        session,
        engine=engine,
        table_name=table_name,
        asset_id=asset_id,
        operator=current_user,
        **fields,
    )
    assets = AssetService.list_assets(
        session, engine=engine, table_name=table_name, include_deleted=True
    )
    for asset in assets:
        if asset.get("id") == asset_id:
            return asset
    return {"id": asset_id}


@router.delete("/assets/{table_name}/{asset_id}", status_code=204)
def delete_asset(
    table_name: str,
    asset_id: int,
    session: Session = Depends(get_db),
    engine: Engine = Depends(get_engine),
    current_user: str = Depends(require_authenticated_user),
    _: None = Depends(csrf_protect),
) -> None:
    """Soft-delete an asset record."""
    AssetService.soft_delete(
        session,
        engine=engine,
        table_name=table_name,
        asset_id=asset_id,
        operator=current_user,
    )
