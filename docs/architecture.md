# Architecture Design

> Personnel Management System — `asset-manager`
> Target: Japanese departmental use · Platform: Linux server (always-on)
> Initial date: 2026-03-27 · Asset Management extension: 2026-03-28

---

## 1. Overview

A CUI-only personnel management system for a Japanese department.
It manages members, organisational groups, and job positions, with full
audit history of field-level changes. The system is designed to grow:
a runtime schema registry lets new entity types be added without modifying
core infrastructure code.

**Asset Management Extension (v2):** adds the ability for operators to define
arbitrary asset categories as runtime-generated tables, assign assets to members,
and track field-level change history for every asset record — all within the
same SQLAlchemy/Click/Alembic stack, with no new frameworks.

---

## 2. Goals and Non-Goals

**Goals:**
- CRUD for `members`, `groups`, and `positions` via a terminal CLI.
- Soft-delete for members; hard-delete guarded by referential-integrity checks for groups/positions.
- Field-level diff history on every member update.
- Full SQL-injection safety through SQLAlchemy ORM/Core (no raw string SQL).
- Concurrency safety: SQLite WAL mode + SQLAlchemy serialised write path.
- Runtime schema introspection via a `SchemaRegistry` (dynamic table discovery).
- Business-rule validation (supervisor constraint, FK existence) enforced at the service layer.
- **[v2]** Operators can define new asset categories at runtime (no code change required).
- **[v2]** Each asset category becomes a dynamic SQLite table with a mandatory column schema.
- **[v2]** Assets are assigned to active members via FK; member soft-delete is blocked while active assets exist.
- **[v2]** Field-level diff history is tracked for every asset record in a single static `asset_history` table.
- **[v2]** All dynamic table DDL uses SQLAlchemy Core (`sqlalchemy.Table`, `Column`); no raw DDL strings.

**Non-Goals:**
- No web layer, no REST API, no CSRF mitigations (CUI only).
- No Docker / containerisation.
- No authentication / authorisation beyond recording `operator` in history.
- No full-text search engine integration.
- No async concurrency (SQLite + synchronous SQLAlchemy is sufficient).
- Dynamic asset tables are NOT managed by Alembic (they are runtime artefacts).
- Custom column addition to existing dynamic tables is out of scope for v2 (`schema_version` tracks intent only).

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
| 8 | Click is used for CLI; subcommand groups mirror service boundaries. |
| 9 | Alembic is used for schema migrations for all static tables. |
| 10 | **[v2]** Dynamic asset tables are created at runtime via SQLAlchemy Core `Table.create(engine)`. They are NOT represented in Alembic. |
| 11 | **[v2]** Dynamic table names must match `^[a-z][a-z0-9_]{0,54}$`. Enforced in the service layer before any DDL executes, preventing DDL injection. |
| 12 | **[v2]** Querying dynamic tables uses SQLAlchemy Core `select()` / `insert()` / `update()` against reflected `Table` objects — no raw SQL strings ever. |
| 13 | **[v2]** The `asset_id` stored in `asset_history` is the integer `id` PK of the row in the dynamic table. No FK constraint can be declared (the referenced table may not exist at model-load time); integrity is maintained by service-layer ordering. |
| 14 | **[v2]** `engine` is passed explicitly to service methods that need DDL or dynamic table access; it is always available in the CLI via `ctx.obj["engine"]`. |

---

## 4. System Architecture

### 4.1 Layer Diagram

```
╔═══════════════════════════════════════════════════════════════════════════╗
║                              CLI Layer                                    ║
║  ┌─────────────┐  ┌────────────┐  ┌───────────────┐  ┌───────────────┐  ║
║  │ member_cli  │  │ group_cli  │  │ position_cli  │  │  asset_cli    │  ║
║  │ (Click cmds)│  │(Click cmds)│  │ (Click cmds)  │  │ (Click cmds)  │  ║
║  └──────┬──────┘  └─────┬──────┘  └───────┬───────┘  └───────┬───────┘  ║
╚═════════╪═══════════════╪═════════════════╪══════════════════╪══════════╝
          │               │                 │                  │
╔═════════╪═══════════════╪═════════════════╪══════════════════╪══════════╗
║         │           Service Layer          │                  │          ║
║  ┌──────▼──────┐  ┌─────▼──────┐  ┌───────▼───────┐         │          ║
║  │MemberService│  │GroupService│  │PositionService│         │          ║
║  └──────┬──────┘  └─────┬──────┘  └───────┬───────┘         │          ║
║         │   ┌───────────┴───────────────┐  │         ┌───────▼────────┐ ║
║         └──►│       HistoryService      │◄─┘         │AssetMetadata   │ ║
║             └───────────────────────────┘            │Service         │ ║
║                                                      └───────┬────────┘ ║
║                                                      ┌───────▼────────┐ ║
║                                                      │  AssetService  │ ║
║                                                      └───────┬────────┘ ║
╚══════════════════════════════════════════════════════════════╪══════════╝
                                                               │
╔══════════════════════════════════════════════════════════════╪══════════╗
║                        Model / Core Layer                    │          ║
║  ┌──────────┐  ┌──────┐  ┌──────────┐  ┌────────────────┐  │          ║
║  │  Member  │  │Group │  │ Position │  │ MemberHistory  │  │          ║
║  └──────────┘  └──────┘  └──────────┘  └────────────────┘  │          ║
║  ┌─────────────────────┐  ┌──────────────────────────────┐  │          ║
║  │ AssetTableMetadata  │  │        AssetHistory          │◄─┘          ║
║  │  (ORM, static)      │  │        (ORM, static)         │             ║
║  └─────────────────────┘  └──────────────────────────────┘             ║
║  ┌──────────────────────────────────────────────────────────────────┐   ║
║  │  Dynamic Asset Tables (sqlalchemy.Table, runtime-created)        │   ║
║  │  e.g. "laptops", "vehicles", "office_equipment"                  │   ║
║  └──────────────────────────────────────────────────────────────────┘   ║
╚═══════════════════════════════════════════════════════════════════════════╝
          │
╔═════════╪═══════════════════════════════════════════╗
║         │             DB Layer                      ║
║  ┌──────▼─────────────────────────────────────┐    ║
║  │              db/session.py                 │    ║
║  │  Engine · SessionFactory · init_db()       │    ║
║  │  get_session() context manager             │    ║
║  └──────────────────┬─────────────────────────┘    ║
║                     │                              ║
║  ┌──────────────────▼─────────────────────────┐    ║
║  │         db/registry.py (SchemaRegistry)    │    ║
║  │  SQLAlchemy Inspector · runtime col lookup │    ║
║  └────────────────────────────────────────────┘    ║
╚═════════╪═════════════════════════════════════════╝
          │
┌─────────▼──────────┐
│  SQLite3 data/app.db│
│  WAL · FK enforced  │
└─────────────────────┘
```

