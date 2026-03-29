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
| **[v3]** CSV import service | `src/services/csv_import_service.py` | **new** | Batch CSV import for group, position, member, asset — orchestrates existing services; zero direct DB access |
| **[v3]** Group CLI | `src/cli/group_cli.py` | **modify** | Add `import` subcommand |
| **[v3]** Position CLI | `src/cli/position_cli.py` | **modify** | Add `import` subcommand |
| **[v3]** Member CLI | `src/cli/member_cli.py` | **modify** | Add `import` subcommand |
| **[v3]** Asset CLI | `src/cli/asset_cli.py` | **modify** | Add `import` subcommand |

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

### 8.11 **[v3]** New Exceptions for CSV Import

**File:** `src/services/csv_import_service.py` (defined at module level; not added to `exceptions.py`)

These are CSV-operational concerns rather than domain errors. They are raised
only by `CsvImportService` and caught only by the four CSV import CLI handlers.

```python
class CsvImportError(Exception):
    """Base exception for all CSV import failures."""

class HeaderValidationError(CsvImportError):
    """
    Raised before any row is processed when one or more required CSV columns
    are absent from the header row. Carries the full list of missing column
    names so the CLI can print them all at once.
    """
    def __init__(self, missing: list[str]) -> None: ...
    missing: list[str]          # e.g. ["email", "group_id"]

class RowImportError(CsvImportError):
    """
    Raised on the first data row that cannot be inserted.
    Carries the 1-based row number and the human-readable failure reason.
    """
    def __init__(self, row_number: int, reason: str) -> None: ...
    row_number: int             # 1-based (header = row 0 internally)
    reason: str                 # str(original_exception)
```

### 8.12 **[v3]** New Service: `CsvImportService`

**File:** `src/services/csv_import_service.py`

**Responsibilities:**
- Parse CSV headers; validate required columns before any row is processed.
- Iterate data rows; transform cell values to typed service parameters.
- Delegate each row to `GroupService.create`, `PositionService.create`,
  `MemberService.create`, or `AssetService.add`.
- Wrap per-row `AssetManagerError` / `ValueError` into `RowImportError`.
- Return an `ImportResult` dataclass on success.
- **Zero direct DB access** — no `session.add()`, no SQLAlchemy Core calls.
- **stdlib `csv` only** — no third-party parsing libraries.

```python
from __future__ import annotations
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@dataclass
class ImportResult:
    total: int       # data rows in CSV (header excluded)
    inserted: int    # rows successfully flushed (equals total on success)
    failed: int      # always 0 on success; always 1 on RowImportError


class CsvImportService:

    _REQUIRED: ClassVar[dict[str, list[str]]] = {
        "group":    ["name"],
        "position": ["name", "is_admin"],
        "member":   ["auth_id", "last_name", "first_name",
                     "email", "group_id", "position_id"],
        "asset":    ["asset_name", "auth_id"],
    }

    # ── Private helpers ────────────────────────────────────────────────

    @staticmethod
    def _validate_headers(
        fieldnames: list[str] | None,
        required: list[str],
    ) -> None:
        """
        Raise HeaderValidationError listing ALL absent required columns at once.
        fieldnames=None (completely empty file) is treated as [] →
        all required columns are reported as missing.
        """

    @staticmethod
    def _parse_bool(value: str, column: str, row_number: int) -> bool:
        """
        Case-insensitive boolean coercion.
          'true' | '1' | 'yes'  →  True
          'false'| '0' | 'no'   →  False
        Raises RowImportError for any other value.
        """

    @staticmethod
    def _parse_int(value: str, column: str, row_number: int) -> int:
        """
        Integer coercion via int(value.strip(), 10).
        Raises RowImportError if value is not a valid base-10 integer.
        """

    @staticmethod
    def _coerce_optional(value: str) -> str | None:
        """
        Return None if value.strip() == '', else return value.strip().
        Used for supervisor, storage_location, identification_number.
        """

    # ── Public import methods ──────────────────────────────────────────

    @staticmethod
    def import_groups(
        session: Session,
        csv_path: Path,
    ) -> ImportResult:
        """
        Import groups. CSV required columns: name.
        Opens csv_path with encoding='utf-8-sig', newline=''.
        Validates headers, then for each row calls GroupService.create().
        Wraps AssetManagerError | ValueError as RowImportError.
        Does NOT commit — caller owns the transaction.
        """

    @staticmethod
    def import_positions(
        session: Session,
        csv_path: Path,
    ) -> ImportResult:
        """
        Import positions. CSV required columns: name, is_admin.
        Validates headers; converts is_admin via _parse_bool();
        calls PositionService.create().
        Wraps AssetManagerError | ValueError as RowImportError.
        Does NOT commit.
        """

    @staticmethod
    def import_members(
        session: Session,
        csv_path: Path,
        operator: str,
    ) -> ImportResult:
        """
        Import members. Required CSV columns: auth_id, last_name, first_name,
        email, group_id, position_id. Optional: supervisor, operator.
        Validates required headers only (supervisor/operator not required).
        Per row:
          - _parse_int() for group_id and position_id
          - _coerce_optional(row.get('supervisor', '')) → supervisor_auth_id
          - operator column in CSV is IGNORED; CLI --operator used for all rows
          - Calls MemberService.create()
        Wraps AssetManagerError | ValueError as RowImportError.
        Does NOT commit.
        """

    @staticmethod
    def import_assets(
        session: Session,
        engine: Engine,
        table_name: str,
        csv_path: Path,
        operator: str,
    ) -> ImportResult:
        """
        Import assets into an existing dynamic table.
        Required CSV columns: asset_name, auth_id.
        Optional CSV columns: storage_location, identification_number.

        Step 1 (before opening CSV):
          AssetMetadataService.get_table_metadata(session, table_name)
          → propagates NotFoundError to CLI if table is absent.

        Step 2: Open csv_path with encoding='utf-8-sig', newline=''.
        Step 3: Validate required headers.
        Step 4: Detect optional column presence once (not per-row):
          has_id_num = 'identification_number' in (fieldnames or [])
          has_storage = 'storage_location' in (fieldnames or [])

        Step 5: Per row:
          - _coerce_optional() for storage_location and identification_number
          - Call AssetService.add(...) passing identification_number kwarg
            only if has_id_num is True (prevents ValidationError on tables
            without that column).

        Step 6: Wrap AssetManagerError | ValueError as RowImportError.
        Does NOT commit.
        """
```

