"""Payments against a booking, and refunds (ADH_TRANSACTION).

Money rules, all taken from sql/schema.sql and the Part 1 design:

  nights            = END_DATE - START_DATE of the booking's trip
  stateroom charge  = nights x STATEROOM_PRICE_PER_NIGHT
  package charge    = for every package a customer on this booking bought,
                      RATE x nights if the package is priced per night ('N'),
                      or RATE once if it is priced per trip ('T')
  total due         = stateroom charge + package charge
  balance           = total due - everything already paid

A booking can be paid in several parts, so a payment is accepted only when it
is positive and no larger than the balance.
"""

import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import mysql.connector

from app.database.session import db_cursor, db_transaction, decode_db_value

# MySQL tells us a transaction was chosen as a deadlock victim (1213) or waited
# too long for a row lock (1205). Both are safe to try once more.
RETRYABLE_ERRNOS = (1213, 1205)
RETRY_DELAY_SECONDS = 0.05

CENTS = Decimal("0.01")

PAYMENT_METHODS = (
    "Credit Card",
    "Debit Card",
    "Apple Pay",
    "PayPal",
    "Gift Card",
    "Bank Transfer",
)


class BookingNotFoundError(Exception):
    """No booking with that id."""


class PaymentRejectedError(Exception):
    """The payment is not allowed (bad amount, bad method, or bad date)."""


@dataclass(frozen=True)
class Payment:
    transaction_id: int
    payment_date: date
    payment_amount: Decimal  # always 0 or more; transaction_type says which way the money went
    payment_method: str
    transaction_type: str = "PAYMENT"  # "PAYMENT" (money in) or "REFUND" (money back out)


@dataclass(frozen=True)
class BookingPayments:
    """Everything the payments page needs about one booking."""

    booking_id: int
    group_id: int
    invoice_date: date
    nights: int
    stateroom_charge: Decimal
    package_charge: Decimal
    total_due: Decimal
    total_paid: Decimal
    balance: Decimal
    payments: list[Payment]

    def as_dict(self) -> dict:
        return {
            "booking_id": self.booking_id,
            "nights": self.nights,
            "stateroom_charge": str(self.stateroom_charge),
            "package_charge": str(self.package_charge),
            "total_due": str(self.total_due),
            "total_paid": str(self.total_paid),
            "balance": str(self.balance),
            "payments": [
                {
                    "transaction_id": p.transaction_id,
                    "payment_date": p.payment_date.isoformat(),
                    "payment_amount": str(p.payment_amount),
                    "payment_method": p.payment_method,
                    "transaction_type": p.transaction_type,
                }
                for p in self.payments
            ],
        }


def money(value) -> Decimal:
    """Turn any number MySQL gives us into a Decimal rounded to cents."""
    return Decimal(str(value)).quantize(CENTS)


# --- the individual queries -------------------------------------------------
# Every one of them uses %s placeholders, never string formatting, so a value
# typed by a user can never become part of the SQL command.

_SELECT_BOOKING = """
    SELECT GROUP_ID, INVOICE_DATE, STATEROOM_PRICE_PER_NIGHT, TRIP_ID
    FROM ADH_BOOKING
    WHERE BOOKING_ID = %s
"""

_SELECT_NIGHTS = """
    SELECT DATEDIFF(END_DATE, START_DATE)
    FROM ADH_TRIP
    WHERE TRIP_ID = %s
"""

_SELECT_PACKAGES = """
    SELECT p.RATE, p.RATE_TYPE
    FROM ADH_PACKAGE_BOOKED pb
    JOIN ADH_PACKAGE p ON p.PACKAGE_ID = pb.PACKAGE_ID
    WHERE pb.BOOKING_ID = %s
"""

_SELECT_PAID = """
    SELECT COALESCE(SUM(CASE WHEN TRANSACTION_TYPE = 'REFUND'
                             THEN -PAYMENT_AMOUNT ELSE PAYMENT_AMOUNT END), 0)
    FROM ADH_TRANSACTION
    WHERE BOOKING_ID = %s
"""

