"""Payment API endpoints: pay toward a booking and see what is left to pay."""

import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import quote_plus

import mysql.connector
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from app.core.security import get_or_create_csrf_token, verify_csrf_token
from app.core.templates import templates
from app.dependencies.auth import get_current_user, require_authenticated
from app.repositories.payment_repository import (
    PAYMENT_METHODS,
    BookingNotFoundError,
    BookingPayments,
    PaymentRejectedError,
    add_payment,
    get_booking_payments,
    list_bookings,
)
from app.repositories.user_repository import AuthenticatedUser

# Errors that mean "MySQL is unavailable or returned something unusable" (used by the edit routes too).
DB_ERRORS_FOR_EDIT = (mysql.connector.Error, KeyError, ValueError, InvalidOperation)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["payments"])


class PaymentCreate(BaseModel):
    booking_id: int = Field(gt=0, description="Booking being paid")
    payment_amount: Decimal = Field(gt=0, description="Amount to pay now")
    payment_method: str = Field(
        description="One of: " + ", ".join(PAYMENT_METHODS)
    )


def _check_may_see_booking(user: AuthenticatedUser, summary: BookingPayments) -> None:
    """Admins may see any booking; a customer only their own group's bookings."""
    if user.is_admin:
        return
    if user.group_id is None or user.group_id != summary.group_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This booking belongs to another travel group.",
        )


@router.get("/booking_payments/{booking_id}")
def booking_payments(
    booking_id: int,
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """What a booking costs, what has been paid, and the list of payments."""
    try:
        summary = get_booking_payments(booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except (mysql.connector.Error, KeyError, ValueError, InvalidOperation) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read payments from MySQL",
        ) from exc

    _check_may_see_booking(current_user, summary)
    return summary.as_dict()


@router.post("/make_payment", status_code=status.HTTP_201_CREATED)
def make_payment(
    payment: PaymentCreate,
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """Pay part or all of what is owed on a booking."""
    # Check who is asking before changing anything.
    try:
        summary = get_booking_payments(payment.booking_id)
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except (mysql.connector.Error, KeyError, ValueError, InvalidOperation) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read the booking from MySQL",
        ) from exc

    _check_may_see_booking(current_user, summary)

    try:
        updated = add_payment(
            booking_id=payment.booking_id,
            amount=payment.payment_amount,
            method=payment.payment_method,
        )
    except PaymentRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except mysql.connector.DatabaseError as exc:
        # The database's own date rule (a trigger) can still refuse the payment.
        if "PAYMENT_DATE" in str(exc):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A payment cannot be dated before the booking's invoice date.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not save the payment in MySQL",
        ) from exc

    return updated.as_dict()


@router.get("/api/my-trips")
def my_trips(
    current_user: AuthenticatedUser = Depends(require_authenticated),
) -> dict:
    """The signed-in customer's group's bookings, for the dashboard's trip list."""
    # An admin has no travel group of their own, so they have no trips.
    if current_user.group_id is None:
        return {"trips": []}
    try:
        lines = list_bookings(current_user.group_id)
    except (mysql.connector.Error, KeyError, ValueError, InvalidOperation) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load your trips from MySQL",
        ) from exc
    return {
        "trips": [
            {
                "booking_id": line.booking_id,
                "ship_name": line.ship_name,
                "start_date": line.start_date.isoformat(),
                "end_date": line.end_date.isoformat(),
                "nights": line.payments.nights,
                "balance": str(line.payments.balance),
            }
            for line in lines
        ]
    }


# --- the page a customer actually uses --------------------------------------


@router.get("/my-bookings", response_class=HTMLResponse, include_in_schema=False)
def my_bookings_page(
    request: Request,
    paid: str | None = None,
    updated: str | None = None,
    error: str | None = None,
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    """Every booking this customer's group has, with what is still owed on it."""
    if current_user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    # An admin has no travel group of their own, so they see every booking.
    group_id = None if current_user.is_admin else current_user.group_id

    bookings = []
    load_error = None
    if current_user.is_admin or group_id is not None:
        try:
            bookings = list_bookings(group_id)
        except (mysql.connector.Error, KeyError, ValueError, TypeError, InvalidOperation):
            # The details go to the server log; customers get a plain message.
            logger.exception(
                "Could not load bookings for /my-bookings. If this says 'Unknown column', "
                "your database is older than the code: run python -m app.database.migrate"
            )
            load_error = "We couldn't load your bookings just now. Please refresh the page in a moment."

    return templates.TemplateResponse(
        request=request,
        name="my_bookings.html",
        context={
            "current_user": current_user,
            "csrf_token": get_or_create_csrf_token(request),
            "bookings": bookings,
            "methods": PAYMENT_METHODS,
            "paid": paid,
            "updated": updated,
            "today": date.today(),
            "error": error,
            "load_error": load_error,
        },
    )


@router.post("/my-bookings/pay", include_in_schema=False)
def pay_from_page(
    request: Request,
    booking_id: int = Form(...),
    payment_amount: str = Form(default=""),
    payment_method: str = Form(default=""),
    csrf_token: str = Form(default=""),
    current_user: AuthenticatedUser | None = Depends(get_current_user),
):
    """Handle the Pay form. Same rules as the API, just with pages instead of JSON."""
    if current_user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    if not verify_csrf_token(request, csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )

    def back(**params: str) -> RedirectResponse:
        query = "&".join(f"{key}={quote_plus(value)}" for key, value in params.items())
        return RedirectResponse(
            url=f"/my-bookings?{query}", status_code=status.HTTP_303_SEE_OTHER
        )

    try:
        amount = Decimal(payment_amount.strip())
    except (InvalidOperation, AttributeError):
        return back(error="Enter a payment amount, for example 250.00")

    try:
        summary = get_booking_payments(booking_id)
    except BookingNotFoundError:
        return back(error=f"No booking with id {booking_id}.")
    except (mysql.connector.Error, KeyError, ValueError, InvalidOperation):
        return back(error="Could not reach the database. Is MySQL running?")

    _check_may_see_booking(current_user, summary)

    try:
        after = add_payment(
            booking_id=booking_id, amount=amount, method=payment_method
        )
    except PaymentRejectedError as exc:
        return back(error=str(exc))
    except mysql.connector.DatabaseError:
        return back(error="Could not save the payment. Please try again.")

    # Report the amount we just took, not the last row in the list: payments are
    # ordered by date, and an older booking can hold a payment dated later.
    return back(
        paid=f"Payment of ${amount:.2f} received for booking {booking_id}. "
        f"Balance is now ${after.balance}."
    )
