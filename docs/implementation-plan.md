# Implementation Plan — Personnel Management System

> Branch: `feature/personnel-management`  
> Working directory: `/home/yoshi/work/asset-manager`  
> Date: 2026-03-27  
> Stack: Python 3.12 · SQLAlchemy 2.x · Alembic · Pydantic v2 · Click · SQLite3

---

## Reading Guide

Each task lists:
- **Files** — files to create or modify
- **Implement** — exact class/function names and key behaviours
- **Depends on** — task numbers that must be complete first
- **Verify** — concrete commands or checks that prove the task is done

Parallelisable groups are called out at the end of the plan.

---

## T01 — Environment & Project Bootstrap

**Files:** `pyproject.toml` (modify)

**Implement:**

1. Create and check out the feature branch:
   ```bash
   git checkout -b feature/personnel-management
   ```

2. Add runtime dependencies to `pyproject.toml` `[project] dependencies`:
   ```toml
   dependencies = [
     "sqlalchemy>=2.0",
     "alembic>=1.13",
     "pydantic>=2.0",
     "click>=8.1",
   ]
   ```

3. Add dev dependencies for the test helper:
   ```toml
   [project.optional-dependencies]
   dev = ["pytest>=8.0"]
   ```

4. Install all dependencies:
   ```bash
   uv sync
   ```

5. Pin the project entry point (add to `pyproject.toml`):
   ```toml
   [project.scripts]
   personnel = "main:cli"
   ```

6. Install in editable mode so `src/` imports resolve:
   ```bash
   uv pip install -e .
   ```

**Depends on:** nothing

**Verify:**
```bash
uv run python -c "import sqlalchemy, alembic, pydantic, click; print('OK')"
# Expected output: OK
python -c "import sqlalchemy; print(sqlalchemy.__version__)"
# Must print 2.x.x
python -c "import pydantic; print(pydantic.__version__)"
# Must print 2.x.x
```

---

## T02 — .gitignore & data/ Directory

**Files:** `.gitignore` (create or modify), `data/.gitkeep` (create)

**Implement:**

Create or update `.gitignore` at the repo root to include at minimum:
```
# Runtime database files
data/

# Python artefacts
__pycache__/
*.pyc
*.pyo
.venv/
*.egg-info/
dist/
build/

# IDE
.vscode/
.idea/

# uv
.uv/
uv.lock
```

Create `data/` directory with a placeholder so it exists on disk:
```bash
mkdir -p data
touch data/.gitkeep
```

Add `data/.gitkeep` to `.gitignore` exception so the directory is tracked but its contents are not:
```
# Keep the data directory itself but ignore its contents
data/*
!data/.gitkeep
```

**Depends on:** nothing (can run in parallel with T01)

**Verify:**
```bash
git status
# data/ directory should appear but data/app.db (if created) must NOT appear
git check-ignore -v data/app.db
# Expected: .gitignore:<line>:data/*    data/app.db
```

---

## T03 — Alembic Initialisation

**Files:** `alembic.ini` (create), `alembic/env.py` (create), `alembic/versions/` (create empty dir)

**Implement:**

1. Run the Alembic init command to scaffold the migration environment:
   ```bash
   uv run alembic init alembic
   ```
   This creates `alembic.ini` and `alembic/env.py`.

2. Edit `alembic.ini` — change the `sqlalchemy.url` line to point at the
   SQLite database that `main.py` will use:
   ```ini
   sqlalchemy.url = sqlite:///data/app.db
   ```

> **Note:** `alembic/env.py` will be fully configured in **T10** after the
> models package exists. Leave the generated `env.py` unchanged for now.

**Depends on:** T01

**Verify:**
```bash
ls alembic/
# Expected: env.py  README  script.py.mako  versions/
cat alembic.ini | grep sqlalchemy.url
# Expected: sqlalchemy.url = sqlite:///data/app.db
```

---

## T04 — Source Package Skeleton

**Files:** `src/__init__.py`, `src/db/__init__.py`, `src/models/__init__.py`,
`src/services/__init__.py`, `src/cli/__init__.py`

**Implement:**

Create all five files as empty (or docstring-only) `__init__.py` files so that
Python treats each directory as a package:

```bash
mkdir -p src/db src/models src/services src/cli
touch src/__init__.py src/db/__init__.py src/models/__init__.py \
      src/services/__init__.py src/cli/__init__.py
```

Each file is intentionally empty at this stage; content is added in later tasks.

**Depends on:** T01

**Verify:**
```bash
uv run python -c "import src; import src.db; import src.models; import src.services; import src.cli; print('OK')"
# Expected: OK
```

---

## T05 — DB Session Module

**Files:** `src/db/session.py`

**Implement:**

Define three public symbols. Use SQLAlchemy 2.x `create_engine` with
`NullPool` to prevent cross-thread connection sharing, and attach an engine
event hook to run `PRAGMA` statements on every new connection:

```python
# src/db/session.py

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

DB_URL_DEFAULT: str = "sqlite:///data/app.db"


def create_engine_for(db_path: str) -> Engine:
    ...

def init_db(engine: Engine) -> None:
    ...

@contextmanager
def get_session(engine: Engine) -> Generator[Session, None, None]:
    ...
```

### `create_engine_for(db_path: str) -> Engine`

- Build SQLite URL: `f"sqlite:///{db_path}"` (accepts relative or absolute path)
- Call `create_engine(url, poolclass=NullPool, connect_args={"check_same_thread": False}, echo=False)`
- Register an `@event.listens_for(engine, "connect")` listener that executes
  the following on every new connection:
  ```sql
  PRAGMA journal_mode=WAL;
  PRAGMA foreign_keys=ON;
  PRAGMA wal_autocheckpoint=1000;
  ```
  Use raw `dbapi_connection.execute(...)` inside the listener (this fires
  before SQLAlchemy wraps the connection; using `text()` is not possible here).
- Return the engine.

### `init_db(engine: Engine) -> None`

- Import `Base` from `src.models.base` (lazy import inside function body to
  avoid circular imports at module load time).
- Call `Base.metadata.create_all(engine)`.
- This is idempotent — safe to call on every startup.

### `get_session(engine: Engine) -> Generator[Session, None, None]`

- Use `@contextmanager`.
- Create `session = Session(engine)`.
- `try: yield session; session.commit()`
- `except: session.rollback(); raise`
- `finally: session.close()`

**Depends on:** T04

**Verify:**
```bash
# Smoke-test: engine creation and PRAGMA setup
uv run python - <<'EOF'
from src.db.session import create_engine_for
engine = create_engine_for("data/test_session.db")
with engine.connect() as conn:
    row = conn.execute(__import__("sqlalchemy").text("PRAGMA journal_mode")).fetchone()
    assert row[0].lower() == "wal", f"Expected WAL, got {row[0]}"
    row2 = conn.execute(__import__("sqlalchemy").text("PRAGMA foreign_keys")).fetchone()
    assert row2[0] == 1, f"Expected foreign_keys=1, got {row2[0]}"
print("session.py OK")
EOF
rm -f data/test_session.db data/test_session.db-wal data/test_session.db-shm
```

---

## T06 — Declarative Base & TimestampMixin

**Files:** `src/models/base.py`

**Implement:**

```python
# src/models/base.py

from datetime import datetime, timezone

from sqlalchemy.orm import DeclarativeBase, MappedColumn, mapped_column


def _utcnow() -> datetime:
    """Return the current UTC datetime (timezone-naive for SQLite compatibility)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Project-wide declarative base. All ORM models inherit from this."""


class TimestampMixin:
    """
    Adds created_at / updated_at columns to any ORM model.
    Both use timezone-naive UTC datetimes for SQLite compatibility.
    """
    created_at: MappedColumn[datetime] = mapped_column(
        default=_utcnow,
        nullable=False,
    )
    updated_at: MappedColumn[datetime] = mapped_column(
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )
```

**Key notes:**

- `_utcnow` returns a timezone-naive datetime because SQLite stores
  datetimes as TEXT/REAL and SQLAlchemy's `DateTime` type does not apply
  timezone conversion; using naive UTC is the safe, consistent choice.
- `onupdate=_utcnow` ensures `updated_at` is refreshed automatically
  when SQLAlchemy issues an UPDATE for the row.
- Do **not** use `datetime.utcnow()` (deprecated in Python 3.12).

**Depends on:** T04

**Verify:**
```bash
uv run python -c "
from src.models.base import Base, TimestampMixin
print('Base MRO:', Base.__mro__)
print('TimestampMixin attrs:', [a for a in dir(TimestampMixin) if not a.startswith('_')])
print('base.py OK')
"
```

---

## T07 — Group & Position Models

**Files:** `src/models/group.py`, `src/models/position.py`

**Implement both files before T08; they are independent of each other.**

### `src/models/group.py`

```python
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base


class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(unique=True, nullable=False)

    def __repr__(self) -> str:
        return f"Group(id={self.id!r}, name={self.name!r})"
```

### `src/models/position.py`

```python
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(unique=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(nullable=False)

    def __repr__(self) -> str:
        return f"Position(id={self.id!r}, name={self.name!r}, is_admin={self.is_admin!r})"
```

**Depends on:** T06

**Verify:**
```bash
uv run python -c "
from src.models.group import Group
from src.models.position import Position
from src.models.base import Base
print('groups table cols:', [c.name for c in Group.__table__.columns])
print('positions table cols:', [c.name for c in Position.__table__.columns])
assert 'id' in [c.name for c in Group.__table__.columns]
assert 'is_admin' in [c.name for c in Position.__table__.columns]
print('group.py / position.py OK')
"
```

---

## T08 — Member Model

**Files:** `src/models/member.py`

**Implement:**

```python
from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin


class Member(Base, TimestampMixin):
    __tablename__ = "members"
    __table_args__ = (
        Index("ix_members_email", "email"),
        Index("ix_members_full_name", "last_name", "first_name"),
    )

    auth_id: Mapped[str] = mapped_column(primary_key=True)
    last_name: Mapped[str] = mapped_column(nullable=False)
    first_name: Mapped[str] = mapped_column(nullable=False)
    email: Mapped[str] = mapped_column(unique=True, nullable=False)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="RESTRICT"), nullable=False
    )
    position_id: Mapped[int] = mapped_column(
        ForeignKey("positions.id", ondelete="RESTRICT"), nullable=False
    )
    supervisor_auth_id: Mapped[str | None] = mapped_column(
        ForeignKey("members.auth_id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    group: Mapped[Group] = relationship("Group", lazy="select")
    position: Mapped[Position] = relationship("Position", lazy="select")
    supervisor: Mapped[Member | None] = relationship(
        "Member",
        remote_side="Member.auth_id",
        foreign_keys="Member.supervisor_auth_id",
        lazy="select",
    )
    history: Mapped[list[MemberHistory]] = relationship(
        "MemberHistory",
        back_populates="member",
        order_by="MemberHistory.changed_at.desc()",
        lazy="select",
    )

    @property
    def full_name(self) -> str:
        return f"{self.last_name} {self.first_name}"

    def __repr__(self) -> str:
        return f"Member(auth_id={self.auth_id!r}, full_name={self.full_name!r})"
```

**Key notes:**

- `from __future__ import annotations` enables forward-reference strings
  for the self-referential `supervisor` relationship without quoted strings.
- `remote_side="Member.auth_id"` identifies the *one* side of the
  self-referential many-to-one; `foreign_keys` disambiguates from the
  member → supervisor join.
- `ondelete="SET NULL"` on `supervisor_auth_id` FK means the DB will
  automatically NULL the column if a supervisor is hard-deleted (though
  members are only soft-deleted in normal operation).
- `ondelete="RESTRICT"` on group/position FKs prevents accidental hard
  deletion of a group or position that has active members (DB-level guard
  complementing the service-level check).
- Two composite indexes cover the primary query patterns: email lookups
  and full-name search.
- `Group` and `MemberHistory` are referenced as strings because the
  imports would create circular dependencies; SQLAlchemy resolves them
  lazily via the registry.

**Depends on:** T07