### 8.13 **[v3]** CLI Command Signatures — CSV Import

All four import commands follow the existing error-handling pattern:
extract `session` (and `engine` for asset import) from `ctx.obj`; catch
`HeaderValidationError` → formatted column list + `ctx.exit(1)`;
catch `RowImportError` → formatted row error + `ctx.exit(1)`;
catch `AssetManagerError | ValueError` → standard error output + `ctx.exit(1)`.

#### Addition to `group_cli.py`

```python
@group_cli.command("import")
@click.option(
    "--csv", "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file (columns: name).",
)
@click.option("--operator", default="system", show_default=True,
              help="Operator auth ID (for audit log).")
@click.pass_context
def import_groups_cmd(ctx: click.Context, csv_path: Path, operator: str) -> None:
    """Bulk import groups from a CSV file."""
```

#### Addition to `position_cli.py`

```python
@position_cli.command("import")
@click.option(
    "--csv", "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file (columns: name, is_admin).",
)
@click.option("--operator", default="system", show_default=True,
              help="Operator auth ID (for audit log).")
@click.pass_context
def import_positions_cmd(ctx: click.Context, csv_path: Path, operator: str) -> None:
    """Bulk import positions from a CSV file."""
```

#### Addition to `member_cli.py`

```python
@member_cli.command("import")
@click.option(
    "--csv", "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file (required: auth_id, last_name, first_name, email, group_id, position_id).",
)
@click.option("--operator", required=True, help="Operator auth ID (for audit log).")
@click.pass_context
def import_members_cmd(ctx: click.Context, csv_path: Path, operator: str) -> None:
    """Bulk import members from a CSV file."""
```

#### Addition to `asset_cli.py`

