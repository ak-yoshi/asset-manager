# Architecture Design

> Personnel Management System — `asset-manager`
> Target: Japanese departmental use · Platform: Linux server (always-on) · Date: 2026-03-27

---

## 1. Overview

A CUI-only personnel management system for a Japanese department.
It manages members, organisational groups, and job positions, with full
audit history of field-level changes.  The system is designed to grow:
a runtime schema registry lets new entity types (e.g. "assets") be added
without modifying core infrastructure code.

---

## 2. Goals and Non-Goals

**Goals:**
- CRUD for `members`, `groups`, and `positions` via a terminal CLI.
- Soft-delete for members; hard-delete guarded by referential-integrity checks for groups/positions.
- Field-level diff history on every member update.
- Full SQL-injection safety through SQLAlchemy ORM (no raw string SQL).
- Concurrency safety: SQLite WAL mode + SQLAlchemy serialised write path.
- Runtime schema introspection via a `SchemaRegistry` (dynamic table discovery, extensibility hook).
- Business-rule validation (supervisor constraint, FK existence) enforced at the service layer.

**Non-Goals:**
- No web layer, no REST API, no CSRF mitigations (CUI only).
- No Docker / containerisation.
- No authentication / authorisation beyond recording `operator_auth_id` in history.
- No full-text search engine integration.
- No async concurrency (SQLite + synchronous SQLAlchemy is sufficient).

---

## 3. Assumptions and Constraints

| # | Assumption / Constraint |
|---|------------------------|
| 1 | Single-writer workload on SQLite; WAL mode eliminates reader-writer contention. |
| 2 | `uv` manages the virtual environment; `pyproject.toml` is the single source of truth for dependencies. |
| 3 | `supervisor_auth_id` is NULL iff `position.is_admin = True`; cross-table CHECK is unenforceable in SQLite DDL, so this is a service-layer invariant. |
| 4 | `auth_id` values are externally issued opaque strings (e.g. SSO IDs); uniqueness is the system's responsibility. |
| 5 | `data/` is gitignored; DB files are never committed. |
| 6 | Python 3.12 union syntax (`X \| Y`) and `match` statements are permitted. |
| 7 | SQLAlchemy 2.x (mapped `DeclarativeBase`, `MappedColumn`) is used throughout. |
| 8 | Pydantic v2 is used for input validation DTOs at service-layer boundaries. |
| 9 | Click is used for CLI; subcommand groups mirror service boundaries. |
| 10 | Alembic is used for schema migrations to ensure reproducible DB evolution. |

---

## 4. System Architecture

### 4.1 Layer Diagram

```
╔══════════════════════════════════════════════════════════════════╗
║                          CLI Layer                               ║
║  ┌───────────────┐  ┌──────────────┐  ┌──────────────────────┐  ║
║  │  member_cli   │  │  group_cli   │  │    position_cli      │  ║
║  │  (Click cmds) │  │  (Click cmds)│  │    (Click cmds)      │  ║
║  └───────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  ║
╚══════════╪═════════════════╪══════════════════════╪═════════════╝
           │                 │                      │
╔══════════╪═════════════════╪══════════════════════╪═════════════╗
║          │        Service Layer                   │             ║
║  ┌───────▼───────┐  ┌──────▼───────┐  ┌──────────▼───────────┐  ║
║  │ MemberService │  │ GroupService │  │   PositionService    │  ║
║  └───────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  ║
║          │     ┌───────────┴───────────────────┐  │             ║
║          └────►│       HistoryService           │◄─┘             ║
║                └───────────────────────────────┘               ║
╚════════════════════════════╪════════════════════════════════════╝
                             │
╔════════════════════════════╪════════════════════════════════════╗
║                    Model Layer (ORM)                             ║
║  ┌──────────┐  ┌───────┐  ┌──────────┐  ┌───────────────────┐  ║
║  │  Member  │  │ Group │  │ Position │  │  MemberHistory    │  ║
║  └────┬─────┘  └───┬───┘  └─────┬────┘  └─────────┬─────────┘  ║
╚═══════╪════════════╪════════════╪═══════════════════╪═══════════╝
        │            │            │                   │
╔═══════╪════════════╪════════════╪═══════════════════╪═══════════╗
║       │         DB Layer        │                   │           ║
║  ┌────▼────────────▼────────────▼───────────────────▼────────┐  ║
║  │              db/session.py                                 │  ║
║  │   Engine · SessionFactory · init_db() · transactional()   │  ║
║  └────────────────────────┬───────────────────────────────────┘  ║
║                           │                                     ║
║  ┌────────────────────────▼───────────────────────────────────┐  ║
║  │              db/registry.py  (SchemaRegistry)               │  ║
║  │   Wraps SQLAlchemy MetaData · runtime table/column lookup   │  ║
║  └────────────────────────────────────────────────────────────┘  ║
╚═══════════════════════════╪════════════════════════════════════╝
                            │
              ┌─────────────▼─────────────┐
              │    SQLite3  data/app.db    │
              │  WAL mode · NullPool or   │
              │  StaticPool (single proc) │
              └───────────────────────────┘
```