**Verify:**
```bash
uv run python -c "
from src.models.member import Member
cols = {c.name for c in Member.__table__.columns}
expected = {'auth_id','last_name','first_name','email',
            'group_id','position_id','supervisor_auth_id',
            'deleted_at','created_at','updated_at'}
missing = expected - cols
assert not missing, f'Missing columns: {missing}'
fks = {fk.target_fullname for fk in Member.__table__.foreign_keys}
print('FKs:', fks)
assert 'groups.id' in fks
assert 'positions.id' in fks
assert 'members.auth_id' in fks
print('member.py OK')
"
```

---

## T09 — MemberHistory Model

**Files:** `src/models/member_history.py`

**Implement:**

```python
from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .member import Member   # noqa: F401 — needed for FK resolution


class MemberHistory(Base):
    __tablename__ = "member_history"
    __table_args__ = (
        Index("ix_member_history_auth_id", "auth_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    auth_id: Mapped[str] = mapped_column(
        ForeignKey("members.auth_id", ondelete="CASCADE"), nullable=False
    )
    field_name: Mapped[str] = mapped_column(nullable=False)
    old_value: Mapped[str | None] = mapped_column(nullable=True)
    new_value: Mapped[str | None] = mapped_column(nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        default=lambda: __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).replace(tzinfo=None),
        nullable=False,
    )
    changed_by: Mapped[str] = mapped_column(nullable=False)

    member: Mapped[Member] = relationship(
        "Member", back_populates="history", lazy="select"
    )

    def __repr__(self) -> str:
        return (
            f"MemberHistory(id={self.id!r}, auth_id={self.auth_id!r}, "
            f"field={self.field_name!r}, changed_by={self.changed_by!r})"
        )
```

**Key notes:**

- `ondelete="CASCADE"` on `auth_id` FK: if a member row is hard-deleted
  (which should not happen normally — soft delete is preferred), history
  rows are cleaned up automatically.
- `Index("ix_member_history_auth_id", "auth_id")` makes
  `get_history_for_member` queries fast.
- The `changed_at` default uses an inline lambda to avoid importing
  `_utcnow` from `base.py` and creating a circular import.  
  Alternatively, import `_utcnow` from `base` if the implementer prefers
  explicit imports — either is acceptable.

**Depends on:** T08

**Verify:**
```bash
uv run python -c "
from src.models.member_history import MemberHistory
cols = {c.name for c in MemberHistory.__table__.columns}
expected = {'id','auth_id','field_name','old_value','new_value','changed_at','changed_by'}
assert expected == cols, f'Column mismatch: {cols ^ expected}'
fks = {fk.target_fullname for fk in MemberHistory.__table__.foreign_keys}
assert 'members.auth_id' in fks
print('member_history.py OK')
"
```

---

## T10 — Models Package Init (Alembic Discovery)

**Files:** `src/models/__init__.py` (modify)

**Implement:**

Replace the empty `__init__.py` with re-exports of every ORM class so that
`from src.models import *` imports all models into the same module scope.
Alembic's `env.py` will import from here to ensure `Base.metadata` is
populated before `autogenerate` runs.

```python
# src/models/__init__.py

from .base import Base, TimestampMixin
from .group import Group
from .member import Member
from .member_history import MemberHistory
from .position import Position

__all__ = [
    "Base",
    "TimestampMixin",
    "Group",
    "Position",
    "Member",
    "MemberHistory",
]
```

**Depends on:** T07, T08, T09

**Verify:**
```bash
uv run python -c "
from src.models import Base, Group, Position, Member, MemberHistory
tables = set(Base.metadata.tables.keys())
expected = {'groups', 'positions', 'members', 'member_history'}
assert expected == tables, f'Tables mismatch: {tables ^ expected}'
print('models/__init__.py OK — all tables registered:', tables)
"
```

---

## T11 — Alembic env.py Configuration & First Migration

**Files:** `alembic/env.py` (modify), `alembic/versions/<hash>_initial_schema.py` (generate)

**Implement:**

### Step A — Edit `alembic/env.py`

Replace the `target_metadata = None` line and the import block at the top
of the generated `env.py` with the following (preserve all other generated
code):

```python
# At the top of alembic/env.py, after the existing imports:
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.models import Base          # noqa: E402 — registers all tables
target_metadata = Base.metadata
```

The `run_migrations_offline()` and `run_migrations_online()` functions
generated by Alembic need no other changes — they already reference
`target_metadata`.

### Step B — Generate the initial migration

```bash
uv run alembic revision --autogenerate -m "initial_schema"
```

### Step C — Inspect the generated migration

Open `alembic/versions/<hash>_initial_schema.py` and verify that `upgrade()`
contains `op.create_table` calls for all four tables:
- `groups`
- `positions`
- `members` (with FK constraints)
- `member_history` (with FK constraint)

Verify that the correct indexes are present:
- `ix_members_email` on `members.email`
- `ix_members_full_name` on `members(last_name, first_name)`
- `ix_member_history_auth_id` on `member_history.auth_id`

### Step D — Apply the migration

```bash
uv run alembic upgrade head
```

**Depends on:** T03, T05, T10

**Verify:**
```bash
uv run alembic current
# Must print the revision ID with "(head)"

uv run python -c "
import sqlite3
conn = sqlite3.connect('data/app.db')
tables = {r[0] for r in conn.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall()}
print('Tables in DB:', tables)
expected = {'groups', 'positions', 'members', 'member_history', 'alembic_version'}
assert expected <= tables, f'Missing tables: {expected - tables}'
# Verify WAL mode
row = conn.execute('PRAGMA journal_mode').fetchone()
print('journal_mode:', row[0])
conn.close()
print('Migration OK')
"
```

---

## T12 — Schema Registry

**Files:** `src/db/registry.py`

**Implement:**

```python
# src/db/registry.py

from dataclasses import dataclass, field

from sqlalchemy import Engine, MetaData


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    type_name: str        # e.g. "TEXT", "INTEGER", "DATETIME", "BOOLEAN"
    nullable: bool
    primary_key: bool
    foreign_keys: list[str] = field(default_factory=list)  # e.g. ["groups.id"]


class SchemaRegistry:
    """
    Read-only runtime introspection of the live database schema.
    Reflects SQLAlchemy MetaData from the engine on first access (lazy).
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._metadata: MetaData | None = None

    def _ensure_reflected(self) -> MetaData:
        if self._metadata is None:
            self.refresh()
        assert self._metadata is not None
        return self._metadata

    def refresh(self) -> None:
        """Re-reflect metadata from the database (call after migrations)."""
        meta = MetaData()
        with self._engine.connect() as conn:
            meta.reflect(bind=conn)
        self._metadata = meta

    def get_table_names(self) -> list[str]:
        """Return sorted list of all table names present in the database."""
        return sorted(self._ensure_reflected().tables.keys())

    def table_exists(self, table_name: str) -> bool:
        return table_name in self._ensure_reflected().tables

    def get_columns(self, table_name: str) -> list[ColumnInfo]:
        """
        Return column metadata for the given table.
        Raises KeyError if table_name is not found.
        """
        meta = self._ensure_reflected()
        try:
            table = meta.tables[table_name]
        except KeyError:
            raise KeyError(f"Table '{table_name}' not found in schema")

        result: list[ColumnInfo] = []
        for col in table.columns:
            fks = [
                f"{fk.column.table.name}.{fk.column.name}"
                for fk in col.foreign_keys
            ]
            result.append(
                ColumnInfo(
                    name=col.name,
                    type_name=type(col.type).__name__.upper(),
                    nullable=col.nullable,
                    primary_key=col.primary_key,
                    foreign_keys=fks,
                )
            )
        return result
```

**Depends on:** T05, T11 (database must exist for `refresh()` to work in tests)

**Verify:**
```bash
uv run python - <<'EOF'
from src.db.session import create_engine_for
from src.db.registry import SchemaRegistry

engine = create_engine_for("data/app.db")
reg = SchemaRegistry(engine)

tables = reg.get_table_names()
print("Tables:", tables)
assert "members" in tables
assert "groups" in tables

cols = reg.get_columns("members")
col_names = {c.name for c in cols}
assert "auth_id" in col_names
assert "email" in col_names

# FK check
fk_cols = [c for c in cols if c.foreign_keys]
print("FK columns:", [(c.name, c.foreign_keys) for c in fk_cols])
assert any("groups.id" in c.foreign_keys for c in fk_cols)

# Table-not-found raises KeyError
try:
    reg.get_columns("nonexistent")
    assert False, "Should have raised KeyError"
except KeyError:
    pass

print("registry.py OK")
EOF
```

---

## T13 — Service Exceptions

**Files:** `src/services/exceptions.py`

**Implement:**

```python
# src/services/exceptions.py


class PersonnelError(Exception):
    """Base domain exception for the personnel management system."""


class NotFoundError(PersonnelError):
    """Entity not found by the given identifier."""


class DuplicateError(PersonnelError):
    """Unique-constraint violation (auth_id, email, full name, or group/position name)."""


class ReferentialIntegrityError(PersonnelError):
    """Delete rejected because one or more active members reference this row."""


class SupervisorConstraintError(PersonnelError):
    """
    supervisor_auth_id violates the is_admin invariant:
      - is_admin=True  → supervisor_auth_id MUST be NULL
      - is_admin=False → supervisor_auth_id MUST NOT be NULL
    """


class ValidationError(PersonnelError):
    """Input value failed Pydantic or business-rule validation."""
```

**Depends on:** T04

**Verify:**
```bash
uv run python -c "
from src.services.exceptions import (
    PersonnelError, NotFoundError, DuplicateError,
    ReferentialIntegrityError, SupervisorConstraintError, ValidationError,
)
assert issubclass(NotFoundError, PersonnelError)
assert issubclass(DuplicateError, PersonnelError)
assert issubclass(ReferentialIntegrityError, PersonnelError)
assert issubclass(SupervisorConstraintError, PersonnelError)
assert issubclass(ValidationError, PersonnelError)
print('exceptions.py OK')
"
```

---

## T14 — HistoryService

**Files:** `src/services/history_service.py`

**Implement:**

```python
# src/services/history_service.py

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.member_history import MemberHistory


class HistoryService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record_change(
        self,
        *,
        auth_id: str,
        field_name: str,
        old_value: str | None,
        new_value: str | None,
        changed_by: str,
    ) -> MemberHistory:
        """
        Append one field-level diff record to member_history.
        Does NOT commit — caller owns the transaction.
        """
        entry = MemberHistory(
            auth_id=auth_id,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            changed_at=datetime.now(timezone.utc).replace(tzinfo=None),
            changed_by=changed_by,
        )
        self._session.add(entry)
        return entry

    def get_history_for_member(
        self,
        auth_id: str,
        *,
        limit: int = 200,
    ) -> list[MemberHistory]:
        """
        Return history for the given auth_id, newest-first.
        Does NOT check whether the member is active — history persists
        through soft-delete.
        """
        stmt = (
            select(MemberHistory)
            .where(MemberHistory.auth_id == auth_id)
            .order_by(MemberHistory.changed_at.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())
```

**Depends on:** T09, T13

**Verify:**
```bash
uv run python - <<'EOF'
from src.db.session import create_engine_for, init_db, get_session
from src.services.history_service import HistoryService

engine = create_engine_for("data/app.db")

# Insert a raw member row first (no FK violation via direct SQL for test only)
with engine.connect() as conn:
    conn.execute(__import__("sqlalchemy").text("""
        INSERT OR IGNORE INTO groups(name) VALUES ('TestGroup')
    """))
    conn.execute(__import__("sqlalchemy").text("""
        INSERT OR IGNORE INTO positions(name, is_admin) VALUES ('TestPos', 1)
    """))
    row = conn.execute(__import__("sqlalchemy").text(
        "SELECT id FROM groups WHERE name='TestGroup'"
    )).fetchone()
    gid = row[0]
    row2 = conn.execute(__import__("sqlalchemy").text(
        "SELECT id FROM positions WHERE name='TestPos'"
    )).fetchone()
    pid = row2[0]
    conn.execute(__import__("sqlalchemy").text(f"""
        INSERT OR IGNORE INTO members(auth_id, last_name, first_name, email,
            group_id, position_id, created_at, updated_at)
        VALUES ('test-hist', 'Test', 'User', 'testhist@example.com',
                {gid}, {pid}, datetime('now'), datetime('now'))
    """))
    conn.commit()

with get_session(engine) as session:
    svc = HistoryService(session)
    entry = svc.record_change(
        auth_id="test-hist",
        field_name="email",
        old_value="old@example.com",
        new_value="new@example.com",
        changed_by="system",
    )
    session.flush()
    assert entry.id is not None

    history = svc.get_history_for_member("test-hist")
    assert len(history) >= 1
    assert history[0].field_name == "email"

print("history_service.py OK")
EOF
```