### 4.2 Request Flow — Member Soft-Delete with Asset Guard

```
CLI: member delete --auth-id X --operator ADMIN
  │
  ▼
member_cli.delete_cmd()
  │  session = ctx.obj["session"], engine = ctx.obj["engine"]
  ▼
MemberService.soft_delete(session, auth_id, operator, engine)
  │  1. Load active Member (raises NotFoundError if absent)
  │  2. AssetMetadataService.has_any_active_asset(session, engine, auth_id)
  │       → for each row in asset_table_metadata:
  │           reflect table; SELECT id WHERE auth_id=? AND deleted_at IS NULL LIMIT 1
  │           stop on first hit
  │  3. If any active asset found →
  │       raise ReferenceError("Deletion denied: Active assets still assigned to user.")
  │  4. member.deleted_at = _utcnow()
  │  5. HistoryService.record_change(..., "deleted_at", ...)
  │  6. session.commit()
  ▼
SQLite WAL (serialised write)
```

### 4.3 Request Flow — Create Asset Table

```
CLI: asset create-table --name laptops --description "Laptop inventory" --operator ADMIN
  │
  ▼
asset_cli.create_table_cmd()
  │  session = ctx.obj["session"], engine = ctx.obj["engine"]
  ▼
AssetMetadataService.create_asset_table(session, engine,
    table_name="laptops", description="...", operator="ADMIN")
  │  1. _validate_table_name("laptops")             → ValidationError on mismatch
  │  2. Query asset_table_metadata WHERE table_name="laptops"  → DuplicateError if exists
  │  3. SchemaRegistry(engine).table_exists("laptops")         → DuplicateError if in DB
  │  4. Build sqlalchemy.Table("laptops", MetaData(), Column(...), ...)
  │  5. table.create(engine, checkfirst=False)
  │  6. session.add(AssetTableMetadata(table_name="laptops", ...))
  │  7. session.flush()
  ▼
SQLite: "laptops" table DDL committed + asset_table_metadata row in same tx
```

### 4.4 Request Flow — Add Asset Record

```
CLI: asset add --table laptops --asset-name "ThinkPad X1" --auth-id user01
               --storage-location "Room 3" --operator ADMIN
  │
  ▼
asset_cli.add_cmd()
  ▼
AssetService.add(session, engine, "laptops", "ThinkPad X1",
                 auth_id="user01", storage_location="Room 3", operator="ADMIN")
  │  1. Verify "laptops" in asset_table_metadata           → NotFoundError
  │  2. Verify member auth_id="user01" is active           → NotFoundError
  │  3. meta = MetaData(); meta.reflect(engine, only=["laptops"])
  │  4. tbl = meta.tables["laptops"]
  │  5. stmt = insert(tbl).values(asset_name=..., auth_id=..., ...)
  │  6. result = session.execute(stmt)
  │  7. asset_id = result.inserted_primary_key[0]
  │  8. session.add(AssetHistory(table_name="laptops", asset_id=asset_id,
  │         field_name="asset_name", old_value=None, new_value="ThinkPad X1", ...))
  │     ... repeated for each non-null field written
  │  9. session.flush()
  ▼
SQLite: row in "laptops" + rows in asset_history (single transaction)
```

---

## 5. Module Breakdown

| Module | File | Status | Responsibility |
|--------|------|--------|----------------|
| DB session | `src/db/session.py` | existing | Engine creation, session factory, WAL init, `init_db()`, `get_session()` |
| Schema registry | `src/db/registry.py` | existing | Runtime table/column introspection via SQLAlchemy `Inspector` |
| Base model | `src/models/base.py` | existing | `DeclarativeBase`, shared `TimestampMixin`, `_utcnow()` |
| Member model | `src/models/member.py` | existing | `Member` ORM class + supervisor self-ref + soft-delete |
| Group model | `src/models/group.py` | existing | `Group` ORM class |
| Position model | `src/models/position.py` | existing | `Position` ORM class |
| History model | `src/models/member_history.py` | existing | `MemberHistory` ORM class |
| Asset metadata model | `src/models/asset_table_metadata.py` | **new** | `AssetTableMetadata` ORM class — registry of dynamic tables |
| Asset history model | `src/models/asset_history.py` | **new** | `AssetHistory` ORM class — cross-table field-level diffs |
| Models package | `src/models/__init__.py` | **modify** | Add re-exports for the two new ORM models |
| Member service | `src/services/member_service.py` | **modify** | Add `engine` param to `soft_delete()`; insert asset guard |
| Group service | `src/services/group_service.py` | existing | Group CRUD, referential-integrity guard on delete |
| Position service | `src/services/position_service.py` | existing | Position CRUD, referential-integrity guard on delete |
| History service | `src/services/history_service.py` | existing | Write & query `member_history` diff records |
| Asset metadata service | `src/services/asset_metadata_service.py` | **new** | Create/list/inspect dynamic tables; scan all tables for member assets |
| Asset service | `src/services/asset_service.py` | **new** | CRUD for records in dynamic tables; write `asset_history` diffs |
| Member CLI | `src/cli/member_cli.py` | **modify** | Pass `engine` from `ctx.obj` to `soft_delete()` |
| Group CLI | `src/cli/group_cli.py` | existing | Click command group `group` |
| Position CLI | `src/cli/position_cli.py` | existing | Click command group `position` |
| Asset CLI | `src/cli/asset_cli.py` | **new** | Click command group `asset` with 6 subcommands |
| Entry point | `main.py` | **modify** | Import and register `asset_cli` |
| New migration | `alembic/versions/<rev>_asset_tables.py` | **new** | Adds `asset_table_metadata` and `asset_history` static tables |