```python
@asset_cli.command("import")
@click.argument("table_name")
@click.option(
    "--csv", "csv_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Path to CSV file (required: asset_name, auth_id; optional: storage_location, identification_number).",
)
@click.option("--operator", required=True, help="Operator auth ID (for audit log).")
@click.pass_context
def import_assets_cmd(
    ctx: click.Context,
    table_name: str,
    csv_path: Path,
    operator: str,
) -> None:
    """Bulk import assets into TABLE_NAME from a CSV file."""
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
| Q9 | Should the `operator` column in the member CSV be honoured per-row in a future version, or permanently ignored in favour of the CLI flag? | Low impact for v3; worth noting for audit-trail completeness. |
| Q10 | Should `import_assets` pre-detect optional column presence by reflecting the dynamic table schema rather than inferring from CSV headers alone? | Pre-reflect approach is more robust; current design uses header presence as the signal. |
| Q11 | Should a `--dry-run` flag be added to import commands to validate CSV without committing? | Requires explicit `session.rollback()` at CLI level after a full validation pass. Deferred to v4. |
| Q12 | Should row numbers in `RowImportError` count from the header row (spreadsheet convention) or from the first data row? | Current design: 1-based data row. Confirm with operators' mental model before implementation. |

---

## 14. CSV Import Feature (v3)

> Branch: `feature/csv-import`  
> Extension date: 2026-03-28  
> Stack addition: Python stdlib `csv` module only — no new runtime dependencies

---

### 14.1 Overview

The CSV import feature adds batch-insert capability for all four entity types.
A single new service (`csv_import_service.py`) handles CSV parsing and
row-by-row delegation to existing services. No new DB operations are
introduced — `CsvImportService` is a thin orchestration layer.

**Design principles:**

| Principle | Decision |
|-----------|----------|
| All-or-nothing | One transaction per import file; any row failure rolls back all prior inserts |
| Fail-fast headers | Required-column check runs before iterating a single data row |
| Zero new DB surface | All persistence delegated to existing `*.create()` / `*.add()` service methods |
| stdlib-only parsing | `csv.DictReader` with `encoding='utf-8-sig'`, `newline=''` |
| Operator authority | CLI `--operator` flag is authoritative for all rows; any `operator` column in member CSV is silently ignored |

---

### 14.2 Required CSV Columns per Entity

| Entity | Required columns | Optional columns | Notes |
|--------|----------------|------------------|-------|
| `group` | `name` | — | |
| `position` | `name`, `is_admin` | — | `is_admin` must be a recognisable boolean string (see §14.7) |
| `member` | `auth_id`, `last_name`, `first_name`, `email`, `group_id`, `position_id` | `supervisor`, `operator` | `operator` ignored; `supervisor` empty → `None` |
| `asset` | `asset_name`, `auth_id` | `storage_location`, `identification_number` | Absent optional column → `None` for all rows (not a validation error) |

---

### 14.3 Column Mapping Tables (CSV → Service Parameters)

#### 14.3.1 `group` CSV → `GroupService.create(session, name)`

| CSV column | Service parameter | Type coercion | Notes |
|-----------|------------------|--------------|-------|
| `name` | `name` | `str.strip()` | |

#### 14.3.2 `position` CSV → `PositionService.create(session, name, is_admin)`

| CSV column | Service parameter | Type coercion | Notes |
|-----------|------------------|--------------|-------|
| `name` | `name` | `str.strip()` | |
| `is_admin` | `is_admin` | `_parse_bool()` | `RowImportError` on unrecognised value |

#### 14.3.3 `member` CSV → `MemberService.create(session, auth_id, last_name, first_name, email, group_id, position_id, supervisor_auth_id, operator)`

| CSV column | Service parameter | Type coercion | Notes |
|-----------|------------------|--------------|-------|
| `auth_id` | `auth_id` | `str.strip()` | |
| `last_name` | `last_name` | `str.strip()` | |
| `first_name` | `first_name` | `str.strip()` | |
| `email` | `email` | `str.strip()` | |
| `group_id` | `group_id` | `_parse_int()` | `RowImportError` on non-integer |
| `position_id` | `position_id` | `_parse_int()` | `RowImportError` on non-integer |
| `supervisor` | `supervisor_auth_id` | `_coerce_optional()` | Empty/whitespace-only → `None` |
| `operator` *(optional)* | *(ignored)* | — | CLI `--operator` always used |

#### 14.3.4 `asset` CSV → `AssetService.add(session, engine, table_name, asset_name, auth_id, storage_location, identification_number, operator)`

| CSV column | Service parameter | Type coercion | Notes |
|-----------|------------------|--------------|-------|
| `asset_name` | `asset_name` | `str.strip()` | |
| `auth_id` | `auth_id` | `str.strip()` | |
| `storage_location` *(optional)* | `storage_location` | `_coerce_optional()` | Column absent from header → `None` for all rows |
| `identification_number` *(optional)* | `identification_number` | `_coerce_optional()` | Kwarg **omitted entirely** when column absent from header — prevents `ValidationError` from `AssetService.add` on tables without that column |

---

### 14.4 Error Handling Flow

```
CSV Import Error Handling
══════════════════════════════════════════════════════════════════════

Phase 1 — Asset table existence check  (asset import only)
  ├─ AssetMetadataService.get_table_metadata(session, table_name)
  │     raises NotFoundError?
  │       → CLI catches AssetManagerError
  │       → click.echo("Error: <msg>", err=True)
  │       → ctx.exit(1)
  │       → CSV not opened; zero flushes; no rollback needed
  └─ Continue to Phase 2

Phase 2 — Header validation  (before first data row, no SQL executed)
  ├─ Open CSV; build DictReader; examine header
  ├─ _validate_headers(fieldnames, required)
  │     raises HeaderValidationError(missing=["email", "group_id"])?
  │       → CLI catches HeaderValidationError
  │       → click.echo("CSV validation error:")
  │       → click.echo("Missing required columns:")
  │       → for col in exc.missing: click.echo(f"  - {col}")
  │       → ctx.exit(1)
  │       → Zero flushes; no rollback needed
  └─ Continue to Phase 3

Phase 3 — Row processing  (inside single uncommitted transaction)
  ├─ Row N raises AssetManagerError | ValueError during service call?
  │       → CsvImportService wraps as RowImportError(row_number=N, reason=...)
  │       → RowImportError propagates out of import_xxx()
  │       → CLI catches RowImportError
  │       → click.echo(f"Import failed at row {exc.row_number}:")
  │       → click.echo(f"Reason: {exc.reason}")
  │       → ctx.exit(1)
  │       → session.commit() is NEVER called
  │       → get_session() context-manager rollback discards rows 1..N-1
  └─ All rows succeed → Phase 4