---

## T15 — GroupService

**Files:** `src/services/group_service.py`

**Implement:**

Define an internal Pydantic v2 DTO for input validation. Use
`model_config = ConfigDict(extra="forbid")` to reject unknown fields.

```python
# src/services/group_service.py

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.group import Group
from src.models.member import Member
from src.services.exceptions import DuplicateError, NotFoundError, ReferentialIntegrityError


class _GroupCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()


class GroupService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, *, name: str) -> Group:
        """
        Create a new group.
        Raises DuplicateError if name already exists.
        """
        _GroupCreateInput(name=name)  # validate
        existing = self._session.scalar(select(Group).where(Group.name == name))
        if existing is not None:
            raise DuplicateError(f"Group name '{name}' already exists.")
        group = Group(name=name)
        self._session.add(group)
        self._session.flush()
        return group

    def get_by_id(self, group_id: int) -> Group:
        """Raises NotFoundError if absent."""
        group = self._session.get(Group, group_id)
        if group is None:
            raise NotFoundError(f"Group id={group_id} not found.")
        return group

    def list_all(self) -> list[Group]:
        """Return all groups ordered by name ASC."""
        stmt = select(Group).order_by(Group.name)
        return list(self._session.scalars(stmt).all())

    def delete(self, group_id: int) -> None:
        """
        Hard-delete a group.
        Raises NotFoundError if group_id is absent.
        Raises ReferentialIntegrityError if any active member references it.
        """
        group = self.get_by_id(group_id)  # raises NotFoundError if absent
        active_count = self._session.scalar(
            select(Member)
            .where(Member.group_id == group_id)
            .where(Member.deleted_at.is_(None))
        )
        if active_count is not None:
            raise ReferentialIntegrityError(
                f"Cannot delete group id={group_id}: active members reference it."
            )
        self._session.delete(group)
        self._session.flush()
```

**Key notes:**

- `session.flush()` propagates changes to the DB within the current
  transaction without committing; the caller (CLI/`get_session` context
  manager) commits.
- The referential-integrity check queries `Member.deleted_at IS NULL` —
  soft-deleted members do not block group deletion.

**Depends on:** T07, T13

**Verify:**
```bash
uv run python - <<'EOF'
from src.db.session import create_engine_for, get_session
from src.services.group_service import GroupService
from src.services.exceptions import DuplicateError, NotFoundError

engine = create_engine_for("data/app.db")

with get_session(engine) as session:
    svc = GroupService(session)
    g = svc.create(name="Engineering")
    assert g.id is not None
    print(f"Created: {g}")

    g2 = svc.get_by_id(g.id)
    assert g2.name == "Engineering"

    all_groups = svc.list_all()
    assert any(x.name == "Engineering" for x in all_groups)

    # Duplicate check
    try:
        svc.create(name="Engineering")
        assert False, "Should raise DuplicateError"
    except DuplicateError:
        pass

    # NotFound check
    try:
        svc.get_by_id(999999)
        assert False, "Should raise NotFoundError"
    except NotFoundError:
        pass

print("group_service.py OK")
EOF
```

---

## T16 — PositionService

**Files:** `src/services/position_service.py`

**Implement:**

Mirror the pattern from `GroupService` with the addition of the `is_admin`
boolean field:

```python
# src/services/position_service.py

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.member import Member
from src.models.position import Position
from src.services.exceptions import DuplicateError, NotFoundError, ReferentialIntegrityError


class _PositionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    is_admin: bool

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()


class PositionService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, *, name: str, is_admin: bool) -> Position:
        """
        Create a new position.
        Raises DuplicateError if name already exists.
        """
        _PositionCreateInput(name=name, is_admin=is_admin)
        existing = self._session.scalar(select(Position).where(Position.name == name))
        if existing is not None:
            raise DuplicateError(f"Position name '{name}' already exists.")
        position = Position(name=name, is_admin=is_admin)
        self._session.add(position)
        self._session.flush()
        return position

    def get_by_id(self, position_id: int) -> Position:
        """Raises NotFoundError if absent."""
        position = self._session.get(Position, position_id)
        if position is None:
            raise NotFoundError(f"Position id={position_id} not found.")
        return position

    def list_all(self) -> list[Position]:
        """Return all positions ordered by name ASC."""
        stmt = select(Position).order_by(Position.name)
        return list(self._session.scalars(stmt).all())

    def delete(self, position_id: int) -> None:
        """
        Hard-delete a position.
        Raises NotFoundError if position_id is absent.
        Raises ReferentialIntegrityError if any active member references it.
        """
        position = self.get_by_id(position_id)
        active_count = self._session.scalar(
            select(Member)
            .where(Member.position_id == position_id)
            .where(Member.deleted_at.is_(None))
        )
        if active_count is not None:
            raise ReferentialIntegrityError(
                f"Cannot delete position id={position_id}: active members reference it."
            )
        self._session.delete(position)
        self._session.flush()
```

**Depends on:** T09, T13

**Verify:**
```bash
uv run python - <<'EOF'
from src.db.session import create_engine_for, get_session
from src.services.position_service import PositionService
from src.services.exceptions import DuplicateError, NotFoundError

engine = create_engine_for("data/app.db")

with get_session(engine) as session:
    svc = PositionService(session)
    p = svc.create(name="Director", is_admin=True)
    assert p.id is not None
    assert p.is_admin is True

    p2 = svc.get_by_id(p.id)
    assert p2.name == "Director"

    try:
        svc.create(name="Director", is_admin=False)
        assert False, "Should raise DuplicateError"
    except DuplicateError:
        pass

    try:
        svc.get_by_id(999999)
        assert False, "Should raise NotFoundError"
    except NotFoundError:
        pass

print("position_service.py OK")
EOF
```

---

## T17 — MemberService

**Files:** `src/services/member_service.py`

**Implement:**

This is the most complex service. Implement methods in the following order
to incrementally test as you go: `create` → `get_by_auth_id` → `list_active`
→ `search` → `update` → `soft_delete`.

### Pydantic DTOs (define at module top)

```python
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

class _MemberCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auth_id: str
    last_name: str
    first_name: str
    email: EmailStr
    group_id: int
    position_id: int
    supervisor_auth_id: str | None = None
    operator_auth_id: str

    @field_validator("auth_id", "last_name", "first_name", "operator_auth_id")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v.strip()
```

> **Note:** `EmailStr` requires `pydantic[email]` extras. Add
> `"pydantic[email]>=2.0"` to `pyproject.toml` and run `uv sync`.
> Alternatively, use a simpler regex validator and omit the extra dependency
> — document the choice clearly.

### Supervisor-update sentinel

The `update` method must distinguish "caller did not provide supervisor_auth_id"
from "caller explicitly wants to set supervisor to NULL." Use a module-level
sentinel:

```python
_UNSET: object = object()   # sentinel: "this kwarg was not provided"
```

In the `update` signature, default `supervisor_auth_id` to `_UNSET`, **not**
`None`. Callers who pass `supervisor_auth_id=None` explicitly mean "clear the
supervisor."

> **Critical implementation rule:** when `position_id` is being changed to an
> `is_admin=True` position, the service MUST automatically set
> `supervisor_auth_id = None` (and record a history entry for it) regardless
> of whether `supervisor_auth_id` was passed by the caller.  
> Conversely, when changing to `is_admin=False`, if `supervisor_auth_id` is
> `_UNSET` and the member currently has no supervisor, raise
> `SupervisorConstraintError` to prompt the caller to supply one.

### Method signatures

```python
class MemberService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._history = HistoryService(session)

    def create(
        self,
        *,
        auth_id: str,
        last_name: str,
        first_name: str,
        email: str,
        group_id: int,
        position_id: int,
        supervisor_auth_id: str | None = None,
        operator_auth_id: str,
    ) -> Member: ...

    def get_by_auth_id(self, auth_id: str) -> Member: ...

    def list_active(
        self,
        page: int = 1,
        page_size: int = 50,
    ) -> list[Member]: ...

    def search(
        self,
        *,
        auth_id: str | None = None,
        name: str | None = None,
        email: str | None = None,
    ) -> list[Member]: ...

    def update(
        self,
        auth_id: str,
        operator_auth_id: str,
        *,
        last_name: str | None = None,
        first_name: str | None = None,
        email: str | None = None,
        group_id: int | None = None,
        position_id: int | None = None,
        supervisor_auth_id: object = _UNSET,
    ) -> Member: ...

    def soft_delete(
        self,
        auth_id: str,
        operator_auth_id: str,
    ) -> None: ...
```

### `create` behaviour (step by step)

1. Validate input with `_MemberCreateInput`.
2. Check `auth_id` uniqueness: `SELECT 1 FROM members WHERE auth_id=?` — raise `DuplicateError` if found.
3. Check `email` uniqueness (among all rows, including deleted): raise `DuplicateError`.
4. Check full-name uniqueness among **active** members (`deleted_at IS NULL`):
   `WHERE last_name=? AND first_name=? AND deleted_at IS NULL` — raise `DuplicateError`.
5. Call `GroupService(session).get_by_id(group_id)` — raise `NotFoundError` if absent.
6. Call `PositionService(session).get_by_id(position_id)` — raise `NotFoundError` if absent.
7. Enforce supervisor invariant:
   - `position.is_admin=True` → `supervisor_auth_id` must be `None`; raise `SupervisorConstraintError` otherwise.
   - `position.is_admin=False` → `supervisor_auth_id` must be non-`None`; raise `SupervisorConstraintError` otherwise.
8. If `supervisor_auth_id` is provided, verify supervisor exists and is active (`deleted_at IS NULL`); raise `NotFoundError` if not.
9. Construct `Member(...)` and add to session.
10. `session.flush()` to obtain DB-assigned timestamps.
11. Call `self._history.record_change(auth_id, "created", old_value=None, new_value=auth_id, changed_by=operator_auth_id)`.
12. Return the member.

### `get_by_auth_id` behaviour

- `SELECT FROM members WHERE auth_id=? AND deleted_at IS NULL`
- Raise `NotFoundError` if no result.

### `list_active` behaviour

- `SELECT FROM members WHERE deleted_at IS NULL ORDER BY last_name, first_name`
- Apply OFFSET/LIMIT: `offset = (page - 1) * page_size`, `limit = page_size`.

### `search` behaviour

- Raise `ValidationError` if all three criteria (`auth_id`, `name`, `email`) are `None`.
- Build a `SELECT WHERE deleted_at IS NULL` query.
- If `auth_id` provided: add `WHERE auth_id = :auth_id`.
- If `name` provided: add `WHERE (last_name || ' ' || first_name) LIKE :name` (e.g. `%Yamada%`).
- If `email` provided: add `WHERE email = :email`.
- Criteria are ANDed together.

### `update` behaviour (step by step)

1. Load member with `get_by_auth_id(auth_id)` — raises `NotFoundError` if deleted/absent.
2. Collect changed fields: iterate over `(last_name, first_name, email, group_id, position_id)`.
   For each that is not `None` (caller provided a new value), compare to current value.
3. Resolve `supervisor_auth_id`:
   - If `_UNSET` → not being changed unless position change forces it (see below).
   - If `None` → caller explicitly wants to clear it.
   - If a string → caller wants to set it; validate target exists and is active.
4. If `position_id` is being changed:
   - Fetch the new `Position` via `PositionService`.
   - If new position `is_admin=True` and current `supervisor_auth_id` is not already `None`,
     auto-clear: record diff for `supervisor_auth_id` old→None.
   - If new position `is_admin=False` and final `supervisor_auth_id` would be `None`,
     raise `SupervisorConstraintError`.
5. Re-check supervisor invariant using the **final** (post-update) position:
   - `is_admin=True` and final supervisor is not None → `SupervisorConstraintError`
   - `is_admin=False` and final supervisor is None → `SupervisorConstraintError`
6. Validate uniqueness of `email`, `full_name` (excluding the current member row).
7. Apply all changes to the ORM object.
8. Call `self._history.record_change(...)` for every field that actually changed.
9. `session.flush()`.
10. Return the updated member.

