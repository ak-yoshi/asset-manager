from pydantic import BaseModel


class PositionCreate(BaseModel):
    name: str
    is_admin: bool = False


class PositionUpdate(BaseModel):
    name: str
    is_admin: bool


class PositionResponse(BaseModel):
    id: int
    name: str
    is_admin: bool

    model_config = {"from_attributes": True}
