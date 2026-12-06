"""Admin-only trip list: filtered, sorted and paged."""

from datetime import date, datetime
from typing import Literal

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.dependencies.auth import require_admin
from app.repositories.admin_trip_repository import (
    StopNotFoundError,
    TripEditRejectedError,
    TripNotFoundError,
    remove_port_stop,
    search_trips,
    update_port_stop,
    update_trip_dates,
)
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


class TripDates(BaseModel):
    start_date: date
    end_date: date


@router.patch("/api/admin/trips/{trip_id}/dates")
def admin_update_trip_dates(
    trip_id: int,
    dates: TripDates,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Change a trip's start and end dates (see update_trip_dates for the rules)."""
    if dates.end_date <= dates.start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="End date must be after the start date.",
        )
    try:
        return update_trip_dates(trip_id, dates.start_date, dates.end_date)
    except TripNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TripEditRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update the trip in MySQL",
        ) from exc


class StopTimes(BaseModel):
    pstart_date: datetime
    pend_date: datetime


def _stop_errors(call):
    """Run a stop edit and turn its errors into HTTP responses."""
    try:
        return call()
    except (TripNotFoundError, StopNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TripEditRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update the port stop in MySQL",
        ) from exc


@router.patch("/api/admin/trips/{trip_id}/stops/{stop_no}")
def admin_update_port_stop(
    trip_id: int,
    stop_no: int,
    times: StopTimes,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Change a port stop's arrival and departure."""
    return _stop_errors(
        lambda: update_port_stop(trip_id, stop_no, times.pstart_date, times.pend_date)
    )


@router.delete("/api/admin/trips/{trip_id}/stops/{stop_no}")
def admin_remove_port_stop(
    trip_id: int,
    stop_no: int,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Remove a port stop; the stops after it are renumbered."""
    return _stop_errors(lambda: remove_port_stop(trip_id, stop_no))