### `soft_delete` behaviour

1. Load member with `get_by_auth_id(auth_id)`.
2. Set `member.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)`.
3. Call `self._history.record_change(auth_id, "deleted_at", old_value=None, new_value=str(member.deleted_at), changed_by=operator_auth_id)`.
4. `session.flush()`.

**Depends on:** T14, T15, T16

**Verify:**
```bash
uv run python - <<'EOF'
from src.db.session import create_engine_for, get_session
from src.services.group_service import GroupService
from src.services.position_service import PositionService
from src.services.member_service import MemberService
from src.services.exceptions import (
    DuplicateError, NotFoundError, SupervisorConstraintError,
)

engine = create_engine_for("data/app.db")

with get_session(engine) as session:
    gsvc = GroupService(session)
    psvc = PositionService(session)
    msvc = MemberService(session)

    # Setup fixtures
    try:
        g = gsvc.create(name="T17Group")
    except DuplicateError:
        g = next(x for x in gsvc.list_all() if x.name == "T17Group")
    try:
        p_admin = psvc.create(name="T17Admin", is_admin=True)
    except DuplicateError:
        p_admin = next(x for x in psvc.list_all() if x.name == "T17Admin")
    try:
        p_staff = psvc.create(name="T17Staff", is_admin=False)
    except DuplicateError:
        p_staff = next(x for x in psvc.list_all() if x.name == "T17Staff")

    # Create admin member (no supervisor required)
    m = msvc.create(
        auth_id="t17-admin-001",
        last_name="Tanaka",
        first_name="Keiko",
        email="t17.tanaka@example.com",
        group_id=g.id,
        position_id=p_admin.id,
        supervisor_auth_id=None,
        operator_auth_id="system",
    )
    assert m.auth_id == "t17-admin-001"

    # Create non-admin member (supervisor required)
    m2 = msvc.create(
        auth_id="t17-staff-001",
        last_name="Suzuki",
        first_name="Hiroshi",
        email="t17.suzuki@example.com",
        group_id=g.id,
        position_id=p_staff.id,
        supervisor_auth_id="t17-admin-001",
        operator_auth_id="system",
    )
    assert m2.supervisor_auth_id == "t17-admin-001"

    # Supervisor constraint violation → admin with supervisor should raise
    try:
        msvc.create(
            auth_id="t17-bad-001",
            last_name="Bad",
            first_name="Actor",
            email="t17.bad@example.com",
            group_id=g.id,
            position_id=p_admin.id,
            supervisor_auth_id="t17-admin-001",
            operator_auth_id="system",
        )
        assert False, "Should raise SupervisorConstraintError"
    except SupervisorConstraintError:
        pass

    # list_active
    active = msvc.list_active()
    auth_ids = {m.auth_id for m in active}
    assert "t17-admin-001" in auth_ids

    # search by name
    results = msvc.search(name="Tanaka")
    assert any(r.auth_id == "t17-admin-001" for r in results)

    # soft_delete
    msvc.soft_delete("t17-staff-001", operator_auth_id="system")
    active2 = msvc.list_active()
    assert not any(r.auth_id == "t17-staff-001" for r in active2)

print("member_service.py OK")
EOF
```

---

## T18 — Group CLI

**Files:** `src/cli/group_cli.py`

**Implement:**

Each command:
1. Retrieves `engine` from `ctx.obj["engine"]` (set in `main.py`).
2. Opens a session with `get_session(engine)`.
3. Calls the appropriate service method.
4. Prints results to stdout.
5. Catches domain exceptions, prints an error message to stderr, and exits
   with a non-zero code via `raise SystemExit(1)` or `ctx.fail(...)`.

```python
# src/cli/group_cli.py

import sys

import click

from src.db.session import get_session
from src.services.exceptions import DuplicateError, NotFoundError, ReferentialIntegrityError
from src.services.group_service import GroupService


@click.group(name="group")
def group_group() -> None:
    """Commands for managing organisational groups."""


@group_group.command("create")
@click.option("--name", required=True, help="Unique name for the new group.")
@click.pass_context
def create_cmd(ctx: click.Context, name: str) -> None:
    """Create a new group."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            g = GroupService(session).create(name=name)
        click.echo(f"Created group id={g.id} name='{g.name}'")
    except DuplicateError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@group_group.command("list")
@click.pass_context
def list_cmd(ctx: click.Context) -> None:
    """List all groups."""
    engine = ctx.obj["engine"]
    with get_session(engine) as session:
        groups = GroupService(session).list_all()
    if not groups:
        click.echo("No groups found.")
        return
    for g in groups:
        click.echo(f"  {g.id:>4}  {g.name}")


@group_group.command("delete")
@click.option("--id", "group_id", type=int, required=True, help="Group ID to delete.")
@click.pass_context
def delete_cmd(ctx: click.Context, group_id: int) -> None:
    """Hard-delete a group (blocked if active members reference it)."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            GroupService(session).delete(group_id)
        click.echo(f"Deleted group id={group_id}.")
    except (NotFoundError, ReferentialIntegrityError) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)
```

**Depends on:** T15, T05

**Verify:**
```bash
# Covered by T21 integration test; quick smoke-test:
uv run python main.py group --help
# Must print usage with create/list/delete subcommands
```

---

## T19 — Position CLI

**Files:** `src/cli/position_cli.py`

**Implement:**

```python
# src/cli/position_cli.py

import sys

import click

from src.db.session import get_session
from src.services.exceptions import DuplicateError, NotFoundError, ReferentialIntegrityError
from src.services.position_service import PositionService


@click.group(name="position")
def position_group() -> None:
    """Commands for managing job positions."""


@position_group.command("create")
@click.option("--name", required=True, help="Unique name for the position.")
@click.option(
    "--is-admin",
    is_flag=True,
    default=False,
    help="Mark this position as an administrative role.",
)
@click.pass_context
def create_cmd(ctx: click.Context, name: str, is_admin: bool) -> None:
    """Create a new position."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            p = PositionService(session).create(name=name, is_admin=is_admin)
        click.echo(f"Created position id={p.id} name='{p.name}' is_admin={p.is_admin}")
    except DuplicateError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@position_group.command("list")
@click.pass_context
def list_cmd(ctx: click.Context) -> None:
    """List all positions."""
    engine = ctx.obj["engine"]
    with get_session(engine) as session:
        positions = PositionService(session).list_all()
    if not positions:
        click.echo("No positions found.")
        return
    for p in positions:
        admin_tag = "[admin]" if p.is_admin else "[staff]"
        click.echo(f"  {p.id:>4}  {p.name}  {admin_tag}")


@position_group.command("delete")
@click.option("--id", "position_id", type=int, required=True, help="Position ID to delete.")
@click.pass_context
def delete_cmd(ctx: click.Context, position_id: int) -> None:
    """Hard-delete a position (blocked if active members reference it)."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            PositionService(session).delete(position_id)
        click.echo(f"Deleted position id={position_id}.")
    except (NotFoundError, ReferentialIntegrityError) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)
```

**Depends on:** T16, T05

**Verify:**
```bash
uv run python main.py position --help
# Must print usage with create/list/delete subcommands
```

---

## T20 — Member CLI

**Files:** `src/cli/member_cli.py`

**Implement:**

The `update` command must handle the `_UNSET` sentinel: only pass
`supervisor_auth_id` to `MemberService.update` if the user explicitly
supplied `--supervisor-id` on the CLI. Use Click's `default=None` with a
separate check on whether the option was passed.

> **Trick for distinguishing "not passed" from "explicit None" in Click:**  
> Use `default=None` and a sentinel default object — Click does not directly
> support this. Instead, use `type=str` with `default="\x00"` as a private
> sentinel, or use `is_eager=False` and check the Click context's
> `params` dict. The simplest approach: use a string default of `""` which
> cannot be a valid `auth_id`, and treat `""` as "not provided" in the
> command body. Document this convention clearly in the code.

```python
# src/cli/member_cli.py

import sys

import click

from src.db.session import get_session
from src.services.exceptions import (
    DuplicateError,
    NotFoundError,
    SupervisorConstraintError,
    ValidationError,
)
from src.services.member_service import MemberService, _UNSET

_SUPERVISOR_NOT_PROVIDED = "\x00"  # CLI sentinel — never a valid auth_id


@click.group(name="member")
def member_group() -> None:
    """Commands for managing personnel members."""


@member_group.command("create")
@click.option("--auth-id", required=True)
@click.option("--last-name", required=True)
@click.option("--first-name", required=True)
@click.option("--email", required=True)
@click.option("--group-id", type=int, required=True)
@click.option("--position-id", type=int, required=True)
@click.option("--supervisor-id", default=None)
@click.option("--operator-id", required=True)
@click.pass_context
def create_cmd(
    ctx: click.Context,
    auth_id: str,
    last_name: str,
    first_name: str,
    email: str,
    group_id: int,
    position_id: int,
    supervisor_id: str | None,
    operator_id: str,
) -> None:
    """Create a new member."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            m = MemberService(session).create(
                auth_id=auth_id,
                last_name=last_name,
                first_name=first_name,
                email=email,
                group_id=group_id,
                position_id=position_id,
                supervisor_auth_id=supervisor_id,
                operator_auth_id=operator_id,
            )
        click.echo(
            f"Created member auth_id='{m.auth_id}' full_name='{m.full_name}' email='{m.email}'"
        )
    except (DuplicateError, NotFoundError, SupervisorConstraintError, ValidationError) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@member_group.command("list")
@click.option("--page", default=1, type=int, show_default=True)
@click.option("--page-size", default=50, type=int, show_default=True)
@click.pass_context
def list_cmd(ctx: click.Context, page: int, page_size: int) -> None:
    """List active members."""
    engine = ctx.obj["engine"]
    with get_session(engine) as session:
        members = MemberService(session).list_active(page=page, page_size=page_size)
    if not members:
        click.echo("No active members found.")
        return
    for m in members:
        click.echo(f"  {m.auth_id:<20}  {m.full_name:<20}  {m.email}")


@member_group.command("search")
@click.option("--auth-id", default=None)
@click.option("--name", default=None)
@click.option("--email", default=None)
@click.pass_context
def search_cmd(
    ctx: click.Context,
    auth_id: str | None,
    name: str | None,
    email: str | None,
) -> None:
    """Search active members."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            results = MemberService(session).search(
                auth_id=auth_id, name=name, email=email
            )
        for m in results:
            click.echo(f"  {m.auth_id:<20}  {m.full_name:<20}  {m.email}")
        if not results:
            click.echo("No results.")
    except ValidationError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@member_group.command("update")
@click.option("--auth-id", required=True)
@click.option("--operator-id", required=True)
@click.option("--last-name", default=None)
@click.option("--first-name", default=None)
@click.option("--email", default=None)
@click.option("--group-id", type=int, default=None)
@click.option("--position-id", type=int, default=None)
@click.option("--supervisor-id", default=_SUPERVISOR_NOT_PROVIDED)
@click.pass_context
def update_cmd(
    ctx: click.Context,
    auth_id: str,
    operator_id: str,
    last_name: str | None,
    first_name: str | None,
    email: str | None,
    group_id: int | None,
    position_id: int | None,
    supervisor_id: str,
) -> None:
    """Update one or more fields of an active member."""
    engine = ctx.obj["engine"]

    # Map Click's sentinel back to MemberService._UNSET
    supervisor_kwarg: dict = {}
    if supervisor_id != _SUPERVISOR_NOT_PROVIDED:
        supervisor_kwarg["supervisor_auth_id"] = supervisor_id or None

    try:
        with get_session(engine) as session:
            m = MemberService(session).update(
                auth_id,
                operator_id,
                last_name=last_name,
                first_name=first_name,
                email=email,
                group_id=group_id,
                position_id=position_id,
                **supervisor_kwarg,
            )
        click.echo(f"Updated member auth_id='{m.auth_id}' full_name='{m.full_name}'")
    except (
        NotFoundError, DuplicateError, SupervisorConstraintError, ValidationError
    ) as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@member_group.command("delete")
@click.option("--auth-id", required=True)
@click.option("--operator-id", required=True)
@click.pass_context
def delete_cmd(ctx: click.Context, auth_id: str, operator_id: str) -> None:
    """Soft-delete a member (sets deleted_at timestamp)."""
    engine = ctx.obj["engine"]
    try:
        with get_session(engine) as session:
            MemberService(session).soft_delete(auth_id, operator_auth_id=operator_id)
        click.echo(f"Soft-deleted member auth_id='{auth_id}'.")
    except NotFoundError as exc:
        click.echo(f"Error: {exc}", err=True)
        sys.exit(1)


@member_group.command("history")
@click.option("--auth-id", required=True)
@click.pass_context
def history_cmd(ctx: click.Context, auth_id: str) -> None:
    """Show change history for a member."""
    from src.services.history_service import HistoryService

    engine = ctx.obj["engine"]
    with get_session(engine) as session:
        entries = HistoryService(session).get_history_for_member(auth_id)
    if not entries:
        click.echo("No history found.")
        return
    for e in entries:
        click.echo(
            f"  {str(e.changed_at):<22}  {e.changed_by:<20}  "
            f"{e.field_name:<20}  {e.old_value!r} → {e.new_value!r}"
        )
```

