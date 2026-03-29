from pydantic import BaseModel


class LoginRequest(BaseModel):
    auth_id: str


class LoginResponse(BaseModel):
    auth_id: str
    message: str
