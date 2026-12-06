"""Let a customer change their own group's booking: another room, or different packages."""

import mysql.connector
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.routes.admin_bookings import BookingUpdate
from app.api.routes.payments import DB_ERRORS_FOR_EDIT, _check_may_see_booking
from app.core.security import verify_csrf_token
from app.dependencies.auth import require_authenticated
from app.repositories.admin_booking_repository import get_booking_edit_options, update_booking
from app.repositories.booking_repository import BookingRejectedError, TripNotFoundError
from app.repositories.payment_repository import BookingNotFoundError, get_booking_payments
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["bookings"])


def _own_booking(user: AuthenticatedUser, booking_id: int) -> None:
    """404 if there is no such booking, 403 if it belongs to another group."""
    try:
        summary = get_booking_payments(booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DB_ERRORS_FOR_EDIT as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Could not reach MySQL"
        ) from exc
    _check_may_see_booking(user, summary)


def _errors(call):
    try:
        return call()
    except (BookingNotFoundError, TripNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except BookingRejectedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DB_ERRORS_FOR_EDIT as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Could not reach MySQL"
        ) from exc


@router.get("/api/my-bookings/{booking_id}/edit-options")
def my_booking_edit_options(
    booking_id: int,
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """The room and packages of one of your bookings, and what you could change them to."""
    _own_booking(current_user, booking_id)
    return _errors(lambda: get_booking_edit_options(booking_id))


@router.put("/api/my-bookings/{booking_id}")
def my_booking_update(
    booking_id: int,
    change: BookingUpdate,
    request: Request,
    x_csrf_token: str | None = Header(default=None),
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """Change your booking's room and packages. If you have paid more than the new total,
    the difference is refunded automatically. The page sends its CSRF token in a header."""
    if not verify_csrf_token(request, x_csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing CSRF token."
        )
    _own_booking(current_user, booking_id)
    return _errors(
        lambda: update_booking(
            booking_id,
            change.stateroom_id,
            [(p.customer_id, p.package_id) for p in change.packages],
        )
    )