### 4.2 Request Flow — Member Update

```
CLI: member update --auth-id X --email new@example.com --operator-id ADMIN
  │
  ▼
MemberCLI.update_cmd()
  │  parse & validate input with Click types
  ▼
MemberService.update(auth_id, operator_auth_id, email=...)
  │  1. load Member within transaction
  │  2. validate FKs, supervisor constraint
  │  3. Pydantic model validates new field values
  │  4. compute diff (old vs new)
  │  5. apply changes to ORM object
  │  6. call HistoryService.record_change() for each diff
  │  7. Session.commit()
  ▼
SQLite WAL (serialised write)
```

---

## 5. Module Breakdown

| Module | File | Responsibility |
|--------|------|----------------|
| DB session | `src/db/session.py` | Engine creation, session factory, WAL init, `init_db()` |
| Schema registry | `src/db/registry.py` | Runtime table/column introspection via SQLAlchemy `MetaData` |
| Base model | `src/models/base.py` | `DeclarativeBase`, shared `TimestampMixin` |
| Member model | `src/models/member.py` | `Member` ORM class + supervisor self-ref |
| Group model | `src/models/group.py` | `Group` ORM class |
| Position model | `src/models/position.py` | `Position` ORM class |
| History model | `src/models/member_history.py` | `MemberHistory` ORM class |
| Member service | `src/services/member_service.py` | Member CRUD, soft-delete, supervisor-rule enforcement |
| Group service | `src/services/group_service.py` | Group CRUD, referential-integrity guard on delete |
| Position service | `src/services/position_service.py` | Position CRUD, referential-integrity guard on delete |
| History service | `src/services/history_service.py` | Write & query `member_history` diff records |
| Member CLI | `src/cli/member_cli.py` | Click command group `member` |
| Group CLI | `src/cli/group_cli.py` | Click command group `group` |
| Position CLI | `src/cli/position_cli.py` | Click command group `position` |
| Entry point | `main.py` | Assemble CLI, configure DB path, register command groups |

---

## 6. Directory Structure

