from pydantic import BaseModel


class AssetCreate(BaseModel):
    asset_name: str
    auth_id: str
    identification_number: str
    storage_location: str | None = None


class AssetUpdate(BaseModel):
    asset_name: str | None = None
    auth_id: str | None = None
    identification_number: str | None = None
    storage_location: str | None = None


class AssetTableCreate(BaseModel):
    table_name: str
    description: str | None = None


class AssetTableResponse(BaseModel):
    table_name: str
    description: str | None

    model_config = {"from_attributes": True}
