from src.auth.providers.base import AuthProvider


class DummyAuthProvider(AuthProvider):
    """Development-only provider. Accepts any non-empty auth_id."""

    def authenticate(self, auth_id: str) -> bool:
        return bool(auth_id and auth_id.strip())