_SELECT_PAYMENTS = """
    SELECT TRANSACTION_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, TRANSACTION_TYPE
    FROM ADH_TRANSACTION
    WHERE BOOKING_ID = %s
    ORDER BY PAYMENT_DATE, TRANSACTION_ID
"""

_INSERT_PAYMENT = """
    INSERT INTO ADH_TRANSACTION (PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, BOOKING_ID)
    VALUES (%s, %s, %s, %s)
"""


def _read_booking(cursor, booking_id: int, *, lock: bool) -> dict:
    """Read one booking. With lock=True the row is held until the transaction ends."""
    sql = _SELECT_BOOKING + (" FOR UPDATE" if lock else "")
    cursor.execute(sql, (int(booking_id),))
    row = cursor.fetchone()
    cursor.fetchall()  # make sure nothing is left unread on the connection
    if row is None:
        raise BookingNotFoundError(f"No booking with id {booking_id}.")
    return {
        "group_id": int(row[0]),
        "invoice_date": row[1],
        "price_per_night": money(row[2]),
        "trip_id": int(row[3]),
    }


def _read_charges(cursor, booking_id: int, booking: dict) -> tuple[int, Decimal, Decimal]:
    """Work out nights, the stateroom charge and the package charge."""
    cursor.execute(_SELECT_NIGHTS, (booking["trip_id"],))
    nights_row = cursor.fetchone()
    cursor.fetchall()
    nights = int(nights_row[0]) if nights_row and nights_row[0] is not None else 0

    stateroom_charge = money(booking["price_per_night"] * nights)

    cursor.execute(_SELECT_PACKAGES, (int(booking_id),))
    package_charge = Decimal("0.00")
    for rate, rate_type in cursor.fetchall():
        kind = str(decode_db_value(rate_type)).upper()
        # 'N' is charged for every night of the trip; 'T' is a one-off trip price.
        package_charge += money(rate) * nights if kind == "N" else money(rate)

    return nights, stateroom_charge, money(package_charge)


def _read_total_paid(cursor, booking_id: int) -> Decimal:
    cursor.execute(_SELECT_PAID, (int(booking_id),))
    row = cursor.fetchone()
    cursor.fetchall()
    return money(row[0] if row and row[0] is not None else 0)


def _read_payments(cursor, booking_id: int) -> list[Payment]:
    cursor.execute(_SELECT_PAYMENTS, (int(booking_id),))
    return [
        Payment(
            transaction_id=int(r[0]),
            payment_date=r[1],
            payment_amount=money(r[2]),
            payment_method=str(decode_db_value(r[3])),
            transaction_type=str(decode_db_value(r[4])),
        )
        for r in cursor.fetchall()
    ]


def _summarize(cursor, booking_id: int, booking: dict, *, with_list: bool) -> BookingPayments:
    nights, stateroom_charge, package_charge = _read_charges(cursor, booking_id, booking)
    total_due = money(stateroom_charge + package_charge)
    total_paid = _read_total_paid(cursor, booking_id)
    payments = _read_payments(cursor, booking_id) if with_list else []
    return BookingPayments(
        booking_id=int(booking_id),
        group_id=booking["group_id"],
        invoice_date=booking["invoice_date"],
        nights=nights,
        stateroom_charge=stateroom_charge,
        package_charge=package_charge,
        total_due=total_due,
        total_paid=total_paid,
        balance=money(total_due - total_paid),
        payments=payments,
    )


def get_booking_payments(booking_id: int) -> BookingPayments:
    """Read-only: what is owed on a booking and what has been paid so far."""
    with db_cursor() as cursor:
        booking = _read_booking(cursor, booking_id, lock=False)
        return _summarize(cursor, booking_id, booking, with_list=True)


