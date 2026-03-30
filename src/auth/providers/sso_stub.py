from src.auth.providers.base import AuthProvider


class SSOAuthProvider(AuthProvider):
    """Stub for future SSO integration."""

    def authenticate(self, auth_id: str) -> bool:
        raise NotImplementedError("SSO provider is not yet implemented")
