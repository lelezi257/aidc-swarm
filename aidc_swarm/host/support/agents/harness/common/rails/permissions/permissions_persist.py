"""Exceptions used by the exact-confirmation host rail."""
class PermissionApprovalInvalidated(ValueError):
    """An approval no longer satisfies the current Host safety checks."""


class PermissionRememberUnavailable(ValueError):
    """A valid approval cannot be represented by a safe reusable rule."""