```
asset-manager/
├── main.py                        # Entry point; assembles Click app
├── pyproject.toml                 # uv / PEP 517 project manifest
├── alembic.ini                    # Alembic migration config
├── README.md
├── .gitignore                     # data/ excluded
│
├── alembic/
│   ├── env.py                     # Migration environment (imports Base.metadata)
│   └── versions/                  # Auto-generated revision scripts
│
├── data/                          # Runtime DB files (gitignored)
│   └── app.db                     # SQLite3 database
│
├── docs/
│   └── architecture.md            # This document
│
└── src/
    ├── __init__.py
    │
    ├── db/
    │   ├── __init__.py
    │   ├── session.py             # Engine, SessionFactory, init_db, transactional
    │   └── registry.py            # SchemaRegistry — dynamic metadata introspection
    │
    ├── models/
    │   ├── __init__.py            # Re-exports all ORM classes for Alembic discovery
    │   ├── base.py                # DeclarativeBase, TimestampMixin
    │   ├── member.py              # Member
    │   ├── group.py               # Group
    │   ├── position.py            # Position
    │   └── member_history.py      # MemberHistory
    │
    ├── services/
    │   ├── __init__.py
    │   ├── exceptions.py          # Domain exceptions (DuplicateError, NotFoundError, …)
    │   ├── member_service.py      # MemberService
    │   ├── group_service.py       # GroupService
    │   ├── position_service.py    # PositionService
    │   └── history_service.py     # HistoryService
    │
    └── cli/
        ├── __init__.py
        ├── member_cli.py          # Click group: member create/list/search/update/delete
        ├── group_cli.py           # Click group: group create/list/delete
        └── position_cli.py        # Click group: position create/list/delete
```

---

## 7. Data Models

### 7.1 ER Diagram

```mermaid
erDiagram
    groups {
        INTEGER id        PK "autoincrement"
        TEXT    name      UK "NOT NULL"
    }

    positions {
        INTEGER id        PK "autoincrement"
        TEXT    name      UK "NOT NULL"
        BOOLEAN is_admin     "NOT NULL"
    }

    members {
        TEXT     auth_id            PK
        TEXT     last_name             "NOT NULL"
        TEXT     first_name            "NOT NULL"
        TEXT     email              UK "NOT NULL"
        INTEGER  group_id           FK "→ groups.id, NOT NULL"
        INTEGER  position_id        FK "→ positions.id, NOT NULL"
        TEXT     supervisor_auth_id FK "→ members.auth_id, nullable"
        DATETIME created_at            "NOT NULL, default=now()"
        DATETIME updated_at            "NOT NULL, default=now()"
        DATETIME deleted_at            "nullable — soft delete sentinel"
    }

    member_history {
        INTEGER  id         PK "autoincrement"
        TEXT     auth_id    FK "→ members.auth_id, NOT NULL"
        TEXT     field_name    "NOT NULL"
        TEXT     old_value     "nullable"
        TEXT     new_value     "nullable"
        DATETIME changed_at   "NOT NULL, default=now()"
        TEXT     changed_by   "NOT NULL — operator auth_id or 'system'"
    }

    groups    ||--o{ members        : "group_id"
    positions ||--o{ members        : "position_id"
    members   |o--o{ members        : "supervisor_auth_id (self)"
    members   ||--o{ member_history : "auth_id"
```

### 7.2 Column Detail

#### `groups`
| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PK, autoincrement |
| `name` | TEXT | UNIQUE, NOT NULL |

#### `positions`
| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PK, autoincrement |
| `name` | TEXT | UNIQUE, NOT NULL |
| `is_admin` | BOOLEAN | NOT NULL |

#### `members`
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `auth_id` | TEXT | PK | External SSO ID |
| `last_name` | TEXT | NOT NULL | |
| `first_name` | TEXT | NOT NULL | |
| `email` | TEXT | UNIQUE, NOT NULL | |
| `group_id` | INTEGER | FK → groups.id, NOT NULL | |
| `position_id` | INTEGER | FK → positions.id, NOT NULL | |
| `supervisor_auth_id` | TEXT | FK → members.auth_id, nullable | NULL iff position.is_admin=True (service enforced) |
| `created_at` | DATETIME | NOT NULL, default=`utcnow()` | |
| `updated_at` | DATETIME | NOT NULL, default=`utcnow()`, onupdate | |
| `deleted_at` | DATETIME | nullable | Soft-delete sentinel |

