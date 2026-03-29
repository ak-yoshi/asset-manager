import os
import secrets
from pathlib import Path
from typing import Generator

from fastapi import HTTPException, Request
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from src.db.session import create_engine_for, get_session, init_db

# Session key constants
CSRF_SESSION_KEY = "__csrf_token__"
AUTH_SESSION_KEY = "auth_id"

# Module-level engine singleton (one per process)
_engine: Engine | None = None


def get_engine() -> Engine:
    """Return (or lazily create) the shared SQLAlchemy engine."""
    global _engine
    if _engine is None:
        db_path_str = os.environ.get("DB_PATH", "data/app.db")
        if db_path_str == ":memory:":
            from sqlalchemy import create_engine
            from sqlalchemy.pool import StaticPool

            _engine = create_engine(
                "sqlite:///:memory:",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )
        else:
            _engine = create_engine_for(Path(db_path_str))
        init_db(_engine)
    return _engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a transactional DB session."""
    # Ensure session factory has been initialized before opening a session.
    get_engine()
    with get_session() as session:
        yield session


def require_authenticated_user(request: Request) -> str:
    """FastAPI dependency that returns the logged-in auth_id or raises 401."""
    auth_id = request.session.get(AUTH_SESSION_KEY)
    if not auth_id:
        raise HTTPException(
            status_code=307,
            headers={"Location": "/login"},
            detail="Authentication required",
        )
    return auth_id


async def csrf_protect(request: Request) -> None:
    """FastAPI dependency that validates CSRF token on state-changing requests."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    session_token = request.session.get(CSRF_SESSION_KEY)
    content_type = request.headers.get("content-type", "")
    if (
        "application/x-www-form-urlencoded" in content_type
        or "multipart/form-data" in content_type
    ):
        form = await request.form()
        submitted = form.get(CSRF_SESSION_KEY)
    else:
        submitted = request.headers.get("X-CSRF-Token")
    if not session_token or not secrets.compare_digest(session_token, submitted or ""):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
