"""Admin-only booking management: search a customer's bookings and cancel one."""

from decimal import InvalidOperation

import mysql.connector
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.dependencies.auth import require_admin
from app.repositories.admin_booking_repository import (
    BOOKED_WITHIN_DAYS,
    cancel_booking,
    get_booking_edit_options,
    search_bookings,
    update_booking,
)
from app.repositories.booking_repository import BookingRejectedError, TripNotFoundError
from app.repositories.payment_repository import BookingNotFoundError
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])

_DB_ERRORS = (mysql.connector.Error, KeyError, ValueError, InvalidOperation)


@router.get("/api/admin/bookings")
def admin_search_bookings(
    name: str = Query(default="", max_length=80, description="Customer name or ship name; blank lists all"),
    booking_status: Literal["all", "upcoming", "past"] = Query(
        default="all", alias="status", description="Only upcoming or past trips"
    ),
    payment: Literal["all", "unpaid", "paid"] = Query(
        default="all", description="Only bookings with a balance due, or paid in full"
    ),
    start_from: date | None = Query(default=None, description="Trips starting on/after"),
    start_to: date | None = Query(default=None, description="Trips starting on/before"),
    booked_within: int = Query(
        default=0, description="Only bookings made in the last 7, 30 or 90 days; 0 = any time"
    ),
    sort: Literal["default", "trip_asc", "trip_desc", "booked_desc", "balance_desc"] = Query(
        default="default", description="Result order"
    ),
    page: int = Query(default=1, ge=1, description="Page number, 20 bookings per page"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """One page of bookings on a matching ship, or of groups with a matching customer."""
    if booked_within not in BOOKED_WITHIN_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="booked_within must be one of: " + ", ".join(map(str, BOOKED_WITHIN_DAYS)),
        )
    try:
        return search_bookings(
            name,
            booking_status,
            page,
            payment=payment,
            start_from=start_from,
            start_to=start_to,
            booked_within=booked_within,
            sort=sort,
        )
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load bookings from MySQL",
        ) from exc


@router.delete("/api/admin/bookings/{booking_id}")
def admin_cancel_booking(
    booking_id: int,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Cancel a booking (and its payments). Tells the admin what to refund."""
    try:
        return cancel_booking(booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not cancel the booking in MySQL",
        ) from exc


class PackageChoice(BaseModel):
    customer_id: int = Field(gt=0)
    package_id: int = Field(gt=0)


class BookingUpdate(BaseModel):
    stateroom_id: int = Field(gt=0, description="The room the booking should have")
    packages: list[PackageChoice] = Field(
        default_factory=list, description="Every package wanted; replaces the old list"
    )


def _edit_errors(call):
    try:
        return call()
    except (BookingNotFoundError, TripNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BookingRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not reach MySQL",
        ) from exc


@router.get("/api/admin/bookings/{booking_id}/edit-options")
def admin_booking_edit_options(
    booking_id: int,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """The booking's travelers and packages, its room, and the free rooms it could move to."""
    return _edit_errors(lambda: get_booking_edit_options(booking_id))


@router.put("/api/admin/bookings/{booking_id}")
def admin_update_booking(
    booking_id: int,
    change: BookingUpdate,
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Change a booking's room and packages. Returns what is now owed and what is overpaid."""
    return _edit_errors(
        lambda: update_booking(
            booking_id, change.stateroom_id, [(p.customer_id, p.package_id) for p in change.packages]
        )
    )