---

## 6. Directory Structure

```
asset-manager/
├── main.py                              # MODIFIED: register asset_cli
├── pyproject.toml
├── alembic.ini
├── README.md
│
├── alembic/
│   ├── env.py
│   └── versions/
│       ├── 428b495b88ea_initial_schema.py      # existing
│       └── <rev>_asset_tables.py               # NEW
│
├── data/                                # gitignored
│   └── app.db
│
├── docs/
│   └── architecture.md
│
└── src/
    ├── __init__.py
    ├── db/
    │   ├── __init__.py
    │   ├── session.py                   # unchanged
    │   └── registry.py                  # unchanged
    │
    ├── models/
    │   ├── __init__.py                  # MODIFIED: add 2 new exports
    │   ├── base.py                      # unchanged
    │   ├── member.py                    # unchanged
    │   ├── group.py                     # unchanged
    │   ├── position.py                  # unchanged
    │   ├── member_history.py            # unchanged
    │   ├── asset_table_metadata.py      # NEW
    │   └── asset_history.py             # NEW
    │
    ├── services/
    │   ├── __init__.py
    │   ├── exceptions.py                # unchanged
    │   ├── member_service.py            # MODIFIED: soft_delete asset guard
    │   ├── group_service.py             # unchanged
    │   ├── position_service.py          # unchanged
    │   ├── history_service.py           # unchanged
    │   ├── asset_metadata_service.py    # NEW
    │   └── asset_service.py             # NEW
    │
    └── cli/
        ├── __init__.py
        ├── member_cli.py                # MODIFIED: pass engine to soft_delete
        ├── group_cli.py                 # unchanged
        ├── position_cli.py              # unchanged
        └── asset_cli.py                 # NEW
```

---

## 7. Data Models

### 7.1 Extended ER Diagram

```mermaid
erDiagram
    groups {
        INTEGER id       PK "autoincrement"
        TEXT    name     UK "NOT NULL"
    }

    positions {
        INTEGER id       PK "autoincrement"
        TEXT    name     UK "NOT NULL"
        BOOLEAN is_admin    "NOT NULL"
    }

    members {
        TEXT     auth_id            PK
        TEXT     last_name             "NOT NULL"
        TEXT     first_name            "NOT NULL"
        TEXT     email              UK "NOT NULL"
        INTEGER  group_id           FK "groups.id RESTRICT"
        INTEGER  position_id        FK "positions.id RESTRICT"
        TEXT     supervisor_auth_id FK "members.auth_id SET NULL"
        DATETIME created_at            "NOT NULL tz-aware"
        DATETIME updated_at            "NOT NULL tz-aware"
        DATETIME deleted_at            "nullable"
    }

    member_history {
        INTEGER  id         PK "autoincrement"
        TEXT     auth_id    FK "members.auth_id CASCADE"
        TEXT     field_name    "NOT NULL"
        TEXT     old_value     "nullable"
        TEXT     new_value     "nullable"
        DATETIME changed_at   "NOT NULL tz-aware"
        TEXT     changed_by   "NOT NULL"
    }

    asset_table_metadata {
        INTEGER  id             PK "autoincrement"
        TEXT     table_name     UK "NOT NULL max-256"
        TEXT     description       "nullable max-1024"
        INTEGER  schema_version    "NOT NULL default 1"
        DATETIME created_at        "NOT NULL tz-aware"
    }

    asset_history {
        INTEGER  id          PK "autoincrement"
        TEXT     table_name     "NOT NULL"
        INTEGER  asset_id       "NOT NULL"
        TEXT     field_name     "NOT NULL"
        TEXT     old_value      "nullable"
        TEXT     new_value      "nullable"
        DATETIME operated_at    "NOT NULL tz-aware"
        TEXT     operator       "NOT NULL"
    }

    dynamic_asset_table {
        INTEGER  id               PK "autoincrement"
        TEXT     asset_name          "NOT NULL max-256"
        TEXT     auth_id          FK "members.auth_id RESTRICT"
        TEXT     storage_location    "nullable max-512"
        DATETIME created_at          "NOT NULL tz-aware"
        DATETIME updated_at          "NOT NULL tz-aware"
        DATETIME deleted_at          "nullable"
    }

    groups    ||--o{ members             : "group_id"
    positions ||--o{ members             : "position_id"
    members   |o--o{ members             : "supervisor_auth_id self-ref"
    members   ||--o{ member_history      : "auth_id"
    members   ||--o{ dynamic_asset_table : "auth_id RESTRICT"
    asset_table_metadata ||--o{ dynamic_asset_table : "logical (no DDL FK)"
```

### 7.2 Static Table: `asset_table_metadata`

Managed by Alembic. One row per registered asset category.

