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
