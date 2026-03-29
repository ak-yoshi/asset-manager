import os

from src.auth.providers.base import AuthProvider
from src.auth.providers.dummy import DummyAuthProvider
from src.auth.providers.ldap_stub import LDAPAuthProvider
from src.auth.providers.sso_stub import SSOAuthProvider


def get_auth_provider() -> AuthProvider:
    """Return an AuthProvider selected by the AUTH_PROVIDER environment variable."""
    provider_name = os.environ.get("AUTH_PROVIDER", "dummy")
    match provider_name:
        case "dummy":
            return DummyAuthProvider()
        case "ldap":
            return LDAPAuthProvider()
        case "sso":
            return SSOAuthProvider()
        case _:
            raise ValueError(f"Unknown AUTH_PROVIDER: {provider_name!r}")