#### `member_history`
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | INTEGER | PK, autoincrement | |
| `auth_id` | TEXT | FK → members.auth_id, NOT NULL | |
| `field_name` | TEXT | NOT NULL | Python attribute name of changed field |
| `old_value` | TEXT | nullable | String-coerced old value |
| `new_value` | TEXT | nullable | String-coerced new value |
| `changed_at` | DATETIME | NOT NULL, default=`utcnow()` | |
| `changed_by` | TEXT | NOT NULL | Operator `auth_id` or literal `"system"` |

### 7.3 Supervisor Invariant (service-layer rule)

```
IF   position.is_admin = True   →  members.supervisor_auth_id MUST be NULL
IF   position.is_admin = False  →  members.supervisor_auth_id MUST NOT be NULL
```

This cross-table constraint cannot be expressed in SQLite DDL CHECK clauses and is
therefore validated inside `MemberService.create()` and `MemberService.update()`
before any write is committed.

---

## 8. API and Interface Contracts

### 8.1 `src/db/session.py`

```python
from collections.abc import Generator
from contextlib import contextmanager
from sqlalchemy import Engine
from sqlalchemy.orm import Session

DB_URL_DEFAULT: str  # "sqlite:///data/app.db"

def create_engine_for(db_path: str) -> Engine:
    """
    Create a SQLAlchemy Engine for the given SQLite path.
    Enables WAL mode, foreign_keys=ON, and sets connect_args for
    check_same_thread=False (thread-safe for single-writer use).
    """

def init_db(engine: Engine) -> None:
    """
    Create all tables that are not yet present (idempotent).
    Delegates to Base.metadata.create_all(engine).
    """

@contextmanager
def get_session(engine: Engine) -> Generator[Session, None, None]:
    """
    Yield a Session bound to a single transaction.
    Commits on clean exit; rolls back on any exception.
    Closes session in finally.
    """
```

### 8.2 `src/db/registry.py`

```python
from dataclasses import dataclass
from sqlalchemy import Engine

@dataclass(frozen=True)
class ColumnInfo:
    name: str
    type_name: str   # e.g. "TEXT", "INTEGER", "DATETIME", "BOOLEAN"
    nullable: bool
    primary_key: bool
    foreign_keys: list[str]  # e.g. ["groups.id"]

class SchemaRegistry:
    """
    Runtime introspection of the live database schema.
    Reflects SQLAlchemy MetaData from the engine on first access (lazy).
    Enables the system to discover tables/columns without hard-coded knowledge —
    the extensibility hook for future entity types (e.g. 'assets').
    """

    def __init__(self, engine: Engine) -> None: ...

    def refresh(self) -> None:
        """Re-reflect metadata from the database (call after migrations)."""

    def get_table_names(self) -> list[str]:
        """Return sorted list of all table names present in the database."""

    def table_exists(self, table_name: str) -> bool: ...

    def get_columns(self, table_name: str) -> list[ColumnInfo]:
        """
        Return column metadata for the given table.
        Raises KeyError if table_name is not found.
        """
```

### 8.3 `src/models/base.py`

```python
from datetime import datetime
from sqlalchemy.orm import DeclarativeBase, MappedColumn, mapped_column

class Base(DeclarativeBase):
    """Project-wide declarative base. All ORM models inherit from this."""

class TimestampMixin:
    """
    Adds created_at / updated_at to any ORM model.
    updated_at uses onupdate=datetime.utcnow.
    """
    created_at: MappedColumn[datetime]
    updated_at: MappedColumn[datetime]
```

### 8.4 `src/models/member.py`

```python
from datetime import datetime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .base import Base, TimestampMixin

class Member(Base, TimestampMixin):
    __tablename__ = "members"

    auth_id: Mapped[str]                         # PK
    last_name: Mapped[str]
    first_name: Mapped[str]
    email: Mapped[str]                           # UNIQUE
    group_id: Mapped[int]                        # FK → groups.id
    position_id: Mapped[int]                     # FK → positions.id
    supervisor_auth_id: Mapped[str | None]       # FK → members.auth_id
    deleted_at: Mapped[datetime | None]

    # Relationships
    group: Mapped["Group"]
    position: Mapped["Position"]
    supervisor: Mapped["Member | None"]
    history: Mapped[list["MemberHistory"]]

    @property
    def full_name(self) -> str:
        """Return '{last_name} {first_name}'."""
```

