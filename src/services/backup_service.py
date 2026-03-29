"""Backup and restore service using SQLite's native backup API."""
import sqlite3
from pathlib import Path

from src.services.exceptions import BackupError

_SQLITE_MAGIC = b"SQLite format 3\x00"


class BackupService:
    """Handles database backup and restore operations."""

    @staticmethod
    def create_backup(db_path: Path, output_path: Path) -> None:
        """Create a consistent backup of *db_path* to *output_path*.

        Uses sqlite3.Connection.backup() to guarantee WAL-safe, transactionally
        consistent copy.  Creates the output directory if it does not exist.

        Raises:
            BackupError: if any OS or SQLite error occurs.
        """
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with (
                sqlite3.connect(str(db_path)) as src,
                sqlite3.connect(str(output_path)) as dst,
            ):
                src.backup(dst)
        except (OSError, sqlite3.Error) as exc:
            raise BackupError(f"Backup failed: {exc}") from exc

    @staticmethod
    def restore_backup(db_path: Path, backup_path: Path) -> None:
        """Restore *backup_path* over *db_path* using SQLite's backup API.

        Safety guarantees:
        - Validates that *backup_path* is a readable, valid SQLite file before
          touching the live database.
        - Renames the live DB to ``<db_path>.tmp`` as a rollback safety net.
        - On success the ``.tmp`` file is removed.
        - On failure the partial file is removed and the original is restored
          from ``.tmp``.

        Raises:
            BackupError: if validation fails, or if restore (and rollback) fails.
        """
        # --- validate backup file ---
        if not backup_path.exists():
            raise BackupError(f"Backup file not found: {backup_path}")
        if not backup_path.is_file():
            raise BackupError(f"Not a file: {backup_path}")
        try:
            with backup_path.open("rb") as f:
                magic = f.read(16)
        except OSError as exc:
            raise BackupError(f"Cannot read backup file: {exc}") from exc
        if magic != _SQLITE_MAGIC:
            raise BackupError(
                f"'{backup_path}' is not a valid SQLite database file."
            )

        # --- rename current DB as rollback safety net ---
        tmp_path = db_path.with_suffix(".tmp")
        try:
            if db_path.exists():
                db_path.rename(tmp_path)
        except OSError as exc:
            raise BackupError(f"Cannot create rollback copy: {exc}") from exc

        # --- perform restore ---
        try:
            with (
                sqlite3.connect(str(backup_path)) as src,
                sqlite3.connect(str(db_path)) as dst,
            ):
                src.backup(dst)
        except (OSError, sqlite3.Error) as exc:
            restore_error = exc
            # rollback: remove partial file, restore original
            _safe_unlink(db_path)
            try:
                if tmp_path.exists():
                    tmp_path.rename(db_path)
            except OSError as rollback_exc:
                raise BackupError(
                    f"Restore failed: {restore_error}. "
                    f"Rollback also failed: {rollback_exc}. "
                    f"Manual recovery required from: {tmp_path}"
                ) from rollback_exc
            raise BackupError(f"Restore failed: {restore_error}") from restore_error

        # --- success: remove temp ---
        _safe_unlink(tmp_path)


def _safe_unlink(path: Path) -> None:
    """Remove *path* silently if it exists."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
