"""Admin-only port list: a sorted, paged view of every port."""

from typing import Literal

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies.auth import require_admin
from app.repositories.admin_port_repository import list_ports
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])


@router.get("/api/admin/ports")
def admin_list_ports(
    sort: Literal[
        "name_asc", "name_desc",
        "stops_desc", "stops_asc", "parking_desc", "parking_asc",
    ] = Query(default="name_asc", description="Result order"),
    page: int = Query(default=1, ge=1, description="Page number, 20 ports per page"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """One page of ports, each with how many trip stops use it."""
    try:
        return list_ports(page, sort)
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load ports from MySQL",
        ) from exc
