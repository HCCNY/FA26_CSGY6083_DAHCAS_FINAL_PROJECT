"""Admin booking management: find a customer's bookings and cancel one."""

from decimal import Decimal

from app.database.session import db_cursor, db_transaction, decode_db_value
from app.repositories.payment_repository import BookingNotFoundError, get_booking_payments

# A booking belongs to a travel group, so searching by a customer's name finds
# every booking of that customer's group. An empty search lists every booking.
# Values are always passed as %s placeholders, never formatted into the SQL.
_SEARCH_BOOKINGS = """
    SELECT b.BOOKING_ID, b.INVOICE_DATE, b.GROUP_ID, b.STATEROOM_ID,
           t.START_DATE, t.END_DATE, s.SHIP_NAME, st.SR_TYPE_NAME
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    JOIN ADH_STATEROOM sr ON sr.STATEROOM_ID = b.STATEROOM_ID
    JOIN ADH_STATEROOM_TYPE st ON st.SR_TYPE_ID = sr.SR_TYPE_ID
    WHERE %s = '' OR b.GROUP_ID IN (
        SELECT c.GROUP_ID FROM ADH_CUSTOMER c
        WHERE CONCAT(c.F_NAME, ' ', c.L_NAME) LIKE %s
           OR CONCAT(c.L_NAME, ' ', c.F_NAME) LIKE %s
           OR CONCAT(c.L_NAME, ', ', c.F_NAME) LIKE %s
    )
    ORDER BY t.START_DATE, b.BOOKING_ID
"""

_SELECT_TRAVELERS = """
    SELECT F_NAME, L_NAME FROM ADH_CUSTOMER WHERE GROUP_ID = %s
    ORDER BY CUSTOMER_ID
"""

_LOCK_BOOKING = "SELECT BOOKING_ID FROM ADH_BOOKING WHERE BOOKING_ID = %s FOR UPDATE"
_SUM_PAID = "SELECT COALESCE(SUM(PAYMENT_AMOUNT), 0) FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
_COUNT_PAID = "SELECT COUNT(*) FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
_DELETE_PAYMENTS = "DELETE FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
_DELETE_BOOKING = "DELETE FROM ADH_BOOKING WHERE BOOKING_ID = %s"


def _like_pattern(text: str) -> str:
    """'%text%' with LIKE's own wildcards in the text made literal."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_bookings(name: str) -> list[dict]:
    """Bookings whose travel group has a customer matching name (all if blank)."""
    name = " ".join(name.split())
    pattern = _like_pattern(name)
    with db_cursor() as cursor:
        cursor.execute(_SEARCH_BOOKINGS, (name, pattern, pattern, pattern))
        rows = cursor.fetchall()
        bookings = []
        travelers: dict[int, list[str]] = {}
        for r in rows:
            group_id = int(r[2])
            if group_id not in travelers:
                cursor.execute(_SELECT_TRAVELERS, (group_id,))
                travelers[group_id] = [
                    f"{decode_db_value(f)} {decode_db_value(l)}"
                    for f, l in cursor.fetchall()
                ]
            bookings.append(
                {
                    "booking_id": int(r[0]),
                    "invoice_date": r[1].isoformat(),
                    "group_id": group_id,
                    "stateroom_id": int(r[3]),
                    "start_date": r[4].isoformat(),
                    "end_date": r[5].isoformat(),
                    "ship_name": str(decode_db_value(r[6])),
                    "room_type": str(decode_db_value(r[7])),
                    "travelers": travelers[group_id],
                }
            )

    for booking in bookings:
        summary = get_booking_payments(booking["booking_id"])
        booking.update(
            nights=summary.nights,
            total_due=str(summary.total_due),
            total_paid=str(summary.total_paid),
            balance=str(summary.balance),
        )
    return bookings


def cancel_booking(booking_id: int) -> dict:
    """Delete a booking, its package selections and its payments, all or nothing.

    Package selections go with the booking (the schema cascades). Payments are
    blocked by the schema, so they are removed explicitly in the same
    transaction. The amount paid is returned so the admin knows what to refund.
    """
    with db_transaction() as cursor:
        cursor.execute(_LOCK_BOOKING, (int(booking_id),))
        row = cursor.fetchone()
        cursor.fetchall()
        if row is None:
            raise BookingNotFoundError(f"No booking with id {booking_id}.")

        cursor.execute(_SUM_PAID, (int(booking_id),))
        paid = Decimal(str(cursor.fetchone()[0]))
        cursor.execute(_COUNT_PAID, (int(booking_id),))
        payments_removed = int(cursor.fetchone()[0])

        cursor.execute(_DELETE_PAYMENTS, (int(booking_id),))
        cursor.execute(_DELETE_BOOKING, (int(booking_id),))

    return {
        "booking_id": int(booking_id),
        "refund_due": str(paid.quantize(Decimal("0.01"))),
        "payments_removed": payments_removed,
    }