| Column | SQLAlchemy Type | Constraints | Notes |
|--------|----------------|-------------|-------|
| `id` | `Integer` | PK, autoincrement | |
| `table_name` | `String(256)` | UNIQUE, NOT NULL | Must match `^[a-z][a-z0-9_]{0,54}$` |
| `description` | `String(1024)` | nullable | Human-readable purpose |
| `schema_version` | `Integer` | NOT NULL, default=1 | Incremented when columns are added in a future version |
| `created_at` | `DateTime(timezone=True)` | NOT NULL, default=`_utcnow` | No `updated_at` — rows are append-only |

Index: implicit UNIQUE on `table_name` + explicit `ix_asset_table_metadata_table_name`.

### 7.3 Static Table: `asset_history`

Managed by Alembic. Field-level diffs for all asset records across all dynamic tables.

| Column | SQLAlchemy Type | Constraints | Notes |
|--------|----------------|-------------|-------|
| `id` | `Integer` | PK, autoincrement | |
| `table_name` | `String(256)` | NOT NULL | Dynamic table name — no FK (dynamic target) |
| `asset_id` | `Integer` | NOT NULL | `id` PK of the row in the dynamic table |
| `field_name` | `String(128)` | NOT NULL | Column name that changed |
| `old_value` | `String(1024)` | nullable | String-coerced prior value; `None` on creation |
| `new_value` | `String(1024)` | nullable | String-coerced new value; `None` on deletion |
| `operated_at` | `DateTime(timezone=True)` | NOT NULL, default=`_utcnow` | |
| `operator` | `String(128)` | NOT NULL | Operator `auth_id` or `"system"` |

Index: composite `ix_asset_history_table_asset` on `(table_name, asset_id)`.

### 7.4 Dynamic Asset Tables (runtime-created, NOT in Alembic)

Every table materialised by `create_asset_table()` has these mandatory columns.
The schema mirrors the `TimestampMixin` plus soft-delete pattern from `Member`.

| Column | SQLAlchemy Core Type | Constraints | Notes |
|--------|---------------------|-------------|-------|
| `id` | `Integer` | PK, autoincrement | |
| `asset_name` | `String(256)` | NOT NULL | Display name |
| `auth_id` | `String(128)` | FK → `members.auth_id` RESTRICT, NOT NULL | Assigned member |
| `storage_location` | `String(512)` | nullable | Physical or logical location |
| `created_at` | `DateTime(timezone=True)` | NOT NULL, default=`_utcnow` | |
| `updated_at` | `DateTime(timezone=True)` | NOT NULL, default=`_utcnow`, onupdate | |
| `deleted_at` | `DateTime(timezone=True)` | nullable | Soft-delete sentinel |

### 7.5 Existing Tables (unchanged)

#### `groups`
| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PK, autoincrement |
| `name` | TEXT(256) | UNIQUE, NOT NULL |

#### `positions`
| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PK, autoincrement |
| `name` | TEXT(256) | UNIQUE, NOT NULL |
| `is_admin` | BOOLEAN | NOT NULL |

#### `members`
| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `auth_id` | TEXT(128) | PK | External SSO ID |
| `last_name` | TEXT(128) | NOT NULL | |
| `first_name` | TEXT(128) | NOT NULL | |
| `email` | TEXT(256) | UNIQUE, NOT NULL | |
| `group_id` | INTEGER | FK → groups.id RESTRICT, NOT NULL | |
| `position_id` | INTEGER | FK → positions.id RESTRICT, NOT NULL | |
| `supervisor_auth_id` | TEXT(128) | FK → members.auth_id SET NULL, nullable | NULL iff position.is_admin=True |
| `created_at` | DATETIME(tz) | NOT NULL, default=`_utcnow` | |
| `updated_at` | DATETIME(tz) | NOT NULL, onupdate=`_utcnow` | |
| `deleted_at` | DATETIME(tz) | nullable | Soft-delete sentinel |

#### `member_history`
| Column | Type | Constraints |
|--------|------|-------------|
| `id` | INTEGER | PK, autoincrement |
| `auth_id` | TEXT(128) | FK → members.auth_id CASCADE, NOT NULL |
| `field_name` | TEXT(128) | NOT NULL |
| `old_value` | TEXT(1024) | nullable |
| `new_value` | TEXT(1024) | nullable |
| `changed_at` | DATETIME(tz) | NOT NULL |
| `changed_by` | TEXT(128) | NOT NULL |

### 7.6 Supervisor Invariant (unchanged)

```
IF   position.is_admin = True   →  members.supervisor_auth_id MUST be NULL
IF   position.is_admin = False  →  members.supervisor_auth_id MUST NOT be NULL
```

Enforced inside `MemberService.create()` and `MemberService.update()`.

---

## 8. API and Interface Contracts

### 8.1 New ORM Model: `AssetTableMetadata`

**File:** `src/models/asset_table_metadata.py`

```python
from datetime import datetime
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from src.models.base import Base, _utcnow

class AssetTableMetadata(Base):
    __tablename__ = "asset_table_metadata"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    # No updated_at — rows are append-only; schema_version is the change signal
```

### 8.2 New ORM Model: `AssetHistory`

**File:** `src/models/asset_history.py`

```python
from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from src.models.base import Base, _utcnow

class AssetHistory(Base):
    __tablename__ = "asset_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(256), nullable=False)
    asset_id: Mapped[int] = mapped_column(Integer, nullable=False)
    field_name: Mapped[str] = mapped_column(String(128), nullable=False)
    old_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    new_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    operated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    operator: Mapped[str] = mapped_column(String(128), nullable=False)

    __table_args__ = (
        Index("ix_asset_history_table_asset", "table_name", "asset_id"),
    )
```

### 8.3 `src/models/__init__.py` (modified)