**Depends on:** T17

**Verify:**
```bash
uv run python main.py member --help
# Must list: create, list, search, update, delete, history
```

---

## T21 — main.py Entry Point

**Files:** `main.py`

**Implement:**

```python
# main.py

import os

import click

from src.cli.group_cli import group_group
from src.cli.member_cli import member_group
from src.cli.position_cli import position_group
from src.db.session import create_engine_for, init_db

_DEFAULT_DB_PATH = "data/app.db"


@click.group()
@click.option(
    "--db",
    default=_DEFAULT_DB_PATH,
    show_default=True,
    envvar="PERSONNEL_DB",
    help="Path to the SQLite database file.",
)
@click.pass_context
def cli(ctx: click.Context, db: str) -> None:
    """Personnel Management System — CUI."""
    os.makedirs(os.path.dirname(db) if os.path.dirname(db) else ".", exist_ok=True)
    engine = create_engine_for(db)
    init_db(engine)
    ctx.ensure_object(dict)
    ctx.obj["engine"] = engine


cli.add_command(member_group)
cli.add_command(group_group)
cli.add_command(position_group)

if __name__ == "__main__":
    cli()
```

**Key notes:**

- `os.makedirs(..., exist_ok=True)` ensures `data/` is created on first run
  even if it doesn't exist yet.
- `envvar="PERSONNEL_DB"` allows the DB path to be supplied via environment
  variable in scripts, avoiding the need to type `--db` every time.
- `init_db(engine)` is called on every startup — it is idempotent and will
  not recreate tables that already exist.

**Depends on:** T18, T19, T20

**Verify:**
```bash
uv run python main.py --help
# Must show: member, group, position subcommand groups

uv run python main.py --db data/smoke.db group list
# Must print "No groups found." without any traceback
rm -f data/smoke.db data/smoke.db-wal data/smoke.db-shm
```

---

## T22 — End-to-End Integration Test

**Objective:** Validate that the complete CLI workflow — group creation,
position creation, member creation, list, update, soft-delete, and history —
functions correctly in a real SQLite database.

**Setup:**
```bash
export TEST_DB="data/integration_test.db"
alias pm="uv run python main.py --db $TEST_DB"
```

### Step 1 — Create groups

```bash
pm group create --name "Engineering"
# Expected: Created group id=1 name='Engineering'

pm group create --name "HR"
# Expected: Created group id=2 name='HR'

pm group list
# Expected:
#    1  Engineering
#    2  HR
```

### Step 2 — Create positions

```bash
pm position create --name "CTO" --is-admin
# Expected: Created position id=1 name='CTO' is_admin=True

pm position create --name "Engineer"
# Expected: Created position id=2 name='Engineer' is_admin=False

pm position list
# Expected:
#    2  Engineer  [staff]
#    1  CTO       [admin]
```

### Step 3 — Create members

```bash
# Admin member (no supervisor)
pm member create \
  --auth-id "EMP-0001" \
  --last-name "Yamada" \
  --first-name "Taro" \
  --email "yamada@example.com" \
  --group-id 1 \
  --position-id 1 \
  --operator-id "system"
# Expected: Created member auth_id='EMP-0001' full_name='Yamada Taro' email='yamada@example.com'

# Non-admin member (supervisor required)
pm member create \
  --auth-id "EMP-0002" \
  --last-name "Suzuki" \
  --first-name "Hanako" \
  --email "suzuki@example.com" \
  --group-id 1 \
  --position-id 2 \
  --supervisor-id "EMP-0001" \
  --operator-id "EMP-0001"
# Expected: Created member auth_id='EMP-0002' full_name='Suzuki Hanako' ...
```

### Step 4 — Validate supervisor business rule

```bash
# Attempt: admin with a supervisor → must be rejected
pm member create \
  --auth-id "EMP-0003" \
  --last-name "Kato" \
  --first-name "Jiro" \
  --email "kato@example.com" \
  --group-id 1 \
  --position-id 1 \
  --supervisor-id "EMP-0001" \
  --operator-id "system"
# Expected: Error: ... SupervisorConstraintError ...  (exit code 1)
echo "Exit code: $?"

# Attempt: non-admin without a supervisor → must be rejected
pm member create \
  --auth-id "EMP-0003" \
  --last-name "Kato" \
  --first-name "Jiro" \
  --email "kato@example.com" \
  --group-id 1 \
  --position-id 2 \
  --operator-id "system"
# Expected: Error: ... (exit code 1)
```

### Step 5 — List active members

```bash
pm member list
# Expected: 2 rows — EMP-0001 and EMP-0002
```

### Step 6 — Search members

```bash
pm member search --name "Yamada"
# Expected: 1 result — EMP-0001

pm member search --email "suzuki@example.com"
# Expected: 1 result — EMP-0002

pm member search --auth-id "EMP-0001"
# Expected: 1 result — EMP-0001
```

### Step 7 — Update a member

```bash
pm member update \
  --auth-id "EMP-0002" \
  --email "suzuki.new@example.com" \
  --operator-id "EMP-0001"
# Expected: Updated member auth_id='EMP-0002' ...

pm member history --auth-id "EMP-0002"
# Expected: at least 2 history entries — 'created' and 'email' change
# The 'email' entry must show old=suzuki@example.com → new=suzuki.new@example.com
```

### Step 8 — Referential integrity on delete

```bash
# Try to hard-delete Engineering group (has active members) → must fail
pm group delete --id 1
# Expected: Error: Cannot delete group id=1: ... (exit code 1)

# Try to hard-delete Engineer position (has active member EMP-0002) → must fail
pm position delete --id 2
# Expected: Error: Cannot delete position id=2: ... (exit code 1)
```

### Step 9 — Soft-delete a member

```bash
pm member delete --auth-id "EMP-0002" --operator-id "EMP-0001"
# Expected: Soft-deleted member auth_id='EMP-0002'.

pm member list
# Expected: only EMP-0001 appears (EMP-0002 excluded)

pm member search --auth-id "EMP-0002"
# Expected: No results.

pm member history --auth-id "EMP-0002"
# Expected: history entries still present including 'deleted_at' entry
```

### Step 10 — Cleanup

```bash
# After position has no active members, deletion should succeed
pm member delete --auth-id "EMP-0001" --operator-id "system"
pm position delete --id 2
# Expected: Deleted position id=2.
pm group delete --id 1
# Expected: Deleted group id=1.

# Final cleanup
rm -f "$TEST_DB" "${TEST_DB}-wal" "${TEST_DB}-shm"
unset TEST_DB
unalias pm
```

### Success Criteria

All commands return exit code 0 except Steps 4 and 8 (which must return 1).
No Python tracebacks visible. History entries contain correct field names and
old/new values in chronological order. Member list excludes soft-deleted rows.

---

## Task Dependency Graph

```
T01 ─┬─ T02
     ├─ T03 ──────────────────────────────────────── T11
     └─ T04 ─┬─ T05 ──────────── T06 ─┬─ T07 ─ T08 ─┐
              │                        └─────────────┤
              ├─ T06 (direct)                        T09 ─ T10 ─┬─ T11 ─┐
              └─ T13 ─┬─ T14 ──────────────────────────────────┤       │
                      ├─ T15 ──────────────────────────────────┤       │
                      └─ T16 ─┬─ T17 ─────────────────────────┤       │
                               └─────────────────────────────┐ │       │
                                                              T18─T19─T20─T21
                                                              T19─T20─T21
                                                              T20──────T21
                                                              T21 (integration)
```

### Parallelisable task groups

| Parallel group | Tasks | Gate (all must finish before) |
|---------------|-------|-------------------------------|
| A | T01, T02 | — |
| B | T03, T04 | T01 |
| C | T05, T06 | T04 and T07* (* T07 needs both T05 and T06) |
| D | T07, T08, T09 | T06 (run in order: T07 → T08 → T09) |
| E | T12, T13 | T11 and T04 respectively |
| F | T15, T16 | T13 |
| G | T18, T19 | T15 and T16 respectively |

> T07 and T08 are sequential (MemberHistory depends on Member for FK),
> but T09 can follow immediately after T08 with no external wait.

---

## Risk Register & Mitigations

| # | Risk | Mitigation |
|---|------|-----------|
| R1 | `pydantic[email]` import fails if extras not installed | Add `"pydantic[email]>=2.0"` to `pyproject.toml`; or replace `EmailStr` with a plain `str` + basic `@` check |
| R2 | Self-referential `Member.supervisor` relationship causes recursion in repr | Use `lazy="select"` (not `eager`); do not traverse relationships in `__repr__` |
| R3 | `onupdate=_utcnow` in `TimestampMixin` only fires on ORM-tracked attribute changes — bulk updates bypass it | Document: always use ORM-level updates, never `session.execute(update(...))` for member rows |
| R4 | `supervisor_auth_id` update sentinel (`_UNSET`) leaking across module boundaries if imported in CLI | Import `_UNSET` in `member_cli.py` explicitly (already shown); add a leading underscore to mark it as internal |
| R5 | Alembic `autogenerate` may miss `__table_args__` index definitions if models not imported before `env.py` runs | Confirm `from src.models import Base` in `env.py` triggers all model imports via `__init__.py` |
| R6 | WAL journal files (`app.db-wal`, `app.db-shm`) left on abnormal exit | Add `*.db-wal` and `*.db-shm` to `.gitignore` |
| R7 | `search()` with `LIKE` on concatenated columns may be slow on large tables | Acceptable for current scope; note that a future `assets` iteration should add a `GIN`-equivalent FTS index |

---

## Appendix A — pyproject.toml Final State

```toml
[project]
name = "asset-manager"
version = "0.1.0"
description = "Personnel management system"
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "sqlalchemy>=2.0",
    "alembic>=1.13",
    "pydantic[email]>=2.0",
    "click>=8.1",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
personnel = "main:cli"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

---

## Appendix B — .gitignore Additions for WAL Files

Ensure `.gitignore` also excludes SQLite WAL and shared-memory journal files:

```
# SQLite WAL journals
*.db-wal
*.db-shm
```

---

---

# Implementation Plan — Asset Management Extension (v2)

> Branch: `feature/asset-management`
> Working directory: `/home/yoshi/work/asset-manager`
> Date: 2026-03-28
> Stack: Python 3.12 · SQLAlchemy 2.x · Alembic · Click · SQLite3

---

## Reading Guide

Each task lists:
- **Files** — files to create or modify
- **Implement** — exact class/function names and key behaviours
- **Depends on** — task numbers that must be complete first (T01–T22 = v1 tasks above; T23+ = v2 tasks)
- **Verify** — concrete commands or checks that prove the task is done

Parallelisable groups are called out in the dependency graph at the end.

---

## T23 — Model: `asset_table_metadata`

**Files:** `src/models/asset_table_metadata.py` (create)

**Implement:**

Create a new SQLAlchemy 2.x ORM model `AssetTableMetadata` in `src/models/asset_table_metadata.py`.

Class definition:
```
class AssetTableMetadata(Base):
    __tablename__ = "asset_table_metadata"
