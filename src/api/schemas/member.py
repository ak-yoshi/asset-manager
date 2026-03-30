from pydantic import BaseModel, EmailStr


class MemberCreate(BaseModel):
    auth_id: str
    last_name: str
    first_name: str
    email: EmailStr
    group_id: int
    position_id: int
    supervisor_auth_id: str | None = None


class MemberUpdate(BaseModel):
    last_name: str | None = None
    first_name: str | None = None
    email: EmailStr | None = None
    group_id: int | None = None
    position_id: int | None = None
    supervisor_auth_id: str | None = None  # None = clear supervisor; absent = no change


class MemberResponse(BaseModel):
    auth_id: str
    last_name: str
    first_name: str
    email: str
    group_id: int
    position_id: int
    supervisor_auth_id: str | None

    model_config = {"from_attributes": True}
