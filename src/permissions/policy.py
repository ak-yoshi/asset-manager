from abc import ABC, abstractmethod


class PermissionPolicy(ABC):
    """Abstract permission policy."""

    @abstractmethod
    def can(self, auth_id: str, action: str, resource: str) -> bool:
        """Return True if auth_id may perform action on resource."""
        ...


class AllowAllPolicy(PermissionPolicy):
    """Stub policy that grants every action to every user."""

    def can(self, auth_id: str, action: str, resource: str) -> bool:
        return True