### 8.5 `src/models/group.py`

```python
from sqlalchemy.orm import Mapped
from .base import Base

class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int]     # PK autoincrement
    name: Mapped[str]   # UNIQUE NOT NULL
```

### 8.6 `src/models/position.py`

```python
from sqlalchemy.orm import Mapped
from .base import Base

class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int]        # PK autoincrement
    name: Mapped[str]      # UNIQUE NOT NULL
    is_admin: Mapped[bool] # NOT NULL
```

### 8.7 `src/models/member_history.py`

```python
from datetime import datetime
from sqlalchemy.orm import Mapped
from .base import Base

class MemberHistory(Base):
    __tablename__ = "member_history"

    id: Mapped[int]               # PK autoincrement
    auth_id: Mapped[str]          # FK → members.auth_id
    field_name: Mapped[str]
    old_value: Mapped[str | None]
    new_value: Mapped[str | None]
    changed_at: Mapped[datetime]  # default=utcnow
    changed_by: Mapped[str]       # operator auth_id or "system"
```

### 8.8 `src/services/exceptions.py`

```python
class PersonnelError(Exception):
    """Base domain exception."""

class NotFoundError(PersonnelError):
    """Entity not found by the given identifier."""

class DuplicateError(PersonnelError):
    """Unique-constraint violation (auth_id, email, name)."""

class ReferentialIntegrityError(PersonnelError):
    """Delete rejected because active members reference this row."""

class SupervisorConstraintError(PersonnelError):
    """supervisor_auth_id violates the is_admin invariant."""

class ValidationError(PersonnelError):
    """Input value failed Pydantic/business-rule validation."""
```

### 8.9 `src/services/member_service.py`

```python
from sqlalchemy.orm import Session
from src.models.member import Member

class MemberService:
    def __init__(self, session: Session) -> None: ...

    def create(
        self,
        *,
        auth_id: str,
        last_name: str,
        first_name: str,
        email: str,
        group_id: int,
        position_id: int,
        supervisor_auth_id: str | None,
        operator_auth_id: str,
    ) -> Member:
        """
        Create a new member.

        Validates:
          - auth_id uniqueness (raises DuplicateError)
          - email uniqueness (raises DuplicateError)
          - full_name uniqueness within active members (raises DuplicateError)
          - group_id exists (raises NotFoundError)
          - position_id exists (raises NotFoundError)
          - supervisor invariant: non-admin must have supervisor (raises SupervisorConstraintError)
          - supervisor_auth_id exists and is active if provided (raises NotFoundError)
        Writes creation event to member_history via HistoryService.
        """

    def get_by_auth_id(self, auth_id: str) -> Member:
        """
        Return active (non-deleted) member.
        Raises NotFoundError if not found or soft-deleted.
        """

    def list_active(
        self,
        page: int = 1,
        page_size: int = 50,
    ) -> list[Member]:
        """
        Return paginated list of members where deleted_at IS NULL.
        Results ordered by last_name, first_name ASC.
        """

    def search(
        self,
        *,
        auth_id: str | None = None,
        name: str | None = None,    # substring match on last_name || first_name
        email: str | None = None,   # exact match
    ) -> list[Member]:
        """
        Search active members by any combination of criteria.
        At least one criterion must be provided (raises ValidationError otherwise).
        """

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
        supervisor_auth_id: str | None = None,
    ) -> Member:
        """
        Update one or more fields of an active member.

        Only fields explicitly passed (non-None in this call) are changed.
        For each changed field: validates new value, then calls
        HistoryService.record_change(field_name, old_value, new_value, changed_by).
        Re-validates supervisor invariant after any position change.
        Returns the updated Member.
        Raises NotFoundError, DuplicateError, SupervisorConstraintError, ValidationError.
        """

    def soft_delete(
        self,
        auth_id: str,
        operator_auth_id: str,
    ) -> None:
        """
        Set deleted_at = utcnow().
        Writes a 'deleted_at' history entry.
        Raises NotFoundError if already deleted.
        """
```