def _retry_on_deadlock(operation, attempts: int = 2):
    """Run operation(); if MySQL reports a deadlock, roll back and try once more.

    Two people paying the same booking at the same moment can make MySQL pick one
    transaction and cancel it. Nothing of the cancelled one was saved, so simply
    running it again is safe.
    """
    for attempt in range(attempts):
        try:
            return operation()
        except mysql.connector.Error as exc:
            last_attempt = attempt == attempts - 1
            if getattr(exc, "errno", None) not in RETRYABLE_ERRNOS or last_attempt:
                raise
            time.sleep(RETRY_DELAY_SECONDS)
    raise AssertionError("unreachable")


def add_payment(
    *,
    booking_id: int,
    amount: Decimal,
    method: str,
    payment_date: date | None = None,
) -> BookingPayments:
    """Record one payment against a booking, inside a single database transaction.

    The booking row is locked first with SELECT ... FOR UPDATE. Anyone else paying
    the same booking has to wait at that line until we commit, so two payments can
    never both be checked against the same old balance and together overshoot it.
    Every booking is locked in the same way and in the same order, which is what
    keeps deadlocks rare; if one happens anyway we retry once.
    """
    amount = money(amount)
    if method not in PAYMENT_METHODS:
        raise PaymentRejectedError(
            "Payment method must be one of: " + ", ".join(PAYMENT_METHODS) + "."
        )
    if amount <= Decimal("0.00"):
        raise PaymentRejectedError("Payment amount must be greater than zero.")

    when = payment_date or date.today()

    def operation() -> BookingPayments:
        with db_transaction() as cursor:
            booking = _read_booking(cursor, booking_id, lock=True)  # lock held to commit

            if when < booking["invoice_date"]:
                # The ADH_TRANSACTION trigger refuses this too; saying it here gives
                # a clear message instead of a raw database error.
                raise PaymentRejectedError(
                    "A payment cannot be dated before the booking's invoice date "
                    f"({booking['invoice_date'].isoformat()})."
                )

            before = _summarize(cursor, booking_id, booking, with_list=False)
            if before.balance <= Decimal("0.00"):
                raise PaymentRejectedError("This booking is already paid in full.")
            if amount > before.balance:
                raise PaymentRejectedError(
                    f"Payment of {amount} is more than the outstanding balance of "
                    f"{before.balance}."
                )

            cursor.execute(_INSERT_PAYMENT, (when, str(amount), method, int(booking_id)))
            return _summarize(cursor, booking_id, booking, with_list=True)

    return _retry_on_deadlock(operation)


# --- listing bookings for the payments page ---------------------------------

_SELECT_GROUP_BOOKINGS = """
    SELECT b.BOOKING_ID, t.START_DATE, t.END_DATE, s.SHIP_NAME
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    WHERE b.GROUP_ID = %s
    ORDER BY t.START_DATE, b.BOOKING_ID
"""

_SELECT_ALL_BOOKINGS = """
    SELECT b.BOOKING_ID, t.START_DATE, t.END_DATE, s.SHIP_NAME
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    ORDER BY t.START_DATE, b.BOOKING_ID
"""


@dataclass(frozen=True)
class BookingLine:
    """One row on the payments page: the trip, plus what is owed on it."""

    booking_id: int
    start_date: date
    end_date: date
    ship_name: str
    payments: BookingPayments


def list_bookings(group_id: int | None) -> list[BookingLine]:
    """Bookings for one travel group, or every booking when group_id is None (admin)."""
    with db_cursor() as cursor:
        if group_id is None:
            cursor.execute(_SELECT_ALL_BOOKINGS, ())
        else:
            cursor.execute(_SELECT_GROUP_BOOKINGS, (int(group_id),))
        rows = [
            (
                int(r[0]),
                r[1],
                r[2],
                str(decode_db_value(r[3])),
            )
            for r in cursor.fetchall()
        ]

    return [
        BookingLine(
            booking_id=booking_id,
            start_date=start_date,
            end_date=end_date,
            ship_name=ship_name,
            payments=get_booking_payments(booking_id),
        )
        for booking_id, start_date, end_date, ship_name in rows
    ]
