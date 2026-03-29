from abc import ABC, abstractmethod


class AuthProvider(ABC):
    """Abstract authentication provider."""

    @abstractmethod
    def authenticate(self, auth_id: str) -> bool:
        """Return True if auth_id is valid."""
        ...