```

Columns (use `Mapped` / `mapped_column` exactly as in `src/models/member_history.py`):
- `id`: `Mapped[int]`, `mapped_column(primary_key=True, autoincrement=True)`
- `table_name`: `Mapped[str]`, `mapped_column(String(256), unique=True, nullable=False)`
- `description`: `Mapped[str | None]`, `mapped_column(String(1024), nullable=True)`
- `schema_version`: `Mapped[int]`, `mapped_column(Integer, nullable=False, default=1)`
- `created_at`: `Mapped[datetime]`, `mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)`

Imports required: `from __future__ import annotations`, `datetime`, `Integer`, `String`, `DateTime` from `sqlalchemy`, `Mapped`/`mapped_column` from `sqlalchemy.orm`, `Base` and `_utcnow` from `src.models.base`.

No `TimestampMixin` — this model has only `created_at`, not `updated_at`.

Add a `__repr__` returning `<AssetTableMetadata id=... table_name=...>`.

**Depends on:** T06 (Base exists), T10 (models package exists)

**Verify:**
```bash
uv run python -c "from src.models.asset_table_metadata import AssetTableMetadata; print(AssetTableMetadata.__tablename__)"
# Expected: asset_table_metadata
```

---

## T24 — Model: `asset_history`

**Files:** `src/models/asset_history.py` (create)

**Implement:**

Create a new SQLAlchemy 2.x ORM model `AssetHistory` in `src/models/asset_history.py`.

Class definition:
```
class AssetHistory(Base):
    __tablename__ = "asset_history"
```

Columns:
- `id`: `Mapped[int]`, `mapped_column(primary_key=True, autoincrement=True)`
- `table_name`: `Mapped[str]`, `mapped_column(String(256), nullable=False)`
- `asset_id`: `Mapped[int]`, `mapped_column(Integer, nullable=False)`
- `field_name`: `Mapped[str]`, `mapped_column(String(128), nullable=False)`
- `old_value`: `Mapped[str | None]`, `mapped_column(String(1024), nullable=True)`
- `new_value`: `Mapped[str | None]`, `mapped_column(String(1024), nullable=True)`
- `operated_at`: `Mapped[datetime]`, `mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)`
- `operator`: `Mapped[str]`, `mapped_column(String(128), nullable=False)`

`__table_args__`:
```python
__table_args__ = (
    Index("ix_asset_history_table_asset", "table_name", "asset_id"),
)
```

Imports required: `from __future__ import annotations`, `datetime`, `Index`, `Integer`, `String`, `DateTime` from `sqlalchemy`, `Mapped`/`mapped_column` from `sqlalchemy.orm`, `Base` and `_utcnow` from `src.models.base`.

No FK to asset tables (no static FK possible against runtime-created tables; integrity is service-layer responsibility per Constraint 13 in architecture.md).

Add a `__repr__` returning `<AssetHistory id=... table_name=... asset_id=... field=...>`.

**Depends on:** T06 (Base exists), T10 (models package exists)

**Verify:**
```bash
uv run python -c "from src.models.asset_history import AssetHistory; print(AssetHistory.__tablename__)"
# Expected: asset_history
uv run python -c "from src.models.asset_history import AssetHistory; idx = AssetHistory.__table_args__[0]; print(idx.name)"
# Expected: ix_asset_history_table_asset
```

---

## T25 — Update `src/models/__init__.py`

**Files:** `src/models/__init__.py` (modify)

**Implement:**

Add two new imports alongside the existing ones:
```python
from src.models.asset_table_metadata import AssetTableMetadata
from src.models.asset_history import AssetHistory
```

Add `"AssetTableMetadata"` and `"AssetHistory"` to the `__all__` list.

The final `__all__` must be:
```python
__all__ = [
    "Base", "TimestampMixin",
    "Group", "Member", "MemberHistory", "Position",
    "AssetTableMetadata", "AssetHistory",
]
```

This registration is what makes Alembic `autogenerate` discover the new tables.

**Depends on:** T23, T24

**Verify:**
```bash
uv run python -c "from src.models import AssetTableMetadata, AssetHistory; print('OK')"
# Expected: OK
```

---

## T26 — Alembic Migration: `add_asset_tables`

**Files:** `alembic/versions/<new_rev>_add_asset_tables.py` (create via alembic command)

**Implement:**

1. Ensure the virtual environment is active and all models are importable (T25 must be done).

2. Generate the migration:
   ```bash
   uv run alembic revision --autogenerate -m "add_asset_tables"
   ```
   This produces a new file at `alembic/versions/<rev>_add_asset_tables.py`.

3. Open the generated file and verify the `upgrade()` function creates both tables with the exact schema. Confirm:
   - `asset_table_metadata`: columns `id`, `table_name` (unique), `description`, `schema_version`, `created_at`; PK on `id`; `UniqueConstraint("table_name")`
   - `asset_history`: columns `id`, `table_name`, `asset_id`, `field_name`, `old_value`, `new_value`, `operated_at`, `operator`; PK on `id`; `Index("ix_asset_history_table_asset", "table_name", "asset_id")`

4. Confirm the `down_revision` in the generated file is `'428b495b88ea'` (the initial schema revision). Adjust manually if autogenerate set it differently.

5. Confirm the `downgrade()` function drops both tables (autogenerate should produce `op.drop_table` calls in reverse order).

6. Apply the migration:
   ```bash
   uv run alembic upgrade head
   ```

**Depends on:** T25 (models must be registered for autogenerate), T11 (alembic env.py must point to the correct `Base.metadata`)

**Verify:**
```bash
uv run alembic current
# Must show the new revision as "head"

uv run python -c "
from sqlalchemy import create_engine, inspect
e = create_engine('sqlite:///data/app.db')
tables = inspect(e).get_table_names()
assert 'asset_table_metadata' in tables, tables
assert 'asset_history' in tables, tables
print('migration OK')
"
# Expected: migration OK
```

---

## T27 — Service: `AssetMetadataService`

**Files:** `src/services/asset_metadata_service.py` (create)

**Implement:**

Create `AssetMetadataService` with the following structure. All methods are `@staticmethod`. Follow the exact import and exception style used in `src/services/member_service.py`.

**Module-level constant:**
```python
import re
VALID_TABLE_NAME = re.compile(r'^[a-z][a-z0-9_]{0,54}$')
```

**`_validate_table_name(table_name: str) -> None`** (private static):
- If `VALID_TABLE_NAME.match(table_name)` is falsy, raise `ValidationError(f"Invalid table name: '{table_name}'. Must match ^[a-z][a-z0-9_]{{0,54}}$.")`.

**`_build_asset_table(table_name: str, metadata: MetaData) -> Table`** (private static):
- Constructs and returns a SQLAlchemy Core `Table` object (not an ORM class).
- Uses `sqlalchemy.Table`, `sqlalchemy.Column`, and the following column types:
  - `id`: `Column("id", Integer, primary_key=True, autoincrement=True)`
  - `asset_name`: `Column("asset_name", String(256), nullable=False)`
  - `auth_id`: `Column("auth_id", String(128), ForeignKey("members.auth_id", ondelete="RESTRICT"), nullable=False)`
  - `storage_location`: `Column("storage_location", String(512), nullable=True)`
  - `created_at`: `Column("created_at", DateTime(timezone=True), nullable=False, default=datetime.now(timezone.utc))`
  - `updated_at`: `Column("updated_at", DateTime(timezone=True), nullable=False, default=datetime.now(timezone.utc))`
  - `deleted_at`: `Column("deleted_at", DateTime(timezone=True), nullable=True)`
- Returns the constructed `Table` object. Do NOT call `.create()` here.

**`create_asset_table(session, engine, table_name, description=None, operator="system") -> AssetTableMetadata`**:
1. Call `_validate_table_name(table_name)`.
2. Query `AssetTableMetadata` for `table_name`; raise `DuplicateError` if found.
3. Use `inspect(engine).has_table(table_name)`; raise `DuplicateError("Table '...' already exists in the database as an orphan.")` if True.
4. Call `_build_asset_table(table_name, MetaData())` to get the `Table` object.
5. Call `table.create(engine)`.
6. Construct `AssetTableMetadata(table_name=table_name, description=description)` and call `session.add(record)`.
7. Call `session.flush()`.
8. Return the metadata record.

**`list_tables(session) -> list[AssetTableMetadata]`**:
- Return `session.query(AssetTableMetadata).order_by(AssetTableMetadata.table_name).all()`.

**`get_table_metadata(session, table_name) -> AssetTableMetadata`**:
- Query for `table_name`; raise `NotFoundError(f"Asset table '{table_name}' is not registered.")` if not found. Return the record.

**`reflect_asset_table(engine, table_name) -> Table`**:
- Create a fresh `MetaData()`.
- Call `metadata.reflect(bind=engine, only=[table_name])`.
- If `table_name` not in `metadata.tables`, raise `NotFoundError(f"Table '{table_name}' does not exist in the database.")`.
- Return `metadata.tables[table_name]`.

**`get_all_active_assets_for_member(session, engine, auth_id) -> dict[str, list]`**:
1. Call `list_tables(session)` to get all registered metadata rows.
2. For each row, call `reflect_asset_table(engine, row.table_name)`.
3. Execute `select(table).where(table.c.auth_id == auth_id, table.c.deleted_at.is_(None))` via `session.execute(...)`.
4. Collect results as list of mappings (`result.mappings().all()`).
5. Return `{row.table_name: rows_for_table, ...}`. If a table has no active rows, include it with an empty list.

Imports at the top of the file: `from __future__ import annotations`, `datetime`, `timezone`, `re`, `Session` from `sqlalchemy.orm`, `Engine`, `MetaData`, `Table`, `Column`, `Integer`, `String`, `DateTime`, `ForeignKey`, `select`, `inspect` from `sqlalchemy`, and all relevant domain exceptions from `src.services.exceptions`, and `AssetTableMetadata` from `src.models`.

**Depends on:** T25

**Verify:**
```bash
uv run python -c "from src.services.asset_metadata_service import AssetMetadataService, VALID_TABLE_NAME; print(bool(VALID_TABLE_NAME.match('my_assets'))); print(not VALID_TABLE_NAME.match('My_Assets'))"
# Expected:
# True
# True
```

---

## T28 — Service: `AssetService`

**Files:** `src/services/asset_service.py` (create)

**Implement:**

Create `AssetService` with the following `@staticmethod` methods. Follow the same import and exception style as `src/services/member_service.py`.

**`add(session, engine, table_name, asset_name, auth_id, storage_location=None, operator="system", **extra_fields) -> int`**:
1. Call `AssetMetadataService.get_table_metadata(session, table_name)` — raises `NotFoundError` if unregistered.
2. Query `Member` for `auth_id` with `deleted_at IS NULL`; raise `NotFoundError("Member '...' not found or is deleted.")` if absent.
3. Call `AssetMetadataService.reflect_asset_table(engine, table_name)` to get the `Table` object.
4. Build an `insert(table).values(asset_name=asset_name, auth_id=auth_id, storage_location=storage_location, created_at=_utcnow(), updated_at=_utcnow())` statement. Execute via `session.execute(stmt)`.
5. Retrieve the inserted PK via `result.inserted_primary_key[0]`.
6. For each field in `{"asset_name": asset_name, "auth_id": auth_id, "storage_location": storage_location}`, insert one `AssetHistory` row (old_value=None, new_value=str(value), operator=operator). Skip fields where value is `None`. Use `session.add(AssetHistory(...))`.
7. Call `session.flush()`.
8. Return the integer asset id.

**`update(session, engine, table_name, asset_id, operator="system", **fields) -> None`**:
1. Call `AssetMetadataService.get_table_metadata(session, table_name)`.
2. Call `reflect_asset_table(engine, table_name)`. Select the row with `id == asset_id AND deleted_at IS NULL`; raise `NotFoundError` if absent.
3. If `auth_id` is in `fields`, verify new member exists and is active (same check as `add`).
4. Build a `dict` of only changed values by comparing `fields` against current row mapping.
5. If `changes` dict is non-empty, execute `update(table).where(table.c.id == asset_id).values(**changes, updated_at=_utcnow())`.
6. For each changed field, add one `AssetHistory` row with `old_value=str(old)`, `new_value=str(new)`, `operator=operator`.
7. Call `session.flush()`.

**`soft_delete(session, engine, table_name, asset_id, operator="system") -> None`**:
1. Call `AssetMetadataService.get_table_metadata(session, table_name)`.
2. Call `reflect_asset_table(engine, table_name)`. Select row with `id == asset_id AND deleted_at IS NULL`; raise `NotFoundError` if absent.
3. Execute `update(table).where(table.c.id == asset_id).values(deleted_at=_utcnow(), updated_at=_utcnow())`.
4. Add one `AssetHistory` row: `field_name="deleted_at"`, `old_value=None`, `new_value=str(_utcnow())`, `operator=operator`.
5. Call `session.flush()`.

**`list_assets(session, engine, table_name, include_deleted=False) -> list`**:
1. Call `AssetMetadataService.get_table_metadata(session, table_name)`.
2. Call `reflect_asset_table(engine, table_name)`.
3. Build `stmt = select(table)`. If not `include_deleted`, add `.where(table.c.deleted_at.is_(None))`.
4. Return `session.execute(stmt).mappings().all()`.

**`get_asset_history(session, table_name, asset_id) -> list[AssetHistory]`**:
- Return `session.query(AssetHistory).filter(AssetHistory.table_name == table_name, AssetHistory.asset_id == asset_id).order_by(AssetHistory.operated_at.desc()).all()`.

Imports: `from __future__ import annotations`, `_utcnow` from `src.models.base`, `Member` from `src.models`, `AssetHistory` from `src.models`, `AssetMetadataService` from `src.services.asset_metadata_service`, `select`, `insert`, `update` from `sqlalchemy`, `Session` from `sqlalchemy.orm`, `Engine` from `sqlalchemy`, all exceptions from `src.services.exceptions`.

**Depends on:** T27 (AssetMetadataService), T25 (AssetHistory model)

**Verify:**
```bash
uv run python -c "from src.services.asset_service import AssetService; print('AssetService imported OK')"
# Expected: AssetService imported OK
```

---

## T29 — Extend `MemberService.soft_delete` with Asset Guard

**Files:** `src/services/member_service.py` (modify)

**Implement:**

Change the signature of `soft_delete` from:
```python
def soft_delete(session: Session, auth_id: str, operator: str = "system") -> None:
```
to:
```python
def soft_delete(session: Session, auth_id: str, operator: str = "system", engine=None) -> None:
```

Insert the following block immediately AFTER fetching `member = MemberService._get_active(session, auth_id)` and BEFORE setting `member.deleted_at`:
```python
if engine is not None:
    from src.services.asset_metadata_service import AssetMetadataService
    active = AssetMetadataService.get_all_active_assets_for_member(session, engine, auth_id)
    if any(rows for rows in active.values()):
        raise ReferenceError(
            f"Deletion denied: member '{auth_id}' still has active assets assigned."
        )
