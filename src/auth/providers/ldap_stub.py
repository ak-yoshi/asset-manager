from src.auth.providers.base import AuthProvider


class LDAPAuthProvider(AuthProvider):
    """Stub for future LDAP integration."""

    def authenticate(self, auth_id: str) -> bool:
        raise NotImplementedError("LDAP provider is not yet implemented")