Phase 4 — Success
  ├─ import_xxx() returns ImportResult(total=N, inserted=N, failed=0)
  ├─ CLI prints:
  │     Import completed.
  │     Total rows: N
  │     Inserted: N
  │     Failed: 0
  └─ CLI exits cleanly → get_session() calls session.commit()
```

---

### 14.5 CLI Command Signatures

See §8.13 for full Click decorator signatures.  
Summary table:

| Command | Positional args | `--csv` | `--operator` default |
|---------|----------------|---------|----------------------|
| `asset-manager group import` | — | required | `"system"` |
| `asset-manager position import` | — | required | `"system"` |
| `asset-manager member import` | — | required | **required** (no default) |
| `asset-manager asset import TABLE_NAME` | `TABLE_NAME` | required | **required** (no default) |

---

### 14.6 Transaction Boundary

| Concern | Decision | Rationale |
|---------|----------|-----------|
| Session ownership | CLI layer (`ctx.obj["session"]`) | Unchanged from existing pattern in `main.py` |
| Commit point | `get_session()` context manager on clean CLI exit | Standard pattern; no new mechanism |
| Rollback trigger | Any exception escaping `import_xxx()` propagates to `ctx.exit(1)`, which causes `get_session().__exit__` to call `session.rollback()` | Automatic — no explicit `session.rollback()` needed in CLI or service code |
| `CsvImportService` commits? | **Never** | Service only calls flush() indirectly via delegated service methods |
| Partial insert on failure | **Impossible** | All flushed rows are in the single uncommitted transaction; rollback is total |
| Savepoints / batching | None | Single global transaction; simplest correct design for departmental scale |

---

### 14.7 Edge Cases

| Case | Handling |
|------|----------|
| **Empty CSV** (header only, 0 data rows) | `ImportResult(total=0, inserted=0, failed=0)` — success with nothing inserted |
| **Completely empty file** | `DictReader.fieldnames` is `None`; `_validate_headers(None, required)` → `HeaderValidationError` listing all required columns |
| **`is_admin` boolean variants** | `_parse_bool` matches `true/1/yes` (any case) → `True`; `false/0/no` → `False`; anything else → `RowImportError` |
| **`supervisor` empty for non-admin member** | `_coerce_optional('') → None`; `MemberService.create()` raises `SupervisorConstraintError` → `RowImportError` |
| **`supervisor` non-empty for admin member** | Value passed as-is; `MemberService.create()` raises `SupervisorConstraintError` → `RowImportError` |
| **`group_id` / `position_id` non-integer (e.g. `"engineering"`)** | `_parse_int()` raises `RowImportError` before calling `MemberService.create()` |
| **Duplicate `auth_id` or `email` within same CSV** | Row N fails with `DuplicateError` from `MemberService.create()` → `RowImportError`; all prior rows rolled back |
| **`identification_number` absent from asset CSV header** | Pre-detected once before row iteration; `AssetService.add()` called **without** the kwarg — avoids `ValidationError` on dynamic tables without that column |
| **`identification_number` in header, cell empty** | `_coerce_optional('') → None`; `AssetService.add(identification_number=None)` → stored as `NULL` |
| **`storage_location` empty** | `_coerce_optional('') → None`; stored as `NULL` |
| **UTF-8 BOM** (Excel-exported CSV) | File opened with `encoding='utf-8-sig'` — BOM stripped transparently |
| **Windows CRLF line endings** | `newline=''` passed to `open()`; `csv` module handles all platform newlines |
| **Trailing/leading whitespace in cells** | All string fields passed through `.strip()` before reaching service methods |
| **Asset table not registered** | `AssetMetadataService.get_table_metadata()` raises `NotFoundError` before CSV is opened; CLI prints error and exits 1 |
| **Row number in error messages** | 1-based data-row number (first data row = row 1; header is row 0 internally) — matches operators' spreadsheet mental model |

---

## 15. Backup / Restore Feature (v4)

> Branch: `feature/backup-restore-cli`
> Extension date: 2026-03-28
> Stack addition: Python stdlib `sqlite3` module only — no new runtime dependencies

---

### 15.1 Overview

Adds two CLI commands under a `backup` group:

```
asset-manager backup create OUTPUT_PATH
asset-manager backup restore BACKUP_FILE
```

`backup create` produces a byte-for-byte consistent snapshot of the live
SQLite database using the `sqlite3.Connection.backup()` API, which is
WAL-aware: it checkpoints all pending WAL frames before copying, producing
a complete and consistent file even while the DB is open.

`backup restore` validates the target file, renames the current database as
a rollback safety net, overwrites it with the backup via `sqlite3.Connection.backup()`,
and re-initialises the SQLAlchemy engine and session pool.

**Design principles:**

| Principle | Decision |
|-----------|----------|
| WAL safety | `sqlite3.Connection.backup()` bridges WAL frames; never `shutil.copy` |
| Layered responsibility | CLI handles user interaction and confirmation; service handles all sqlite3 operations |
| Rollback protection | Current DB is renamed to `.tmp` before restore; auto-restored on failure |
| No new models or migrations | Backup/restore is a file-level operation; no schema changes |
| stdlib only | `sqlite3` is part of CPython — zero new dependencies |

---

### 15.2 New Exception: `BackupError`

**File:** `src/services/exceptions.py`

```python
class BackupError(AssetManagerError):
    """Raised when a backup or restore operation fails."""
