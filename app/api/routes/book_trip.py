"""Book a trip: the JSON API used by the booking panel (app/static/trip-booking.js).

* A signed-in customer books for their own travel group, from Book a cruise.
* An admin books for any group, from Manage cruise trips or Book a cruise.

Either way the stateroom price is the trip's nightly price for that kind of
room (set when the trip was created), and packages are chosen per traveler.
The booking then appears on /my-bookings, where the customer pays.
"""

from decimal import InvalidOperation

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies.auth import require_authenticated
from app.repositories.booking_repository import (
    BookingRejectedError,
    TripNotFoundError,
    create_booking,
    get_booking_options,
)
from app.repositories.payment_repository import get_booking_payments
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["bookings"])

DB_ERRORS = (mysql.connector.Error, KeyError, ValueError, InvalidOperation)


class PackageChoice(BaseModel):
    customer_id: int = Field(gt=0, description="Traveler in the group")
    package_id: int = Field(gt=0, description="Package they want")


class BookingCreate(BaseModel):
    trip_id: int = Field(gt=0)
    stateroom_id: int = Field(gt=0)
    group_id: int | None = Field(
        default=None, gt=0,
        description="Admins: the customer's travel group. Customers: leave out "
        "(it is always your own group).",
    )
    packages: list[PackageChoice] = Field(default_factory=list)


def _group_for(user: AuthenticatedUser, requested: int | None) -> int | None:
    """Which group this request may book for. Customers: only their own."""
    if user.is_admin:
        return requested
    if user.group_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has no travel group, so it can't book trips.",
        )
    if requested is not None and requested != user.group_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only book for your own travel group.",
        )
    return int(user.group_id)


@router.get("/book_trip/{trip_id}/options")
def booking_options(
    trip_id: int,
    group_id: int | None = None,
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """Free rooms on the trip with their nightly prices, and every package.

    Customers also get their own group's travelers. Admins get every travel
    group, plus that group's travelers when they pass `group_id`.
    """
    group = _group_for(current_user, group_id)
    try:
        options = get_booking_options(trip_id, group, include_groups=current_user.is_admin)
    except TripNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BookingRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read booking options from MySQL",
        ) from exc
    return options.as_dict()


@router.post("/book_trip", status_code=status.HTTP_201_CREATED)
def book_trip(
    booking: BookingCreate,
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """Book a stateroom on a trip for a group, with each traveler's packages.

    Returns the new booking's charges from the payments code, so the numbers are
    exactly what /my-bookings and /booking_payments will show.
    """
    group = _group_for(current_user, booking.group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Choose the customer's travel group (group_id).",
        )
    try:
        booking_id = create_booking(
            group_id=group,
            trip_id=booking.trip_id,
            stateroom_id=booking.stateroom_id,
            packages=[(p.customer_id, p.package_id) for p in booking.packages],
        )
        summary = get_booking_payments(booking_id)
    except TripNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BookingRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DB_ERRORS as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the booking in MySQL",
        ) from exc
    return summary.as_dict()
