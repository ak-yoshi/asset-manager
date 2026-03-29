import os
import secrets

import pytest

# Must set env vars before importing web_app to avoid SECRET_KEY crash
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))
os.environ.setdefault("AUTH_PROVIDER", "dummy")
os.environ.setdefault("DB_PATH", ":memory:")

from src.api.dependencies import get_engine  # noqa: E402  (import after env)
from web_app import app  # noqa: E402


def _reset_engine() -> None:
    """Reset the module-level engine singleton so each test session starts fresh."""
    import src.api.dependencies as deps

    deps._engine = None


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    """Ensure the in-memory DB is initialized once for the test session."""
    _reset_engine()
    get_engine()  # Initializes DB tables


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def get_login_csrf(client) -> str:
    """Fetch the login page and extract the CSRF token from the form."""
    resp = client.get("/login")
    # Parse token from HTML meta tag
    import re

    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', resp.text)
    return match.group(1) if match else ""


@pytest.fixture
def authenticated_client(client):
    """Return a client with a valid session."""
    login_csrf = get_login_csrf(client)
    client.post(
        "/auth/login",
        data={"auth_id": "test_operator", "__csrf_token__": login_csrf},
        follow_redirects=False,
    )
    # Login rotates CSRF token, so fetch the fresh one from /ui.
    csrf = get_login_csrf(client)
    if not csrf:
        resp = client.get("/ui")
        import re

        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', resp.text)
        csrf = match.group(1) if match else ""
    return client, csrf