```

One line appended to the existing exceptions module.
`BackupError` inherits from `AssetManagerError` so the CLI's standard
`except (AssetManagerError, ValueError)` catch block handles it uniformly.

---

### 15.3 New Service: `BackupService`

**File:** `src/services/backup_service.py`

```python
import sqlite3
from pathlib import Path

from src.services.exceptions import BackupError

_SQLITE_HEADER: bytes = b"SQLite format 3\x00"


class BackupService:
    """File-level backup and restore using sqlite3.Connection.backup()."""

    @staticmethod
    def create_backup(db_path: Path, output_path: Path) -> None:
        """
        Copy the live SQLite database at db_path to output_path.

        Responsibilities:
        - Auto-create output_path.parent (mkdir -p equivalent).
        - Open source connection with sqlite3.connect(str(db_path)).
        - Open destination connection with sqlite3.connect(str(output_path)).
        - Call src.backup(dst) — checkpoints WAL before copy; WAL-safe.
        - Close both connections in a finally block.

        Preconditions (CLI must verify before calling):
        - db_path exists; if not, CLI exits with "Database file not found."
        - If output_path already exists, CLI has confirmed overwrite.

        Raises BackupError wrapping any sqlite3.Error or OSError.
        Does NOT commit any SQLAlchemy transaction.
        """

    @staticmethod
    def restore_backup(db_path: Path, backup_path: Path) -> None:
        """
        Restore backup_path into db_path.

        Responsibilities:
        1. Validate backup_path: verify it exists and is readable
           (raise BackupError if stat() fails due to permissions).
        2. Validate SQLite header: read first 16 bytes; check == b'SQLite format 3\\x00'
           (raise BackupError("Not a valid SQLite file.") if mismatch).
        3. Compute rollback path: tmp = db_path.with_name(db_path.name + ".tmp").
           If tmp already exists (orphan from previous failed restore): remove it.
        4. Rename db_path → tmp (rollback safety net).
           If db_path does not exist: skip rename (restore into fresh path).
        5. Attempt restore:
               src = sqlite3.connect(str(backup_path))
               dst = sqlite3.connect(str(db_path))
               src.backup(dst)
               dst.close(); src.close()
        6. On success: tmp.unlink(missing_ok=True).
        7. On failure (any exception in step 5):
               a. Close dst and src (ignore secondary errors).
               b. db_path.unlink(missing_ok=True)  — remove partial restore file.
               c. Attempt: tmp.rename(db_path)      — auto-rollback from safety copy.
               d. If rollback succeeds:
                      raise BackupError("Restore failed: <original>. "
                                        "Original database has been restored.")
               e. If rollback also fails:
                      raise BackupError("Restore failed: <original>. "
                                        "ROLLBACK ALSO FAILED: <rollback_reason>. "
                                        "Manual recovery required from: <tmp>")

        Preconditions (CLI must ensure before calling):
        - All SQLAlchemy connections to db_path are closed (session.close() + engine.dispose()).

        Raises BackupError for all failure modes (validation, IO, sqlite3).
        """
```

**Why `sqlite3.Connection.backup()`, not `shutil.copy`:**

| Alternative | Problem |
|-------------|---------|
| `shutil.copy` | Copies raw bytes; may capture mid-write state if WAL is in use; backup could be inconsistent for large or busy databases |
| Manual WAL checkpoint + `shutil.copy` | Requires two-step coordination; checkpoint can fail or be rolled back; not atomic |
| `sqlite3.Connection.backup()` | Internally issues `BEGIN IMMEDIATE` on src, reads pages in order, handles WAL checkpoint; only method that guarantees consistency without closing the database |

**Note on WAL sidecar files during restore:**
After `engine.dispose()`, all SQLAlchemy connections are closed. SQLite performs
an automatic checkpoint on last-connection-close in WAL mode, shrinking
`app.db-wal` to zero. The subsequent `backup()` from backup_path to db_path
creates a fresh WAL-mode file at db_path. Any pre-existing `app.db-wal` and
`app.db-shm` at the original path are no longer valid after the restore; the
new engine opened via `create_engine_for()` re-establishes WAL mode cleanly
via the `PRAGMA journal_mode=WAL` connect event.

---

### 15.4 `db_path` Extraction from Engine

Inside every `backup_cli` command, `db_path` is extracted from the SQLAlchemy
engine URL available in `ctx.obj`:

```python
engine = ctx.obj["engine"]
db_path = Path(engine.url.database)
```

`engine.url.database` returns the database path as a string exactly as supplied
to `create_engine()`. For `sqlite:///data/app.db` this is `"data/app.db"`;
for `sqlite:////absolute/path/app.db` this is `"/absolute/path/app.db"`.
Wrapping in `Path()` normalises it for OS-level operations.