Add two imports to exactly mirror how `MemberHistory` is already re-exported:

```python
from src.models.asset_table_metadata import AssetTableMetadata   # NEW
from src.models.asset_history import AssetHistory                 # NEW

__all__ = [
    "Base", "TimestampMixin",
    "Group", "Member", "MemberHistory", "Position",
    "AssetTableMetadata", "AssetHistory",                         # NEW
]
```

### 8.4 New Service: `AssetMetadataService`

**File:** `src/services/asset_metadata_service.py`

All methods are `@staticmethod`, consistent with existing service pattern.

```python
import re
from typing import Any
from sqlalchemy import MetaData, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from src.models.asset_table_metadata import AssetTableMetadata
from src.services.exceptions import DuplicateError, NotFoundError, ValidationError

TABLE_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,54}$")

class AssetMetadataService:

    @staticmethod
    def _validate_table_name(table_name: str) -> None:
        """Raise ValidationError if table_name does not match the safe pattern."""
        if not TABLE_NAME_PATTERN.fullmatch(table_name):
            raise ValidationError(
                f"Invalid table name '{table_name}'. "
                "Must match ^[a-z][a-z0-9_]{{0,54}}$."
            )

    @staticmethod
    def create_asset_table(
        session: Session,
        engine: Engine,
        table_name: str,
        description: str | None,
        operator: str,
    ) -> AssetTableMetadata:
        """
        Validate name, create the DB table, register in asset_table_metadata.

        Raises ValidationError  — table_name fails pattern check.
        Raises DuplicateError   — name already in asset_table_metadata or in DB.
        Does NOT commit (caller owns the transaction via get_session()).
        """

    @staticmethod
    def list_tables(session: Session) -> list[AssetTableMetadata]:
        """Return all registered asset tables ordered by table_name ASC."""

    @staticmethod
    def get_table_metadata(session: Session, table_name: str) -> AssetTableMetadata:
        """Return the metadata row. Raises NotFoundError if absent."""

    @staticmethod
    def get_all_active_assets_for_member(
        session: Session,
        engine: Engine,
        auth_id: str,
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Scan every registered asset table for active records (deleted_at IS NULL)
        assigned to auth_id. Returns {table_name: [row_as_dict, ...]} for tables
        with at least one match. Returns {} if no active assets found.

        Implementation:
            for each AssetTableMetadata row:
                meta = MetaData()
                meta.reflect(bind=engine, only=[row.table_name])
                tbl = meta.tables[row.table_name]
                stmt = select(tbl).where(
                    tbl.c.auth_id == auth_id,
                    tbl.c.deleted_at.is_(None),
                )
                rows = session.execute(stmt).mappings().all()
                if rows: result[row.table_name] = [dict(r) for r in rows]
        """

    @staticmethod
    def has_any_active_asset(
        session: Session,
        engine: Engine,
        auth_id: str,
    ) -> bool:
        """
        Return True as soon as ONE active asset is found for auth_id (short-circuit).
        Uses LIMIT 1 per table query. Used exclusively by MemberService.soft_delete().
        """
```

### 8.5 New Service: `AssetService`

**File:** `src/services/asset_service.py`

```python
from typing import Any
from sqlalchemy import MetaData, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from src.models.asset_history import AssetHistory
from src.models.base import _utcnow
from src.services.exceptions import NotFoundError, ValidationError

class AssetService:

    @staticmethod
    def _reflect_table(engine: Engine, table_name: str):
        """
        Reflect a single dynamic table. Raises NotFoundError if the table
        does not exist in the DB (guards against DDL/metadata desync).
        Returns the sqlalchemy.Table object.
        """
        meta = MetaData()
        meta.reflect(bind=engine, only=[table_name])
        if table_name not in meta.tables:
            raise NotFoundError(
                f"Table '{table_name}' does not exist in the database."
            )
        return meta.tables[table_name]

    @staticmethod
    def _record_history(
        session: Session,
        table_name: str,
        asset_id: int,
        field_name: str,
        old_value: Any,
        new_value: Any,
        operator: str,
    ) -> None:
        """Insert one AssetHistory row. Caller owns the transaction."""
        session.add(AssetHistory(
            table_name=table_name,
            asset_id=asset_id,
            field_name=field_name,
            old_value=str(old_value) if old_value is not None else None,
            new_value=str(new_value) if new_value is not None else None,
            operated_at=_utcnow(),
            operator=operator,
        ))

    @staticmethod
    def add(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_name: str,
        auth_id: str,
        storage_location: str | None,
        operator: str,
        **extra_fields: Any,
    ) -> dict[str, Any]:
        """
        Insert a new asset record into the named dynamic table.

        Steps:
        1. Verify table_name in asset_table_metadata (NotFoundError).
        2. Verify member auth_id is active via MemberService._get_active() (NotFoundError).
        3. Reflect the dynamic table.
        4. Execute Core insert() with mandatory columns + extra_fields.
        5. Capture inserted_primary_key[0] as asset_id.
        6. Record AssetHistory for each written field (old_value=None).
        7. Re-SELECT the row by id; return as dict.

        Does NOT commit.
        """

    @staticmethod
    def update(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_id: int,
        operator: str,
        **fields: Any,
    ) -> dict[str, Any]:
        """
        Update one or more fields on an active asset record.

        Steps:
        1. Verify table registered (NotFoundError).
        2. Reflect table; SELECT current row WHERE id=asset_id AND deleted_at IS NULL
           (NotFoundError if absent or soft-deleted).
        3. Compute diff: {field: (old, new)} for fields that actually changed.
        4. Execute Core update() with changed fields + updated_at=_utcnow().
        5. Record AssetHistory for each changed field.
        6. Return updated row as dict.

        Does NOT commit.
        Raises NotFoundError if asset_id not found or already soft-deleted.
        """

    @staticmethod
    def soft_delete(
        session: Session,
        engine: Engine,
        table_name: str,
        asset_id: int,
        operator: str,
    ) -> None:
        """
        Set deleted_at = _utcnow() on the asset record.

        Steps:
        1. Verify table registered (NotFoundError).
        2. Reflect table; verify row exists and deleted_at IS NULL (NotFoundError).
        3. Execute Core update() setting deleted_at.
        4. Record AssetHistory(field_name="deleted_at", old_value=None, new_value=<ts>).

        Does NOT commit.
        """

    @staticmethod
    def list_assets(
        session: Session,
        engine: Engine,
        table_name: str,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Return all rows in the named dynamic table.
        When include_deleted=False, adds WHERE deleted_at IS NULL.
        Results ordered by id ASC. Returns list of row dicts.
        Raises NotFoundError if table not registered.
        """

    @staticmethod
    def get_asset_history(
        session: Session,
        table_name: str,
        asset_id: int,
    ) -> list[AssetHistory]:
        """
        Return all AssetHistory records for (table_name, asset_id),
        ordered by operated_at DESC.
        """
```