### 8.10 `src/services/group_service.py`

```python
from sqlalchemy.orm import Session
from src.models.group import Group

class GroupService:
    def __init__(self, session: Session) -> None: ...

    def create(self, *, name: str) -> Group:
        """
        Create a new group.
        Raises DuplicateError if name already exists.
        """

    def get_by_id(self, group_id: int) -> Group:
        """Raises NotFoundError if absent."""

    def list_all(self) -> list[Group]:
        """Return all groups ordered by name ASC."""

    def delete(self, group_id: int) -> None:
        """
        Hard-delete a group.
        Raises ReferentialIntegrityError if any active member references this group.
        Raises NotFoundError if group_id is absent.
        """
```

### 8.11 `src/services/position_service.py`

```python
from sqlalchemy.orm import Session
from src.models.position import Position

class PositionService:
    def __init__(self, session: Session) -> None: ...

    def create(self, *, name: str, is_admin: bool) -> Position:
        """
        Create a new position.
        Raises DuplicateError if name already exists.
        """

    def get_by_id(self, position_id: int) -> Position:
        """Raises NotFoundError if absent."""

    def list_all(self) -> list[Position]:
        """Return all positions ordered by name ASC."""

    def delete(self, position_id: int) -> None:
        """
        Hard-delete a position.
        Raises ReferentialIntegrityError if any active member references this position.
        Raises NotFoundError if position_id is absent.
        """
```

### 8.12 `src/services/history_service.py`

```python
from datetime import datetime
from sqlalchemy.orm import Session
from src.models.member_history import MemberHistory

class HistoryService:
    def __init__(self, session: Session) -> None: ...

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

    def get_history_for_member(
        self,
        auth_id: str,
        *,
        limit: int = 200,
    ) -> list[MemberHistory]:
        """
        Return history for the given auth_id, newest first.
        Does not restrict to active members (history survives soft-delete).
        """
```

### 8.13 `src/cli/member_cli.py`

```python
import click

# Click group registered as `member` subcommand.
# Each command constructs a Session via get_session(), then delegates to MemberService.

@click.group(name="member")
def member_group() -> None:
    """Commands for managing members."""

@member_group.command("create")
@click.option("--auth-id", required=True)
@click.option("--last-name", required=True)
@click.option("--first-name", required=True)
@click.option("--email", required=True)
@click.option("--group-id", type=int, required=True)
@click.option("--position-id", type=int, required=True)
@click.option("--supervisor-id", default=None)
@click.option("--operator-id", required=True)
def create_cmd(...) -> None: ...

@member_group.command("list")
@click.option("--page", default=1, type=int)
@click.option("--page-size", default=50, type=int)
def list_cmd(...) -> None: ...

@member_group.command("search")
@click.option("--auth-id")
@click.option("--name")
@click.option("--email")
def search_cmd(...) -> None: ...

@member_group.command("update")
@click.option("--auth-id", required=True)
@click.option("--operator-id", required=True)
@click.option("--last-name")
@click.option("--first-name")
@click.option("--email")
@click.option("--group-id", type=int)
@click.option("--position-id", type=int)
@click.option("--supervisor-id")
def update_cmd(...) -> None: ...

@member_group.command("delete")
@click.option("--auth-id", required=True)
@click.option("--operator-id", required=True)
def delete_cmd(...) -> None: ...

@member_group.command("history")
@click.option("--auth-id", required=True)
def history_cmd(...) -> None: ...
```

### 8.14 `src/cli/group_cli.py`