**Edge case — in-memory databases:** If `engine.url.database` is `":memory:"`,
`Path(":memory:")` is a valid (non-existent) path, and the `db_path.exists()`
check in `create_backup_cmd` correctly catches this case, emitting
`"Database file not found."` and exiting 1.

---

### 15.5 New CLI: `backup_cli`

**File:** `src/cli/backup_cli.py`

Follows the existing Click pattern:
- `@click.group("backup")` → `backup_cli`
- Sub-commands use `@click.pass_context`; extract `engine` and `session` from `ctx.obj`
- Error handling: `except (AssetManagerError, ValueError) as exc` → `click.echo(f"Error: {exc}", err=True)` → `ctx.exit(1)`

```python
"""CLI commands for database backup and restore."""
from pathlib import Path

import click

from src.db.session import create_engine_for, init_db
from src.services.backup_service import BackupService
from src.services.exceptions import AssetManagerError


@click.group("backup")
def backup_cli() -> None:
    """Backup and restore the database."""


@backup_cli.command("create")
@click.argument("output_path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def create_backup_cmd(ctx: click.Context, output_path: Path) -> None:
    """Create a backup of the current database to OUTPUT_PATH."""
    engine = ctx.obj["engine"]
    db_path = Path(engine.url.database)

    if not db_path.exists():
        click.echo("Database file not found.", err=True)
        ctx.exit(1)
        return

    if output_path.exists():
        click.confirm("Backup file already exists.\nOverwrite?", default=False, abort=True)

    try:
        BackupService.create_backup(db_path, output_path)
        click.echo(f"Backup completed successfully.\nOutput: {output_path}")
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)


@backup_cli.command("restore")
@click.argument("backup_file", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def restore_backup_cmd(ctx: click.Context, backup_file: Path) -> None:
    """Restore the database from BACKUP_FILE."""
    engine = ctx.obj["engine"]
    session = ctx.obj["session"]
    db_path = Path(engine.url.database)

    click.confirm(
        "WARNING:\nCurrent database will be overwritten.\nContinue?",
        default=False,
        abort=True,
    )

    # Release all SA connections before file-level operations
    session.close()
    engine.dispose()

    try:
        BackupService.restore_backup(db_path, backup_file)
    except (AssetManagerError, ValueError) as exc:
        click.echo(f"Error: {exc}", err=True)
        ctx.exit(1)
        return

    # Re-initialise engine + global _SessionFactory
    new_engine = create_engine_for(db_path)
    init_db(new_engine)
    ctx.obj["engine"] = new_engine
    # ctx.obj["session"] retains the closed old session; main.py's cleanup
    # callback will call commit() on an empty transaction (no-op) then close() (no-op).

    click.echo("Restore completed successfully.\nDatabase restarted.")
```

**Why `backup_file` argument does not use `exists=True`:**

The file-existence check is delegated to `BackupService.restore_backup()` so that
the exact error path (`BackupError`) is consistent with all other failure modes
(unreadable, invalid header). Using Click's `exists=True` would raise
`click.BadParameter` with a different message style before the service is called.

---

### 15.6 Session Re-initialisation After Restore

The post-restore state management involves three layers:

```
CLI Layer (restore_backup_cmd)
────────────────────────────────────────────────────────────────────
  1. session.close()
       → SA session releases DB connection back to pool.
         Status: session object still valid (reusable), no pending tx.
  2. engine.dispose()
       → SA pool drains all connections; SQLite checkpoints WAL on last close.
         Status: old engine still alive as Python object; further connections
         from it would succeed (no-op dispose) but would re-open the file.
  3. BackupService.restore_backup(db_path, backup_file)
       → db file at original path is now the restored database.
  4. new_engine = create_engine_for(db_path)
       → fresh Engine; WAL + FK pragmas registered via connect event.
  5. init_db(new_engine)
       → global _SessionFactory reset to new engine; Base.metadata.create_all()
         is a no-op (all tables already exist in restored DB).
  6. ctx.obj["engine"] = new_engine
       → downstream code in same process uses restored engine.

main.py cleanup callback (ctx.call_on_close)
────────────────────────────────────────────────────────────────────
  At CLI exit, cleanup() calls session_cm.__exit__(None, None, None):
    - session.commit() on closed session → empty transaction → no-op
    - session.close()                    → already closed → no-op
  No exception is raised; cleanup exits cleanly.

Why the old session is safe to leave in ctx.obj["session"]:
  The restore command is always a terminal CLI operation.
  No subsequent sub-command accesses ctx.obj["session"] after restore returns.
  If the architecture ever changes to allow chained commands, ctx.obj["session"]
  must be replaced with a fresh session from the new engine (see Open Questions §16).
```

---

### 15.7 Rollback Protection Flow

