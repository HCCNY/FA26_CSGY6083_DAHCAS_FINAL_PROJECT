"""Admin-only booking management: search a customer's bookings and cancel one."""

from decimal import InvalidOperation

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies.auth import require_admin
from app.repositories.admin_booking_repository import cancel_booking, search_bookings
from app.repositories.payment_repository import BookingNotFoundError
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])

_DB_ERRORS = (mysql.connector.Error, KeyError, ValueError, InvalidOperation)


@router.get("/api/admin/bookings")
def admin_search_bookings(
    name: str = Query(default="", max_length=80, description="Customer name; blank lists all"),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Bookings of every travel group that has a customer matching the name."""
    try:
        bookings = search_bookings(name)
    except _DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load bookings from MySQL",
        ) from exc
    return {"bookings": bookings}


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