```

Import `ReferenceError` is already available in `src.services.exceptions`; confirm it is present in the existing import block at the top of the file. If not, add it.

No other changes to the file.

**Depends on:** T27 (AssetMetadataService must exist for the lazy import to resolve at runtime)

**Verify:**
```bash
uv run python -c "
import inspect
from src.services.member_service import MemberService
sig = inspect.signature(MemberService.soft_delete)
assert 'engine' in sig.parameters, sig
print('soft_delete signature OK')
"
# Expected: soft_delete signature OK
```

---

## T30 — CLI: `asset_cli`

**Files:** `src/cli/asset_cli.py` (create)

**Implement:**

Create a Click command group and six subcommands. Follow the identical structure of `src/cli/member_cli.py`: catch `AssetManagerError` in every command, print to `stderr`, and call `ctx.exit(1)`.

Session and engine are retrieved from `ctx.obj["session"]` and `ctx.obj["engine"]` respectively (already set by `main.py`).

**Group:**
```python
@click.group("asset")
def asset_cli() -> None:
    """Manage asset tables and asset records."""
```

**`create-table` subcommand:**
- Options: `--name` (required, str), `--description` (default None), `--operator` (default "system")
- Calls `AssetMetadataService.create_asset_table(session, engine, name, description, operator)`
- On success: `click.echo(f"Created asset table '{name}'.")`

**`list-tables` subcommand:**
- No options.
- Calls `AssetMetadataService.list_tables(session)`
- Prints each row as: `{row.id:<6} {row.table_name:<40} v{row.schema_version}  {row.description or ''}`
- If list is empty: `click.echo("No asset tables registered.")`

**`add` subcommand:**
- Options: `--table` (required), `--asset-name` (required), `--auth-id` (required), `--storage-location` (default None), `--operator` (default "system")
- Calls `AssetService.add(session, engine, table, asset_name, auth_id, storage_location, operator)`
- On success: `click.echo(f"Added asset id={asset_id} to table '{table}'.")`

**`update` subcommand:**
- Options: `--table` (required), `--asset-id` (required, type=int), `--asset-name` (default None), `--storage-location` (default None), `--operator` (default "system")
- Build `fields = {}`, populate only options that are not None.
- Calls `AssetService.update(session, engine, table, asset_id, operator, **fields)`
- On success: `click.echo(f"Updated asset id={asset_id} in table '{table}'.")`

**`delete` subcommand:**
- Options: `--table` (required), `--asset-id` (required, type=int), `--operator` (default "system")
- Calls `AssetService.soft_delete(session, engine, table, asset_id, operator)`
- On success: `click.echo(f"Deleted asset id={asset_id} from table '{table}'.")`

**`list` subcommand:**
- Options: `--table` (required), `--include-deleted` (is_flag=True, default=False)
- Calls `AssetService.list_assets(session, engine, table, include_deleted)`
- Prints each row mapping on one line; if empty: `click.echo("No assets found.")`

**`history` subcommand:**
- Options: `--table` (required), `--asset-id` (required, type=int)
- Calls `AssetService.get_asset_history(session, table, asset_id)`
- Prints tabular output: `operated_at`, `field_name`, `old_value`, `new_value`, `operator`
- If empty: `click.echo("No history found.")`

Imports: `click`, `Session` from `sqlalchemy.orm`, `AssetManagerError` from `src.services.exceptions`, `AssetMetadataService` from `src.services.asset_metadata_service`, `AssetService` from `src.services.asset_service`.

**Depends on:** T28 (AssetService), T27 (AssetMetadataService)

**Verify:**
```bash
uv run python -m main asset --help
# Expected: Shows asset subcommands including create-table, add, update, delete, list, history
# (This will fail until T32 is done; run the import check first:)
uv run python -c "from src.cli.asset_cli import asset_cli; print([c for c in asset_cli.commands])"
# Expected: list of 7 command names
```

---

## T31 — Modify `member_cli.py` delete command

**Files:** `src/cli/member_cli.py` (modify)

**Implement:**

In the `delete_member` command function body, change the call from:
```python
MemberService.soft_delete(session, auth_id, operator=operator)
```
to:
```python
MemberService.soft_delete(session, auth_id, operator=operator, engine=ctx.obj["engine"])
```

No other changes to the file. The `engine` key is already guaranteed to be in `ctx.obj` by `main.py` (confirmed in the codebase).

**Depends on:** T29 (soft_delete must accept the `engine` parameter)

**Verify:**
```bash
uv run python -c "
import ast, pathlib
src = pathlib.Path('src/cli/member_cli.py').read_text()
assert 'engine=ctx.obj[\"engine\"]' in src or \"engine=ctx.obj['engine']\" in src
print('member_cli patch OK')
"
# Expected: member_cli patch OK
```

---

## T32 — Register `asset_cli` in `main.py`

**Files:** `main.py` (modify)

**Implement:**

1. Add the import alongside the existing CLI imports:
   ```python
   from src.cli.asset_cli import asset_cli
   ```

2. Register the command group at the bottom of the file alongside the existing `cli.add_command` calls:
   ```python
   cli.add_command(asset_cli)
   ```

No other changes to `main.py`.

**Depends on:** T30 (asset_cli must exist)

**Verify:**
```bash
uv run python -m main --help
# Expected output includes "asset" in the list of available commands

uv run python -m main asset --help
# Expected: Shows create-table, list-tables, add, update, delete, list, history subcommands
```

---

## End-to-End Smoke Test (run after T32)

**No files to create.** Execute the following sequence against `data/app.db` (apply migration first if not already done).

Precondition: at least one active member exists (create one via `member create` if needed).

```bash
# Step 1 — create a new asset table
uv run python -m main asset create-table --name equipment --description "IT equipment" --operator admin
# Expected: Created asset table 'equipment'.

# Step 2 — list tables
uv run python -m main asset list-tables
# Expected: row for 'equipment' appears

# Step 3 — add an asset
uv run python -m main asset add --table equipment --asset-name "Laptop A" --auth-id <existing_auth_id> --operator admin
# Expected: Added asset id=1 to table 'equipment'.

# Step 4 — list assets
uv run python -m main asset list --table equipment
# Expected: one row showing "Laptop A"

# Step 5 — update asset
uv run python -m main asset update --table equipment --asset-id 1 --asset-name "Laptop B" --operator admin
# Expected: Updated asset id=1 in table 'equipment'.

# Step 6 — check history
uv run python -m main asset history --table equipment --asset-id 1
# Expected: history entries for asset_name change and initial creation fields

# Step 7 — attempt to soft-delete the member while asset is active (must fail)
uv run python -m main member delete <existing_auth_id> --operator admin
# Expected: Error printed to stderr about active assets; exit code 1

# Step 8 — soft-delete the asset first
uv run python -m main asset delete --table equipment --asset-id 1 --operator admin
# Expected: Deleted asset id=1 from table 'equipment'.

# Step 9 — now soft-delete the member (must succeed)
uv run python -m main member delete <existing_auth_id> --operator admin
# Expected: Member '...' has been soft-deleted.
```

All steps must complete without Python tracebacks. Steps 3–9 validate the full asset lifecycle and the member-deletion guard.

---

## Task Dependency Graph (v2)

```
T23 ─┐
     ├─ T25 ─┬─ T26 (migration)
T24 ─┘       │
             ├─ T27 (AssetMetadataService) ─┬─ T28 (AssetService) ─── T30 (asset_cli) ─── T32 (main.py)
             │                              │
             │                              └─ T29 (member_service patch) ─── T31 (member_cli patch)
             └─ (T23 & T24 models already in scope for T27 via T25)
```

### Parallelisable task groups

| Group | Tasks | Gate (all must finish first) |
|-------|-------|------------------------------|
| A | T23, T24 | v1 complete (T06, T10) |
| B | T26, T27 | T25 |
| C | T28, T29 | T27 |
| D | T30, T31 | T28 (for T30), T29 (for T31) |

T32 requires T30 and can be executed immediately after.

---

## Risk Register (v2)

| # | Risk | Mitigation |
|---|------|-----------|
| R8 | `MetaData().reflect()` caches table definitions; reflecting the same table name twice in one session may return stale data | Always create a fresh `MetaData()` instance inside `reflect_asset_table`; never reuse across calls |
| R9 | `table.create(engine)` in `create_asset_table` executes DDL outside the current ORM session transaction | This is intentional and safe for SQLite (DDL auto-commits); document that `create_asset_table` must be called before `session.flush()` inserts the metadata row |
| R10 | `inspect(engine).has_table()` may return stale results if called inside a transaction that already created the table | Call `has_table` before any DDL; if the orphan check race condition is a concern, rely on the prior `DuplicateError` from the metadata query as the primary guard |
| R11 | `result.inserted_primary_key[0]` requires the dialect to support `lastrowid`; SQLite supports it | Confirmed safe for SQLite + SQLAlchemy 2.x; no action needed |
| R12 | `ReferenceError` name shadows Python built-in `ReferenceError` | The domain `ReferenceError` in `src.services.exceptions` already exists and overrides the built-in within the package; import explicitly from `src.services.exceptions` in all service files |
| R13 | Dynamic tables not tracked by Alembic: if DB is recreated, `asset_table_metadata` rows may reference tables that were not recreated | Document in README: after DB recreation, `create-table` must be re-run for each registered table, or a future migration script must re-create them |

---

## T33 — Add `BackupError` to `src/services/exceptions.py`

**Files:** `src/services/exceptions.py` (modify)

**Depends on:** none — prerequisite for T34 and T35.

**Implement:**

Append the following class at the end of the file, after the existing `RowImportError` class:

```python
class BackupError(AssetManagerError):
    """Raised when a backup or restore operation fails."""