```
BackupService.restore_backup(db_path, backup_path)
══════════════════════════════════════════════════════════════════

Step 1  —  Validate backup_path
  ├─ backup_path.stat()
  │      PermissionError?  → raise BackupError("Cannot read backup file: <reason>")
  ├─ Read first 16 bytes
  │      header != b'SQLite format 3\x00'?
  │        → raise BackupError("Not a valid SQLite file.")
  └─ Continue

Step 2  —  Prepare rollback safety net
  tmp = db_path.with_name(db_path.name + ".tmp")
  ├─ tmp.exists()?  → tmp.unlink()   [orphan from previous failed restore]
  ├─ db_path.exists()?
  │     Yes → db_path.rename(tmp)    [safety copy]
  │     No  → skip rename; flag: has_tmp = False
  └─ Continue

Step 3  —  Restore
  src = sqlite3.connect(str(backup_path))
  dst = sqlite3.connect(str(db_path))
  ┌─ try:
  │    src.backup(dst)               [checkpoint backup WAL, copy all pages]
  │    dst.close(); src.close()
  │    tmp.unlink(missing_ok=True)   [discard safety copy]
  │    return                        [success]
  └─ except Exception as original_exc:
       a. Close dst, src (ignore errors)
       b. db_path.unlink(missing_ok=True)   [remove partial restore file]
       c. try: tmp.rename(db_path)          [auto-rollback]
          ├─ success:
          │    raise BackupError(
          │      f"Restore failed: {original_exc}. "
          │      "Original database has been restored."
          │    )
          └─ except OSError as rollback_exc:
               raise BackupError(
                 f"Restore failed: {original_exc}. "
                 f"ROLLBACK ALSO FAILED: {rollback_exc}. "
                 f"Manual recovery required from: {tmp}"
               )
```

**Atomicity note:** SQLite's `backup()` is not atomic at the OS level. If the
process is killed mid-copy, `db_path` will be a partial file. The `.tmp` rename
in step 2 ensures the original DB is never lost; an operator can detect the
partial file (it will fail the SQLite header check) and manually restore from `.tmp`.

---

### 15.8 `main.py` Change

**Single line** added after the existing `cli.add_command(asset_cli)`:

```python
from src.cli.backup_cli import backup_cli   # ONE new import

cli.add_command(backup_cli)                  # ONE new registration
```

No other change to `main.py`.

---

### 15.9 Module Breakdown Additions (v4)

New rows to add to §5:

| Module | File | Status | Responsibility |
|--------|------|--------|----------------|
| Backup service | `src/services/backup_service.py` | **new** | `create_backup()` and `restore_backup()` using `sqlite3` stdlib; sole layer that touches `sqlite3` directly |
| Backup CLI | `src/cli/backup_cli.py` | **new** | Click group `backup` with `create` and `restore` sub-commands; handles user confirmation and session/engine lifecycle around restore |
| Exceptions | `src/services/exceptions.py` | **modify** | Add `BackupError(AssetManagerError)` |
| Entry point | `main.py` | **modify** | Import and register `backup_cli` |

---

### 15.10 Directory Structure Additions (v4)

```
└── src/
    ├── services/
    │   ├── exceptions.py          # MODIFIED: add BackupError
    │   └── backup_service.py      # NEW
    └── cli/
        └── backup_cli.py          # NEW
```

---

### 15.11 Non-Functional Requirements Additions (v4)

| Concern | Requirement | Approach |
|---------|------------|----------|
| **Reliability** | Backup consistency under WAL | `sqlite3.Connection.backup()` checkpoints WAL before copying; never `shutil.copy` |
| **Reliability** | Restore rollback safety | Current DB renamed to `.tmp` before restore; auto-reverted on failure |
| **Reliability** | No partial-state corruption | `session.close()` + `engine.dispose()` before file operations; WAL checkpoint drains on last close |
| **Security** | No path traversal | `OUTPUT_PATH` / `BACKUP_FILE` are user-supplied `click.Path` arguments validated by Click; no `eval()`, `exec()`, or shell interpolation |
| **Security** | SQLite header validation | `restore_backup()` checks `b'SQLite format 3\x00'` before touching the live DB; rejects non-SQLite or truncated files |
| **Operability** | Overwrite prompt | `backup create` prompts before overwriting; default is No |
| **Operability** | Restore confirmation | `backup restore` shows explicit destructive-action warning; default is No |

---

### 15.12 Risks and Mitigations Additions (v4)

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Process killed mid-restore leaves partial `db_path` | Low | High | `.tmp` copy survives; operator can detect partial file via header check and rename manually |
| `.tmp` safety copy not removed after failed restore AND rollback fails | Very Low | High | `BackupError` message explicitly states the `.tmp` path for manual recovery |
| Backup of an empty / freshly-created DB before any migration | Low | Low | `sqlite3.Connection.backup()` copies the empty-but-valid DB faithfully; restore is safe |
| `engine.url.database` returns a relative path; restore CLI run from different CWD | Low | Medium | Operator should always run `asset-manager` from a consistent working directory; `--db` absolute path avoids this entirely |
| WAL sidecar files (`app.db-wal`, `app.db-shm`) orphaned after restore | Low | Low | `create_engine_for(new_engine)` re-establishes WAL mode on first connect; SQLite handles stale sidecars gracefully |
| `.tmp` file from previous failed restore exists when new restore runs | Low | Low | `BackupService.restore_backup()` removes orphan `.tmp` before step 2 |

