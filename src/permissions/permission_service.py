from src.permissions.policy import AllowAllPolicy, PermissionPolicy


class PermissionService:
    """Evaluates permission checks through a pluggable policy."""

    def __init__(self, policy: PermissionPolicy | None = None) -> None:
        self._policy = policy or AllowAllPolicy()

    def check(self, auth_id: str, action: str, resource: str) -> None:
        """Raise PermissionError if the action is denied."""
        if not self._policy.can(auth_id, action, resource):
            raise PermissionError(f"{auth_id!r} is not allowed to {action} {resource!r}")