```python
@click.group(name="group")
def group_group() -> None:
    """Commands for managing groups."""

@group_group.command("create")
@click.option("--name", required=True)
def create_cmd(...) -> None: ...

@group_group.command("list")
def list_cmd(...) -> None: ...

@group_group.command("delete")
@click.option("--id", "group_id", type=int, required=True)
def delete_cmd(...) -> None: ...
```

### 8.15 `src/cli/position_cli.py`

```python
@click.group(name="position")
def position_group() -> None:
    """Commands for managing positions."""

@position_group.command("create")
@click.option("--name", required=True)
@click.option("--is-admin", is_flag=True, default=False)
def create_cmd(...) -> None: ...

@position_group.command("list")
def list_cmd(...) -> None: ...

@position_group.command("delete")
@click.option("--id", "position_id", type=int, required=True)
def delete_cmd(...) -> None: ...
```

### 8.16 `main.py`

```python
import click
from src.db.session import create_engine_for, init_db
from src.cli.member_cli import member_group
from src.cli.group_cli import group_group
from src.cli.position_cli import position_group

DB_PATH: str = "data/app.db"

@click.group()
@click.option("--db", default=DB_PATH, show_default=True, help="Path to SQLite database file.")
@click.pass_context
def cli(ctx: click.Context, db: str) -> None:
    """Personnel Management System."""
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

---

## 9. Technology Selection Rationale

| Technology | Choice | Rationale |
|-----------|--------|-----------|
| **Language** | Python 3.12 | Required. Union syntax `X \| Y`, `match`, improved `tomllib`. |
| **Package manager** | uv | Already set up. Fastest resolver; `pyproject.toml`-native; PEP 517 compliant. |
| **Database** | SQLite3 | Required. Zero-process, file-based, perfect for single-server always-on CUI tool. WAL mode enables concurrent reads without blocking writes. |
| **ORM** | SQLAlchemy 2.x | Required. Parameterised queries prevent SQL injection. Declarative mapped classes provide type-safe column definitions. `MetaData.reflect()` powers SchemaRegistry. |
| **Migrations** | Alembic | The canonical SQLAlchemy migration tool. Reproducible schema evolution; essential for long-running production DBs. Generates diff scripts automatically from model changes. |
| **Input validation** | Pydantic v2 | High-performance; integrates naturally with Python dataclasses/type hints. Used at service-layer boundaries to reject malformed input before DB access. |
| **CLI framework** | Click | Composable command groups mirror service boundaries exactly. Decorator-based, well-tested, excellent UX for CUI tools. Typer (Click wrapper) adds type inference but Click directly is lighter. |
| **Concurrency model** | Synchronous + WAL | SQLite with WAL + `check_same_thread=False` handles concurrent reads safely. Single writer per transaction is the correct model for a departmental CUI tool with no high write-concurrency requirement. No async complexity needed. |

**Rejected alternatives:**

| Alternative | Reason Rejected |
|-------------|-----------------|
| PostgreSQL | Overkill for single-server, single-department; adds process management complexity contrary to "no Docker" constraint. |
| Tortoise ORM / Peewee | Smaller ecosystem; SQLAlchemy 2.x is the industry standard; MetaData reflection API needed for SchemaRegistry. |
| Typer (Click wrapper) | Adds `typer` dependency for marginal UX gain; raw Click is sufficient. |
| `argparse` | Too verbose for multi-level subcommand hierarchies. |
| Raw SQL | Explicitly excluded by security requirement (SQL injection prevention). |

---

## 10. Non-Functional Requirements

| Concern | Requirement | Approach |
|---------|------------|----------|
| **Security** | No SQL injection | All queries via SQLAlchemy ORM; zero raw string interpolation. `text()` calls (if ever needed) must use `:param` bindings. |
| **Security** | Input sanitisation | Pydantic v2 models at every service entry point; reject unexpected fields with `model_config = ConfigDict(extra="forbid")`. |
| **Security** | Sensitive data | No passwords stored; `auth_id` is an opaque SSO reference. |
| **Concurrency** | Serialised writes | SQLite WAL mode + single Session-per-operation pattern. `NullPool` or `StaticPool` prevents cross-thread connection sharing. |
| **Reliability** | Transaction safety | All multi-step writes (member update + history) run inside a single `Session.begin()` context; rollback on any exception. |
| **Reliability** | Soft delete | `deleted_at` sentinel preserves history; physical rows are never deleted for audit. |
| **Reliability** | FK enforcement | `PRAGMA foreign_keys=ON` set on every connection via `engine.connect()` event hook. |
| **Performance** | Index strategy | Unique index on `members.email`; composite index on `(last_name, first_name)` for name search; index on `member_history.auth_id` for history lookup. |
| **Operability** | DB path override | `--db` CLI flag allows pointing at a test DB without code changes. |
| **Operability** | Schema discovery | `SchemaRegistry` enables ops scripts to introspect tables without ORM knowledge. |
| **Maintainability** | Extensibility | Future `assets` table can be added via Alembic migration + new ORM model; `SchemaRegistry` discovers it automatically; no changes to `session.py` or `main.py`. |

---

## 11. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| WAL file growth (crash or long read tx) | Low | Medium | Set `PRAGMA wal_autocheckpoint=1000`; monitor `data/app.db-wal` size. |
| Supervisor invariant bypass (direct DB edit) | Low | Medium | Document as operator-trust boundary; add `check constraints` comment in DDL for clarity. |
| Full-name uniqueness false positives (common Japanese surnames) | Medium | Low | `full_name` duplicate check is advisory warning, not hard reject — review requirement with stakeholders; may need `auth_id`-only uniqueness. |
| SQLite concurrent writers from multiple CLI processes | Low | High | Document as unsupported; single-writer pattern; add `timeout=30` to engine for brief serialisation. |
| Schema drift between models and DB after manual DDL edits | Low | High | Always use Alembic for schema changes; CI `alembic check` catches unapplied migrations. |
| Pydantic version mismatch | Low | Low | Pin `pydantic>=2.0` in `pyproject.toml`; Pydantic v1 API is incompatible. |

---

## 12. Alternatives Considered

### A. Event-sourced history instead of diff table
Record every state transition as a full snapshot. Rejected: `member_history` field-level diff is explicitly specified and simpler for departmental audit use.

### B. SQLAlchemy `versioned` extension (SQLAlchemy-Continuum)
Automatic history via ORM events. Rejected: adds an unvetted dependency; transparent diff column-by-column in `HistoryService` is 30 lines of clear code and matches the spec exactly.

### C. Separate write model / CQRS
Overkill for a CUI tool with departmental load. Single-model approach (ORM as both read and write model) is sufficient.

### D. Repository pattern over direct Session injection
Would hide SQLAlchemy behind an abstraction layer. Rejected: no multi-DB requirement; direct Session injection is simpler and easier to unit-test with SQLite in-memory.

---

## 13. Open Questions

| # | Question | Impact |
|---|----------|--------|
| Q1 | Is `full_name` duplicate check a hard error or a warning? Common Japanese surnames mean two staff may legitimately share a name. | Affects `MemberService.create()` logic. |
| Q2 | Should `supervisor_auth_id` be re-validated when a supervisor is soft-deleted? | Could leave orphaned non-admin members without a valid supervisor. May need a cascade-update policy. |
| Q3 | Is pagination for `list_active` required in the first iteration, or can we return all rows? | Affects CLI output UX and initial implementation scope. |
| Q4 | Should `changed_by` support a `"system"` literal for batch imports, or must it always be a valid `auth_id`? | Affects bootstrap / seed-data tooling. |
| Q5 | Are there additional indexes needed for future `assets` table queries, or is `SchemaRegistry` purely for introspection? | Affects whether `SchemaRegistry` needs a DDL-generation API. |
