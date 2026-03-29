import secrets

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from src.api.dependencies import AUTH_SESSION_KEY, CSRF_SESSION_KEY
from src.auth.auth_service import get_auth_provider

router = APIRouter(tags=["auth"])

# Templates instance — will be replaced by the one configured in web_app.py
# Routes that serve HTML reference this; the app overrides it after startup.
_templates: Jinja2Templates | None = None


def set_templates(templates: Jinja2Templates) -> None:
    """Called from web_app.py to inject the shared Jinja2Templates."""
    global _templates
    _templates = templates


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = "") -> HTMLResponse:
    """Render the login page."""
    assert _templates is not None
    token = request.session.get(CSRF_SESSION_KEY) or secrets.token_hex(32)
    request.session[CSRF_SESSION_KEY] = token
    return _templates.TemplateResponse(
        request,
        "login.html",
        {"csrf_token": token, "error": error},
    )


@router.post("/auth/login")
async def login(
    request: Request,
    auth_id: str = Form(...),
    csrf_token_form: str = Form(default="", alias="__csrf_token__"),
) -> RedirectResponse:
    """Process login form submission."""
    # CSRF check: compare form token with session token
    session_token = request.session.get(CSRF_SESSION_KEY, "")
    if not session_token or not secrets.compare_digest(session_token, csrf_token_form):
        return RedirectResponse("/login?error=csrf", status_code=303)

    provider = get_auth_provider()
    if not provider.authenticate(auth_id):
        return RedirectResponse("/login?error=1", status_code=303)

    # Rotate CSRF token on successful login
    new_token = secrets.token_hex(32)
    request.session[AUTH_SESSION_KEY] = auth_id
    request.session[CSRF_SESSION_KEY] = new_token
    return RedirectResponse("/ui", status_code=303)


@router.post("/auth/logout")
async def logout(request: Request) -> RedirectResponse:
    """Clear session and redirect to login. Validates CSRF token."""
    # Validate CSRF before clearing session
    session_token = request.session.get(CSRF_SESSION_KEY, "")
    form = await request.form()
    submitted = form.get("__csrf_token__", "")
    if not session_token or not secrets.compare_digest(session_token, submitted):
        raise HTTPException(status_code=403, detail="CSRF validation failed")

    request.session.clear()
    return RedirectResponse("/login", status_code=303)
