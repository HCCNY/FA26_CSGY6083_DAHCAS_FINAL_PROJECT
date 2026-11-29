"""Reusable authentication and role-based authorization dependencies."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status

from app.repositories.user_repository import (
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    AuthenticatedUser,
    get_user_by_id,
)

SESSION_USER_ID_KEY = "user_id"
SESSION_ROLE_KEY = "role"
SESSION_USERNAME_KEY = "username"
SESSION_CUSTOMER_ID_KEY = "customer_id"


def get_current_user(request: Request) -> AuthenticatedUser | None:
    """Resolve the currently signed-in user from the session cookie.

    The user is re-read from the database every time, so a deleted account or a
    changed role takes effect immediately instead of trusting the cookie.
    """
    raw_user_id = request.session.get(SESSION_USER_ID_KEY)
    if raw_user_id is None:
        return None

    try:
        user_id = int(raw_user_id)
    except (TypeError, ValueError):
        request.session.clear()
        return None

    user = get_user_by_id(user_id)
    if user is None:
        request.session.clear()
        return None

    return user


def require_authenticated(
    current_user: AuthenticatedUser | None = Depends(get_current_user),
) -> AuthenticatedUser:
    """Require a signed-in user (401 otherwise)."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return current_user


def require_role(*allowed_roles: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Build a dependency that only lets the given roles through (403 otherwise)."""
    normalized_roles = {role.upper() for role in allowed_roles}

    def _check_role(
        current_user: AuthenticatedUser = Depends(require_authenticated),
    ) -> AuthenticatedUser:
        if current_user.role not in normalized_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )
        return current_user

    return _check_role


require_customer = require_role(ROLE_CUSTOMER)
require_admin = require_role(ROLE_ADMIN)


def landing_path(user: AuthenticatedUser) -> str:
    """Where a user goes after signing in: admins and customers get different dashboards."""
    return "/admin/dashboard" if user.is_admin else "/dashboard"
