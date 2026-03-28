"""Domain exceptions for the asset-manager services."""


class AssetManagerError(Exception):
    """Base class for all asset-manager domain errors."""


class DuplicateError(AssetManagerError):
    """Raised when a uniqueness constraint would be violated."""


class NotFoundError(AssetManagerError):
    """Raised when an expected record does not exist."""


class ValidationError(AssetManagerError):
    """Raised when caller-supplied data fails business-rule validation."""


class ReferenceError(AssetManagerError):
    """Raised when deleting a record that is still referenced by another."""


class SupervisorConstraintError(AssetManagerError):
    """Raised when the supervisor_auth_id rule is violated."""


class CsvImportError(AssetManagerError):
    """Base for CSV import errors."""


class HeaderValidationError(CsvImportError):
    """Raised when required CSV columns are missing."""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(f"Missing required columns: {missing}")


class RowImportError(CsvImportError):
    """Raised when a specific CSV row fails to import."""

    def __init__(self, row_number: int, reason: str) -> None:
        self.row_number = row_number
        self.reason = reason
        super().__init__(f"Row {row_number}: {reason}")


class BackupError(AssetManagerError):
    """Raised when a backup or restore operation fails."""
