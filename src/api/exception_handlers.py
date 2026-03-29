from fastapi import Request
from fastapi.responses import JSONResponse

from src.services.exceptions import (
    DuplicateError,
    NotFoundError,
    ReferenceError,
    SupervisorConstraintError,
    ValidationError,
)


async def duplicate_error_handler(request: Request, exc: DuplicateError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


async def validation_error_handler(request: Request, exc: ValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


async def reference_error_handler(request: Request, exc: ReferenceError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


async def supervisor_constraint_handler(
    request: Request, exc: SupervisorConstraintError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})