### 8.6 Modified Service: `MemberService.soft_delete()`

**File:** `src/services/member_service.py`

**Exact change:** Add `engine: Engine` parameter. Perform the asset guard check before writing `deleted_at`.

```python
# BEFORE (current):
@staticmethod
def soft_delete(session: Session, auth_id: str, operator: str) -> None:
    member = MemberService._get_active(session, auth_id)
    member.deleted_at = _utcnow()
    HistoryService.record_change(
        session, auth_id, "deleted_at", None, str(member.deleted_at), operator
    )

# AFTER (modified — only this method changes):
@staticmethod
def soft_delete(
    session: Session, auth_id: str, operator: str, engine: Engine
) -> None:
    from src.services.asset_metadata_service import AssetMetadataService  # lazy import

    member = MemberService._get_active(session, auth_id)

    if AssetMetadataService.has_any_active_asset(session, engine, auth_id):
        raise ReferenceError(
            "Deletion denied: Active assets still assigned to user."
        )

    member.deleted_at = _utcnow()
    HistoryService.record_change(
        session, auth_id, "deleted_at", None, str(member.deleted_at), operator
    )
```

The lazy import inside the method body avoids a potential circular-import chain
(`asset_metadata_service` → `models` → no cycle, but keeping the import local
is consistent with the existing pattern in `MemberService.create()` where
`GroupService` and `PositionService` are imported lazily).

`ReferenceError` is already present in `src/services/exceptions.py` — no
changes to the exceptions module.

### 8.7 Modified CLI: `member_cli.py`

**File:** `src/cli/member_cli.py`

**Exact change:** One line in the `delete` command handler.

```python
# In the delete command handler, currently:
MemberService.soft_delete(session, auth_id=auth_id, operator=operator)

# Changed to:
engine = ctx.obj["engine"]   # already present in ctx.obj from main.py
MemberService.soft_delete(session, auth_id=auth_id, operator=operator, engine=engine)
```

No other changes to this file.

### 8.8 New CLI: `asset_cli.py`

**File:** `src/cli/asset_cli.py`

All commands follow the existing pattern:
1. Extract `session = ctx.obj["session"]` and `engine = ctx.obj["engine"]`.
2. Call service method.
3. Catch `AssetManagerError` → `click.echo(..., err=True)` + `ctx.exit(1)`.

```python
@click.group("asset")
def asset_cli() -> None:
    """Manage asset categories and records."""


@asset_cli.command("create-table")
@click.option("--name", "table_name", required=True,
              help="Table name (lowercase letters, digits, underscores).")
@click.option("--description", default=None, help="Human-readable description.")
@click.option("--operator", required=True, help="Operator auth ID.")
@click.pass_context
def create_table_cmd(ctx, table_name, description, operator): ...


@asset_cli.command("add")
@click.option("--table", "table_name", required=True)
@click.option("--asset-name", required=True)
@click.option("--auth-id", required=True)
@click.option("--storage-location", default=None)
@click.option("--operator", required=True)
@click.pass_context
def add_cmd(ctx, table_name, asset_name, auth_id, storage_location, operator): ...


@asset_cli.command("update")
@click.option("--table", "table_name", required=True)
@click.option("--asset-id", type=int, required=True)
@click.option("--asset-name", default=None)
@click.option("--storage-location", default=None)
@click.option("--operator", required=True)
@click.pass_context
def update_cmd(ctx, table_name, asset_id, asset_name, storage_location, operator): ...


@asset_cli.command("delete")
@click.option("--table", "table_name", required=True)
@click.option("--asset-id", type=int, required=True)
@click.option("--operator", required=True)
@click.pass_context
def delete_cmd(ctx, table_name, asset_id, operator): ...


@asset_cli.command("list")
@click.option("--table", "table_name", required=True)
@click.option("--include-deleted", is_flag=True, default=False)
@click.pass_context
def list_cmd(ctx, table_name, include_deleted): ...


@asset_cli.command("history")
@click.option("--table", "table_name", required=True)
@click.option("--asset-id", type=int, required=True)
@click.pass_context
def history_cmd(ctx, table_name, asset_id): ...
```

### 8.9 Modified Entry Point: `main.py`

**Exact change:** Two lines added:

```python
from src.cli.asset_cli import asset_cli   # NEW import
# ...existing group imports...

cli.add_command(asset_cli)               # NEW registration
```

### 8.10 New Alembic Migration: `<rev>_asset_tables.py`

The migration manages only the two static tables. Dynamic asset tables are
never mentioned in any migration.