```

No other changes to the file.

**Verify:**
```python
from src.services.exceptions import BackupError, AssetManagerError
assert issubclass(BackupError, AssetManagerError)
```

---

## T34 — Service: `BackupService`

**Files:** `src/services/backup_service.py` (create)

**Depends on:** T33 (`BackupError` must exist).

**Full file content:**

```python
"""Backup and restore operations for the SQLite database."""
import sqlite3
from pathlib import Path

from src.services.exceptions import BackupError

_SQLITE_HEADER = b"SQLite format 3\x00"


class BackupService:
    @staticmethod
    def create_backup(db_path: Path, output_path: Path) -> None:
        """Create a backup of the SQLite DB at db_path to output_path.

        Creates output_path.parent (mkdir -p).
        Uses sqlite3.Connection.backup() API.
        Raises BackupError on any failure.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with sqlite3.connect(str(db_path)) as src:
                with sqlite3.connect(str(output_path)) as dst:
                    src.backup(dst)
        except Exception as exc:
            raise BackupError(f"Failed to create backup: {exc}") from exc

    @staticmethod
    def restore_backup(db_path: Path, backup_path: Path) -> None:
        """Restore backup_path over db_path.

        Validation:
          - backup_path must exist and be a regular file.
          - First 16 bytes must equal the SQLite magic header.

        Safety:
          - Renames db_path → db_path.with_suffix('.tmp') before writing.
          - On success: unlinks the .tmp file.
          - On failure: unlinks partial db_path, renames .tmp back, raises BackupError.
        """
        if not backup_path.exists():
            raise BackupError(f"Backup file not found: {backup_path}")
        if not backup_path.is_file():
            raise BackupError(f"Not a regular file: {backup_path}")
        try:
            with backup_path.open("rb") as f:
                header = f.read(16)
        except OSError as exc:
            raise BackupError(f"Cannot read backup file: {exc}") from exc
        if header != _SQLITE_HEADER:
            raise BackupError(f"Not a valid SQLite database: {backup_path}")

        tmp_path = db_path.with_suffix(".tmp")
        has_existing = db_path.exists()
        if has_existing:
            db_path.rename(tmp_path)

        try:
            with sqlite3.connect(str(backup_path)) as src:
                with sqlite3.connect(str(db_path)) as dst:
                    src.backup(dst)
        except Exception as exc:
            try:
                db_path.unlink(missing_ok=True)
            except OSError:
                pass
            if has_existing:
                try:
                    tmp_path.rename(db_path)
                except OSError:
                    pass
            raise BackupError(f"Failed to restore backup: {exc}") from exc

        if has_existing:
            tmp_path.unlink()
```

**Implementation notes:**

- `sqlite3.Connection.backup(dest)` performs an online backup using SQLite's backup API; it is safe to call while WAL mode is active because it copies page-by-page.
- `db_path.with_suffix(".tmp")` on `data/app.db` produces `data/app.tmp`. On Linux, `Path.rename()` is atomic when source and destination are on the same filesystem.
- The rollback block uses `missing_ok=True` on `unlink` (Python 3.8+) so a second failure does not mask the original exception.
- `sqlite3.connect()` does **not** create parent directories. For `create_backup`, `output_path.parent.mkdir(parents=True, exist_ok=True)` handles this. For `restore_backup`, the db_path directory is guaranteed to exist because `create_engine_for` was already called.

**Verify (manual):**

```python
from pathlib import Path
from src.services.backup_service import BackupService
from src.services.exceptions import BackupError

# Happy path — create
BackupService.create_backup(Path("data/app.db"), Path("backups/test.db"))
assert Path("backups/test.db").exists()

# Happy path — restore
BackupService.restore_backup(Path("data/app.db"), Path("backups/test.db"))

# Not found
try:
    BackupService.restore_backup(Path("data/app.db"), Path("nope.db"))
except BackupError as e:
    assert "not found" in str(e).lower()

# Invalid header
try:
    BackupService.restore_backup(Path("data/app.db"), Path("/etc/passwd"))
except BackupError as e:
    assert "valid sqlite" in str(e).lower()
```

---

## T35 — CLI: `backup_cli`

**Files:** `src/cli/backup_cli.py` (create)

**Depends on:** T33 (`BackupError`), T34 (`BackupService`).

**Full file content:**

```python
"""CLI commands for database backup and restore."""
from __future__ import annotations

from pathlib import Path

import click

from src.db.session import create_engine_for, get_session, init_db
from src.services.backup_service import BackupService
from src.services.exceptions import BackupError


@click.group("backup")
def backup_cli() -> None:
    """Database backup and restore operations."""


@backup_cli.command("create")
@click.argument("output_path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def backup_create(ctx: click.Context, output_path: Path) -> None:
    """Create a backup of the current database."""
    db_path = Path(ctx.obj["engine"].url.database)
    if not db_path.exists():
        click.echo(f"Error: Database file not found: {db_path}", err=True)
        ctx.exit(1)
    if output_path.exists():
        click.confirm(f"'{output_path}' already exists. Overwrite?", abort=True)
    try:
        BackupService.create_backup(db_path, output_path)
    except BackupError as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)
    click.echo(f"Backup created: {output_path}")


@backup_cli.command("restore")
@click.argument("backup_file", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def backup_restore(ctx: click.Context, backup_file: Path) -> None:
    """Restore the database from a backup file."""
    db_path = Path(ctx.obj["engine"].url.database)
    click.echo(f"WARNING: This will overwrite '{db_path}' with '{backup_file}'.")
    click.confirm("Are you sure you want to continue?", abort=True)

    # Close all active connections before file-level operations.
    ctx.obj["session"].close()
    ctx.obj["engine"].dispose()

    try:
        BackupService.restore_backup(db_path, backup_file)
    except BackupError as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)

    # Re-initialise engine and session on the restored DB.
    new_engine = create_engine_for(db_path)
    init_db(new_engine)
    new_session_cm = get_session()
    new_session = new_session_cm.__enter__()
    ctx.obj["engine"] = new_engine
    ctx.obj["session"] = new_session
    ctx.call_on_close(lambda: new_session_cm.__exit__(None, None, None))

    click.echo(f"Database restored from '{backup_file}'.")
```

**Implementation notes:**

- `ctx.obj["engine"].url.database` returns the filesystem path string embedded in the SQLAlchemy URL (e.g. `data/app.db`); wrapping it in `Path()` normalises it.
- `session.close()` in SQLAlchemy 2.x resets the session to a clean state without committing or rolling back; it is safe to call before `engine.dispose()`. The original cleanup callback registered in `main.py` will subsequently call `session_cm.__exit__(None, None, None)`, which commits an empty transaction — this is harmless.
- `engine.dispose()` closes all DBAPI connections in the pool, releasing OS-level file locks on the WAL and SHM files before the rename/replace operation.
- After a successful restore, a fresh engine and session are constructed and registered via `ctx.call_on_close` so that any further commands in the same process (unlikely in practice) work correctly.
- `click.confirm(..., abort=True)` raises `click.exceptions.Abort` if the user answers "N"; Click handles `Abort` by printing "Aborted!" and exiting cleanly with code 1.

**Verify:**

```bash
uv run python -m main backup --help
# Expected: shows "create" and "restore" subcommands

uv run python -m main backup create --help
# Expected: shows OUTPUT_PATH argument

uv run python -m main backup restore --help
# Expected: shows BACKUP_FILE argument
```

---

## T36 — Register `backup_cli` in `main.py`

**Files:** `main.py` (modify)

**Depends on:** T35 (`backup_cli` must exist).

**Implement:**

1. Add the import alongside the existing CLI imports (keep imports alphabetically grouped with other `src.cli.*` imports):

   ```python
   from src.cli.backup_cli import backup_cli
   ```

2. Append the `add_command` call after the existing four commands:

   ```python
   cli.add_command(backup_cli)
   ```

The final state of the relevant section of `main.py`:

```python
from src.cli.asset_cli import asset_cli
from src.cli.backup_cli import backup_cli
from src.cli.group_cli import group_cli
from src.cli.member_cli import member_cli
from src.cli.position_cli import position_cli

# ... (cli group definition unchanged) ...

cli.add_command(group_cli)
cli.add_command(position_cli)
cli.add_command(member_cli)
cli.add_command(asset_cli)
cli.add_command(backup_cli)
```

No other changes to `main.py`.

**Verify:**

```bash
uv run python -m main --help
# Expected: "backup" appears in the list of available commands

uv run python -m main backup --help
# Expected: "Database backup and restore operations."
#           Groups: create, restore
```

---

## End-to-End Smoke Test — Backup / Restore (run after T36)

Precondition: `data/app.db` exists with at least one migrated schema (run `uv run alembic upgrade head` if needed).

### Test 1 — Create backup (happy path)

```bash
uv run python -m main backup create backups/backup_test.db
```

Expected:
- `backups/` directory is created.
- `backups/backup_test.db` is written.
- Output: `Backup created: backups/backup_test.db`
- Exit code: 0.

```bash
file backups/backup_test.db
# Expected: "SQLite 3.x database"
```

### Test 2 — Create backup to existing path (overwrite prompt)

```bash
uv run python -m main backup create backups/backup_test.db
```

Expected:
- Prompt: `'backups/backup_test.db' already exists. Overwrite? [y/N]:`
- Answer **N** → prints `Aborted!`, exits 1, file is unchanged.
- Answer **Y** → overwrites file, prints success, exits 0.

### Test 3 — Restore backup (happy path)

```bash
uv run python -m main backup restore backups/backup_test.db
```

Expected:
- Output: `WARNING: This will overwrite 'data/app.db' with 'backups/backup_test.db'.`
- Prompt: `Are you sure you want to continue? [y/N]:`
- Answer **Y** → `Database restored from 'backups/backup_test.db'.`, exit 0.
- `data/app.db.tmp` must not exist after a successful restore.

Validate restore fidelity:
```bash
uv run python -m main group list
# Expected: same rows as before the backup was taken.
```

### Test 4 — Restore non-existent file

```bash
uv run python -m main backup restore nonexistent.db
```

Expected:
- WARNING displayed, user confirms.
- Output (stderr): `Error: Backup file not found: nonexistent.db`
- Exit code: 1.
- `data/app.db` is **unchanged** (the original file was never renamed because the error is raised before the rename step).

### Test 5 — Restore invalid file (bad SQLite header)

```bash
uv run python -m main backup restore /etc/passwd
```

Expected:
- WARNING displayed, user confirms.
- Output (stderr): `Error: Not a valid SQLite database: /etc/passwd`
- Exit code: 1.
- `data/app.db` is **unchanged** (the header check fires before the rename step).

---

## Task Dependency Graph (v3)

```
T33 (BackupError) ──► T34 (BackupService) ──► T35 (backup_cli) ──► T36 (main.py)
```

All four tasks are strictly sequential. T33 can begin immediately after the v2 task set is complete.

### Parallelisable task groups (backup feature)

| Group | Tasks | Gate |
|-------|-------|------|
| E | T33 | v2 complete (T32) |
| F | T34 | T33 |
| G | T35 | T33 + T34 |
| H | T36 | T35 |

---

## Risk Register (v3)

| # | Risk | Mitigation |
|---|------|-----------|
| R14 | WAL (`app.db-wal`) or SHM (`app.db-shm`) files may remain on disk after `engine.dispose()` if SQLite did not checkpoint | Calling `engine.dispose()` closes all DBAPI connections, which triggers a WAL checkpoint. Verify post-restore that `-wal` and `-shm` files are absent; if they remain, they are stale and SQLite will reconcile them on the next open |
| R15 | `db_path.with_suffix('.tmp')` collides with `.tmp` suffix if the database file has no extension (e.g. `data/appdb`) | The default DB path is always `data/app.db`; document that non-`.db` paths are unsupported for restore. Alternatively check for `tmp_path.exists()` and raise `BackupError` before proceeding |
| R16 | `sqlite3.connect()` on a WAL-mode DB opened read-only by another process during restore may raise `OperationalError: database is locked` | `engine.dispose()` must be called before restore. If an external process holds a read lock, the `BackupError` message will surface the underlying `OperationalError` detail to the user |
| R17 | The original cleanup callback in `main.py` tries to commit/close the old session after `backup_restore` has already called `session.close()` | In SQLAlchemy 2.x, `Session.close()` resets to a clean state; the subsequent empty `commit()` from the cleanup callback is a no-op. Confirmed safe |
