"""Admin-only trip list: filtered, sorted and paged."""

from datetime import date
from typing import Literal

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies.auth import require_admin
from app.repositories.admin_trip_repository import search_trips
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])


@router.get("/api/admin/trips")
def admin_list_trips(
    ship_id: int | None = Query(default=None, ge=1, description="Only this cruise ship"),
    start_from: date | None = Query(default=None, description="Trips starting on/after"),
    end_to: date | None = Query(default=None, description="Trips ending on/before"),
    sort: Literal[
        "default", "start_asc", "start_desc", "nights_asc", "nights_desc", "ship_asc", "ship_desc"
    ] = Query(default="default", description="Result order"),
    trip_id: int | None = Query(default=None, ge=1, description="Only this trip"),
    page: int = Query(default=1, ge=1, description="Page number, 20 trips per page"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """One page of trips, each with its port stops."""
    try:
        return search_trips(
            page,
            ship_id=ship_id,
            start_from=start_from,
            end_to=end_to,
            sort=sort,
            trip_id=trip_id,
        )
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load trips from MySQL",
        ) from exc
