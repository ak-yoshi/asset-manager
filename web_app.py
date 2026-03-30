import os

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from src.api.dependencies import (
    CSRF_SESSION_KEY,
    get_engine,
    require_authenticated_user,
)
from src.api.exception_handlers import (
    duplicate_error_handler,
    not_found_handler,
    reference_error_handler,
    supervisor_constraint_handler,
    validation_error_handler,
)
from src.api.routes import assets, auth as auth_routes, groups, members, positions
from src.services.exceptions import (
    DuplicateError,
    NotFoundError,
    ReferenceError,
    SupervisorConstraintError,
    ValidationError,
)

# Secret key is mandatory - hard crash if missing
SECRET_KEY: str = os.environ["SECRET_KEY"]

app = FastAPI(title="Asset Manager Web", docs_url=None, redoc_url=None)

# Middleware
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, https_only=False)

# Static files
app.mount("/static", StaticFiles(directory="src/web/static"), name="static")

# Templates
templates = Jinja2Templates(directory="src/web/templates")

# Inject shared templates into the auth router
auth_routes.set_templates(templates)

# Ensure DB/session factory is initialized for request handlers that depend on get_session()
get_engine()

# Exception handlers
app.add_exception_handler(DuplicateError, duplicate_error_handler)
app.add_exception_handler(NotFoundError, not_found_handler)
app.add_exception_handler(ValidationError, validation_error_handler)
app.add_exception_handler(ReferenceError, reference_error_handler)
app.add_exception_handler(SupervisorConstraintError, supervisor_constraint_handler)

# API and auth routers
app.include_router(auth_routes.router)
app.include_router(members.router)
app.include_router(groups.router)
app.include_router(positions.router)
app.include_router(assets.router)


@app.get("/", response_class=RedirectResponse)
async def root() -> RedirectResponse:
    """Redirect root to login."""
    return RedirectResponse("/login", status_code=303)


@app.get("/ui", response_class=HTMLResponse)
async def main_page(
    request: Request,
    current_user: str = Depends(require_authenticated_user),
) -> HTMLResponse:
    """Serve the main application page."""
    csrf_token = request.session.get(CSRF_SESSION_KEY, "")
    return templates.TemplateResponse(
        request,
        "main.html",
        {"csrf_token": csrf_token, "current_user": current_user},
    )