```python
def upgrade() -> None:
    op.create_table(
        "asset_table_metadata",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("table_name", sa.String(256), unique=True, nullable=False),
        sa.Column("description", sa.String(1024), nullable=True),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_asset_table_metadata_table_name",
        "asset_table_metadata", ["table_name"]
    )

    op.create_table(
        "asset_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("table_name", sa.String(256), nullable=False),
        sa.Column("asset_id", sa.Integer(), nullable=False),
        sa.Column("field_name", sa.String(128), nullable=False),
        sa.Column("old_value", sa.String(1024), nullable=True),
        sa.Column("new_value", sa.String(1024), nullable=True),
        sa.Column("operated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operator", sa.String(128), nullable=False),
    )
    op.create_index(
        "ix_asset_history_table_asset",
        "asset_history", ["table_name", "asset_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_asset_history_table_asset", "asset_history")
    op.drop_table("asset_history")
    op.drop_index("ix_asset_table_metadata_table_name", "asset_table_metadata")
    op.drop_table("asset_table_metadata")
```

---

## 9. Dynamic Table Generation — Design Detail

### 9.1 DDL Injection Prevention

Table names pass through `AssetMetadataService._validate_table_name()` before
any DDL or query. The regex `^[a-z][a-z0-9_]{0,54}$` ensures:

- First character is lowercase alpha (prevents numeric-prefix tables, which are SQL-invalid).
- Remaining chars are lowercase alphanumeric or underscore (no quotes, dashes, spaces, semicolons).
- Maximum 55 chars (well within SQLite limits).
- The name is passed to `sqlalchemy.Table(name, ...)` as a Python string argument,
  not interpolated into a raw SQL string — so even without the regex there would be
  no SQL injection surface. The regex adds defense-in-depth and prevents confusing
  table names from entering the registry.

### 9.2 Table Construction and Creation

```python
from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, MetaData, String, Table
)

def _build_dynamic_table(table_name: str, meta: MetaData) -> Table:
    """Construct the Core Table object for a new asset category."""
    return Table(
        table_name, meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("asset_name", String(256), nullable=False),
        Column("auth_id", String(128),
               ForeignKey("members.auth_id", ondelete="RESTRICT"), nullable=False),
        Column("storage_location", String(512), nullable=True),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("updated_at", DateTime(timezone=True), nullable=False),
        Column("deleted_at", DateTime(timezone=True), nullable=True),
    )
```

`table.create(engine, checkfirst=False)` is called after the service has already
confirmed the table does not exist. The `MetaData()` instance used for creation
is a **fresh, isolated** object — it is never the same `Base.metadata` used by
ORM models. This prevents the ORM mapper from seeing dynamic tables as static models.

> **SQLite DDL and transactions:** SQLite auto-commits DDL statements; they cannot
> be rolled back. Consequently, if `table.create()` succeeds but the subsequent
> `asset_table_metadata` INSERT fails and the session rolls back, the physical table
> will remain in SQLite with no registry entry. `create_asset_table` guards against
> this by checking `SchemaRegistry.table_exists()` at the start — a re-run will
> detect the orphan and raise `DuplicateError` rather than silently creating a
> second row. Operators can manually drop the orphan table if needed.

### 9.3 Dynamic Table Query Access (Reflection Pattern)

After creation, dynamic tables are always accessed via one-time reflection:

```python
meta = MetaData()
meta.reflect(bind=engine, only=[table_name])
tbl = meta.tables[table_name]  # sqlalchemy.Table object

# Read (Core select — no raw SQL)
stmt = (
    select(tbl)
    .where(tbl.c.deleted_at.is_(None))
    .order_by(tbl.c.id)
)
rows = session.execute(stmt).mappings().all()
result = [dict(row) for row in rows]

# Write (Core insert — no raw SQL)
stmt = insert(tbl).values(
    asset_name=asset_name,
    auth_id=auth_id,
    storage_location=storage_location,
    created_at=_utcnow(),
    updated_at=_utcnow(),
)
result = session.execute(stmt)
asset_id = result.inserted_primary_key[0]

# Update (Core update — no raw SQL)
stmt = (
    update(tbl)
    .where(tbl.c.id == asset_id)
    .values(asset_name=new_name, updated_at=_utcnow())
)
session.execute(stmt)
```

A fresh `MetaData()` per service call avoids caching stale column lists if the
table structure ever evolves. The cost is one `PRAGMA table_info` call per
reflected table — negligible on SQLite at departmental scale.

### 9.4 Why Not Dynamic ORM Classes

An alternative approach is generating ORM model classes at runtime:

```python
DynModel = type("DynModel", (Base,), {"__tablename__": table_name, ...})
```

This is rejected because:
- SQLAlchemy's mapper registry raises `InvalidRequestError` when the same
  `__tablename__` is mapped more than once (e.g., if a second CLI command
  attempts to reflect the same table).
- Dynamic ORM classes require calling `configure_mappers()` at runtime, which is
  not thread-safe and serialises all subsequent mapper lookups globally.
- SQLAlchemy Core `select()` / `insert()` / `update()` on reflected `Table`
  objects is equally expressive, fully parameterised, and far simpler for this
  use case where the column set is known but the table name is not.

---

## 10. Non-Functional Requirements

