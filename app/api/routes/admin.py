"""Admin-only API routes."""

from fastapi import APIRouter, Depends

from app.dependencies.auth import require_admin
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter()


@router.get("/api/admin/status", tags=["admin"])
def admin_status(
    current_user: AuthenticatedUser = Depends(require_admin),
) -> dict[str, object]:
    """Admin-only endpoint that proves role-based access control works."""
    return {
        "status": "authorized",
        "user_id": current_user.user_id,
        "username": current_user.username,
        "role": current_user.role,
    }