---

### 15.13 Edge Cases (v4)

| Case | Handling |
|------|----------|
| `db_path` does not exist (`backup create`) | CLI checks before calling service; emits `"Database file not found."` → exit 1 |
| `output_path` already exists | CLI prompts `"Backup file already exists.\nOverwrite? [y/N]"` → abort on No |
| `output_path` parent directory does not exist | `BackupService.create_backup()` calls `output_path.parent.mkdir(parents=True, exist_ok=True)` before opening destination |
| `backup_file` does not exist (`backup restore`) | `BackupService.restore_backup()` fails at `backup_path.stat()` → raises `BackupError("Cannot read backup file: ...")` |
| `backup_file` is not readable (permission denied) | Same: `backup_path.stat()` raises `PermissionError` → caught → `BackupError` |
| `backup_file` is not a valid SQLite file | Header bytes check fails → `BackupError("Not a valid SQLite file.")` |
| `backup_file` is a valid SQLite file for a different schema | `restore_backup()` copies successfully; schema mismatch will surface when CLI commands run queries post-restore. Not detected at restore time. |
| `backup_file` is a truncated file (< 16 bytes) | Header read returns fewer than 16 bytes; comparison fails → `BackupError("Not a valid SQLite file.")` |
| `db_path` is an in-memory database (`":memory:"`) | `Path(":memory:")` is non-existent on disk; `db_path.exists()` → False → CLI exits 1 with `"Database file not found."` |
| Restore of `.tmp` roll-back copy fails (disk full / permission) | `BackupError` message includes `tmp` path so operator can recover manually |
| Operator presses N at overwrite prompt | `click.Abort` is raised; Click prints `"Aborted!"` and exits 1 — no backup written |
| Operator presses N at restore warning | Same: `click.Abort` → `"Aborted!"` → exit 1 — no restore attempted |
| `sqlite3.connect(str(db_path))` raises during `create_backup` | Caught → `BackupError("Backup failed: ...")` |
| Output directory is read-only | `mkdir()` or `sqlite3.connect(str(output_path))` raises `OSError` → caught → `BackupError` |

---

### 15.14 Alternatives Considered (v4)

#### A. `shutil.copy` for backup
Copies raw bytes without WAL awareness. If WAL frames are pending at copy time,
the copied file may be structurally incomplete. Rejected in favour of the
`sqlite3.Connection.backup()` API which was designed precisely for this use case.

#### B. `VACUUM INTO 'output.db'` SQL statement
`VACUUM INTO` produces a defragmented, compacted copy in one SQL statement.
Not chosen because (1) it requires executing raw SQL via the connection, (2) it
fails on in-memory databases, (3) it rebuilds the entire DB — slower on large
databases. `Connection.backup()` is the canonical SQLite online-backup API.

#### C. OS-level file copy after `PRAGMA wal_checkpoint(FULL)`
Feasible but fragile: checkpoint does not guarantee no new WAL writes between
checkpoint and copy; requires holding a shared lock. `Connection.backup()`
handles locking internally. Rejected.

#### D. Storing backup metadata in a new DB table
Recording backup history (path, timestamp, size) in the database itself.
Rejected: backup metadata in the target DB creates a circular dependency
(backup of the backup record). Out of scope for v4.

#### E. Keeping the `session` open during `engine.dispose()` in restore
Calling `engine.dispose()` while the session still holds a checked-out
connection causes the connection to be invalidated on next use.
The correct order is: `session.close()` → `engine.dispose()` → file operation.
This order is enforced in the CLI and documented as a precondition for
`BackupService.restore_backup()`.

---

### 15.15 Open Questions (v4)

| # | Question | Impact |
|---|----------|--------|
| Q13 | Should `backup restore` accept an `--operator` option to record the restore event in a separate audit log? Currently no audit trail is written for restore operations. | Low for v4; medium for compliance-sensitive deployments. |
| Q14 | Should the backup file be verified post-copy by opening it and running `PRAGMA integrity_check`? | Adds ~10ms per backup but gives confidence the output file is not corrupted. Deferred to v5. |
| Q15 | Should `backup create` support a `--compress` flag (gzip) for long-term storage? | Requires decompression before restore; adds complexity. Deferred. |
| Q16 | Should `ctx.obj["session"]` be replaced with a fresh session from `new_engine` after restore, in case the architecture ever supports chained commands? | Safe to defer as long as `restore` remains a terminal command. |
| Q17 | Should the `.tmp` safety copy be preserved beyond the command lifetime (e.g., named with a timestamp) rather than removed on success? Gives operators a rollback window after the CLI exits. | Trade-off: disk space vs. recovery window. Configurable via `--keep-backup` flag in future. |