| Concern | Requirement | Approach |
|---------|------------|----------|
| **Security** | No SQL injection | All queries via SQLAlchemy ORM or Core. Zero raw string interpolation. Dynamic table names validated by regex before any DDL. |
| **Security** | DDL injection prevention | `TABLE_NAME_PATTERN` regex in `AssetMetadataService` blocks any table name that contains SQL metacharacters. |
| **Security** | FK enforcement on assets | `auth_id` FK to `members` declared with `RESTRICT` in dynamic table DDL; SQLite enforces via `PRAGMA foreign_keys=ON`. |
| **Concurrency** | Serialised writes | SQLite WAL mode + single `get_session()` per command. |
| **Reliability** | Transaction safety | All multi-step writes (insert asset + history rows) execute inside a single `get_session()` context; rollback on any exception. |
| **Reliability** | Soft delete on assets | `deleted_at` sentinel on dynamic tables; physical rows are never deleted. |
| **Reliability** | Member-delete guard | `has_any_active_asset()` is called before any `deleted_at` write in `MemberService.soft_delete()`. |
| **Performance** | Reflection cost | `MetaData.reflect(only=[table_name])` limits reflection to one table per call. One `PRAGMA table_info` per table per service call. Acceptable at departmental scale. |
| **Performance** | Asset scan on member delete | `has_any_active_asset()` uses `LIMIT 1` per table — stops at first match. |
| **Operability** | CLI help | Each `asset` subcommand exposes `--help` via Click defaults. |
| **Maintainability** | Pattern consistency | New services are `@staticmethod` classes; session/engine as first parameters; `AssetManagerError` exceptions only. |

---

## 11. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| WAL file growth | Low | Medium | `PRAGMA wal_autocheckpoint=1000`; monitor `data/app.db-wal`. |
| Supervisor invariant bypass via direct DB edit | Low | Medium | Document as operator-trust boundary (pre-existing risk). |
| Dynamic table orphaned after DDL success + ORM rollback | Low | Medium | `create_asset_table()` checks `SchemaRegistry.table_exists()` at the start; a re-run raises `DuplicateError`. Operator can drop orphan manually. |
| `asset_history.asset_id` referencing a row in a future-dropped dynamic table | Low | Low | No `drop-table` CLI exists in v2; deferred risk for v3. |
| `has_any_active_asset()` O(N tables) scan slows member delete | Low | Low | Departmental scale implies < 50 asset tables; each is a single LIMIT 1 query. |
| SQLite concurrent writers from multiple CLI processes | Low | High | Document as unsupported; add `connect_args={"timeout": 30}` to engine. |
| Schema drift between static ORM models and DB after manual DDL | Low | High | Always use Alembic for static tables; run `alembic check` in CI. |
| Reserved SQLite keyword used as a table name (e.g. `group`) | Low | Low | The regex `^[a-z][a-z0-9_]{0,54}$` does not prevent reserved words. Add a denylist of SQLite reserved words to `_validate_table_name()` as a hardening step. |

---

## 12. Alternatives Considered

### A. Single `asset_records` table with a `category` discriminator column
All asset records in one static table with a `category` string column.
Rejected: loses column-level type safety per category; makes per-category schema
evolution impossible; one table grows unboundedly.

### B. JSON blob for custom asset attributes
Arbitrary extra fields stored as a JSON column in a static table.
Rejected: SQLite JSON support requires `json_extract()` raw SQL for field-level
queries; loses static type checking and column-level indexing entirely.

### C. Alembic-managed migration per asset category
Each `create-table` invocation generates and runs an Alembic migration script.
Rejected: Alembic migration scripts are code artefacts committed to source
control — not operator-driven runtime data. Generating migration scripts at
runtime couples a deployment process with a data-entry process and requires
write access to the source tree at runtime.

### D. Dynamic ORM classes via `type()`
Runtime `type("Model", (Base,), {...})` to create mapper-registered classes.
Rejected: mapper-registry conflicts; non-thread-safe `configure_mappers()` calls.
See §9.4 for full analysis.

### E. Separate `AssetHistoryService` parallel to `HistoryService`
A dedicated service class for writing `asset_history` rows.
Rejected: `AssetHistory` writes are tightly coupled to `AssetService` operations.
A separate service layer adds indirection with no meaningful abstraction gain.
Direct `session.add(AssetHistory(...))` inside `AssetService` is clear and—
consistent with how `MemberHistory` writes are done directly inside `MemberService`.

### F. Short-circuit check via `ReferenceError` from RESTRICT FK violation
Instead of `has_any_active_asset()`, just let SQLite raise an FK constraint error
when `member.deleted_at` is written while a dynamic table row still references
the `auth_id`.
Rejected: SQLite FK constraints only fire on the `members.auth_id` PK — but
`deleted_at` is a nullable column write, not a DELETE. The FK guards against
`DELETE FROM members`, not against setting `deleted_at`. The active-asset check
must be explicit at the service layer.

---

## 13. Open Questions

| # | Question | Impact |
|---|----------|--------|
| Q1 | Is `full_name` duplicate check for members a hard error or a warning? Common Japanese surnames mean two staff may legitimately share a name. | Affects `MemberService.create()` (pre-existing). |
| Q2 | Should `supervisor_auth_id` be re-validated when a supervisor is soft-deleted? | Potential orphaned non-admin members without a valid supervisor (pre-existing). |
| Q3 | Should `asset create-table` record an audit entry beyond the `asset_table_metadata.created_at` timestamp? The `operator` who created the category is not stored in v2. | Compliance requirement may drive adding `created_by` column to `asset_table_metadata`. |
| Q4 | Is `operator` in `asset_history` always a valid `auth_id`, or may it be the literal `"system"` for batch imports? | Affects data-import tooling design. |
| Q5 | Should a `drop-table` command exist? If so, what happens to orphaned `asset_history` rows referencing the dropped table? | Significant design work; recommend deferring to v3. |
| Q6 | Should `schema_version` in `asset_table_metadata` be auto-incremented by the service when columns are added, or managed manually? | Affects any future `add-column` command. |
| Q7 | Should the reserved-word denylist in `_validate_table_name()` be implemented in v2 or deferred? | Low risk; operators are trusted, but good practice to implement. |
| Q8 | Should `get_all_active_assets_for_member` be exposed via a `member assets --auth-id X` CLI command? | Minor surface area decision for the implementation plan. |
