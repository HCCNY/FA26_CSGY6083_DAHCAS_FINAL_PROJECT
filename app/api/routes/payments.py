"""Payment API endpoints: pay toward a booking and see what is left to pay."""

from decimal import Decimal, InvalidOperation

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.dependencies.auth import require_authenticated
from app.repositories.payment_repository import (
    PAYMENT_METHODS,
    BookingNotFoundError,
    BookingPayments,
    PaymentRejectedError,
    add_payment,
    get_booking_payments,
)
from app.repositories.user_repository import AuthenticatedUser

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
