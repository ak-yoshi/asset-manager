"""Database engine and session management."""
import contextlib
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_SessionFactory: sessionmaker | None = None


def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    """Enable WAL mode and foreign key enforcement on every new connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_engine_for(db_path: Path) -> Engine:
    """Create a SQLite engine with WAL mode and FK support."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


def init_db(engine: Engine) -> None:
    """Create all tables defined in the metadata."""
    from src.models import Base  # import here to avoid circular imports

    Base.metadata.create_all(engine)
    global _SessionFactory
    _SessionFactory = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@contextlib.contextmanager
def get_session() -> Generator[Session, None, None]:
    """Yield a transactional database session."""
    if _SessionFactory is None:
        raise RuntimeError("Database has not been initialized. Call init_db() first.")
    session: Session = _SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
