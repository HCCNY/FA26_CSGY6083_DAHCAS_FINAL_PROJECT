"""Admin booking management: find a customer's bookings and cancel one."""

import re
from datetime import date
from datetime import date
from decimal import Decimal

import mysql.connector

from app.database.session import db_cursor, db_transaction, decode_db_value
from app.repositories.booking_repository import (
    MYSQL_DUPLICATE_ENTRY_ERRNO,
    BookingRejectedError,
    get_booking_options,
)
from app.repositories.payment_repository import BookingNotFoundError, get_booking_payments

PAGE_SIZE = 20
STATUSES = ("all", "upcoming", "past")
PAYMENTS = ("all", "unpaid", "paid")
BOOKED_WITHIN_DAYS = (0, 7, 30, 90)  # 0 = any time
SORTS = ("default", "trip_asc", "trip_desc", "booked_desc", "balance_desc")

# A booking belongs to a travel group, so searching by a customer's name finds
# every booking of that customer's group. Searching by ship name finds every
# booking on that ship. An empty search matches every booking.
# Values are always passed as %s placeholders, never formatted into the SQL.
# The only text joined into the SQL is the fixed status/order snippets below,
# chosen from this table, never from user input.
_FROM_WHERE = """
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    JOIN ADH_STATEROOM sr ON sr.STATEROOM_ID = b.STATEROOM_ID
    JOIN ADH_STATEROOM_TYPE st ON st.SR_TYPE_ID = sr.SR_TYPE_ID
    WHERE (%s = '' OR s.SHIP_NAME LIKE %s OR b.GROUP_ID IN (
        SELECT c.GROUP_ID FROM ADH_CUSTOMER c
        WHERE CONCAT(c.F_NAME, ' ', c.L_NAME) LIKE %s
           OR CONCAT(c.L_NAME, ' ', c.F_NAME) LIKE %s
           OR CONCAT(c.L_NAME, ', ', c.F_NAME) LIKE %s
    ) OR b.BOOKING_ID = %s)
"""

# upcoming = hasn't finished sailing yet; past = already finished.
_STATUS_SQL = {
    "all": "",
    "upcoming": " AND t.END_DATE >= CURDATE()",
    "past": " AND t.END_DATE < CURDATE()",
}

# What is still owed on a booking, worked out in SQL so it can filter and sort a
# page of results. Same rules as payment_repository: the room costs nights x
# price; a package costs its rate x nights if per night ('N'), else once ('T').
_NIGHTS = "DATEDIFF(t.END_DATE, t.START_DATE)"
_BALANCE_SQL = f"""(
    {_NIGHTS} * b.STATEROOM_PRICE_PER_NIGHT
    + COALESCE((SELECT SUM(p.RATE * IF(p.RATE_TYPE = 'N', {_NIGHTS}, 1))
                FROM ADH_PACKAGE_BOOKED pb
                JOIN ADH_PACKAGE p ON p.PACKAGE_ID = pb.PACKAGE_ID
                WHERE pb.BOOKING_ID = b.BOOKING_ID), 0)
    - COALESCE((SELECT SUM(CASE WHEN x.TRANSACTION_TYPE = 'REFUND'
                                THEN -x.PAYMENT_AMOUNT ELSE x.PAYMENT_AMOUNT END)
                FROM ADH_TRANSACTION x
                WHERE x.BOOKING_ID = b.BOOKING_ID), 0)
)"""
_PAYMENT_SQL = {
    "all": "",
    "unpaid": f" AND {_BALANCE_SQL} > 0",
    "paid": f" AND {_BALANCE_SQL} <= 0",
}

_ORDER_SQL = {
    "trip_asc": " ORDER BY t.START_DATE, b.BOOKING_ID",
    "trip_desc": " ORDER BY t.START_DATE DESC, b.BOOKING_ID DESC",
    "booked_desc": " ORDER BY b.INVOICE_DATE DESC, b.BOOKING_ID DESC",
    "balance_desc": f" ORDER BY {_BALANCE_SQL} DESC, b.BOOKING_ID DESC",
}
# With no sort chosen: upcoming trips soonest first, everything else newest first.
_DEFAULT_SORT = {"all": "trip_desc", "upcoming": "trip_asc", "past": "trip_desc"}

_SELECT_COLUMNS = """
    SELECT b.BOOKING_ID, b.INVOICE_DATE, b.GROUP_ID, b.STATEROOM_ID,
           t.START_DATE, t.END_DATE, s.SHIP_NAME, st.SR_TYPE_NAME
"""
_COUNT_COLUMNS = "SELECT COUNT(*)"

_SELECT_TRAVELERS = """
    SELECT F_NAME, L_NAME FROM ADH_CUSTOMER WHERE GROUP_ID = %s
    ORDER BY CUSTOMER_ID
"""

_LOCK_BOOKING = "SELECT BOOKING_ID FROM ADH_BOOKING WHERE BOOKING_ID = %s FOR UPDATE"
# What the customer has paid net of any refunds already made.
_SUM_PAID = (
    "SELECT COALESCE(SUM(CASE WHEN TRANSACTION_TYPE = 'REFUND' "
    "THEN -PAYMENT_AMOUNT ELSE PAYMENT_AMOUNT END), 0) FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
)
_COUNT_PAID = "SELECT COUNT(*) FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
_DELETE_PAYMENTS = "DELETE FROM ADH_TRANSACTION WHERE BOOKING_ID = %s"
_DELETE_BOOKING = "DELETE FROM ADH_BOOKING WHERE BOOKING_ID = %s"


# "Booking 1023", "booking #1023", "#1023" or just "1023" find booking 1023.
_BOOKING_NUMBER = re.compile(r"^(?:booking\s*#?\s*|#\s*)?(\d{1,9})$", re.IGNORECASE)


def _booking_number(text: str) -> int:
    """The booking number the text asks for, or -1 (matches nothing) if it isn't one."""
    match = _BOOKING_NUMBER.match(text.strip())
    return int(match.group(1)) if match else -1


def _like_pattern(text: str) -> str:
    """'%text%' with LIKE's own wildcards in the text made literal."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_bookings(
    name: str,
    status: str = "all",
    page: int = 1,
    *,
    payment: str = "all",
    start_from: date | None = None,
    start_to: date | None = None,
    booked_within: int = 0,
    sort: str = "default",
) -> dict:
    """One page (PAGE_SIZE) of bookings matching the search text and filters.

    Returns the bookings plus total, page and pages so the page can show a pager.
    """
    if status not in STATUSES:
        raise ValueError(f"Unknown status filter: {status!r}")
    if payment not in PAYMENTS:
        raise ValueError(f"Unknown payment filter: {payment!r}")
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort!r}")
    if booked_within not in BOOKED_WITHIN_DAYS:
        raise ValueError(f"Unknown booked-within value: {booked_within!r}")

    name = " ".join(name.split())
    pattern = _like_pattern(name)
    params: list = [name, pattern, pattern, pattern, pattern, _booking_number(name)]

    # Fixed SQL snippets only; every user value goes in through params.
    where = _STATUS_SQL[status] + _PAYMENT_SQL[payment]
    if start_from is not None:
        where += " AND t.START_DATE >= %s"
        params.append(start_from)
    if start_to is not None:
        where += " AND t.START_DATE <= %s"
        params.append(start_to)
    if booked_within:
        where += " AND b.INVOICE_DATE >= DATE_SUB(CURDATE(), INTERVAL %s DAY)"
        params.append(int(booked_within))
    order = _ORDER_SQL[_DEFAULT_SORT[status] if sort == "default" else sort]
    match = tuple(params)

    with db_cursor() as cursor:
        cursor.execute(_COUNT_COLUMNS + _FROM_WHERE + where, match)
        total = int(cursor.fetchone()[0])
        cursor.fetchall()
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(1, int(page)), pages)

        cursor.execute(
            _SELECT_COLUMNS + _FROM_WHERE + where + order + " LIMIT %s OFFSET %s",
            match + (PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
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
    return {"bookings": bookings, "total": total, "page": page, "pages": pages}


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


# --- editing a booking ---------------------------------------------------------

_SELECT_BOOKING_FOR_EDIT = """
    SELECT b.TRIP_ID, b.GROUP_ID, b.STATEROOM_ID, b.STATEROOM_PRICE_PER_NIGHT,
           sr.SR_TYPE_ID, st.SR_TYPE_NAME, cp.CS_PART_NAME
    FROM ADH_BOOKING b
    JOIN ADH_STATEROOM sr ON sr.STATEROOM_ID = b.STATEROOM_ID
    JOIN ADH_STATEROOM_TYPE st ON st.SR_TYPE_ID = sr.SR_TYPE_ID
    JOIN ADH_CRUISE_SHIP_PART cp ON cp.CS_PART_ID = sr.CS_PART_ID
    WHERE b.BOOKING_ID = %s
"""

_SELECT_SELECTED_PACKAGES = """
    SELECT CUSTOMER_ID, PACKAGE_ID FROM ADH_PACKAGE_BOOKED
    WHERE BOOKING_ID = %s ORDER BY CUSTOMER_ID, PACKAGE_ID
"""


def get_booking_edit_options(booking_id: int) -> dict:
    """What an admin can change on a booking: free rooms (plus its own), packages, travelers,
    and what is selected now. Only for trips that haven't sailed."""
    with db_cursor() as cursor:
        cursor.execute(_SELECT_BOOKING_FOR_EDIT, (int(booking_id),))
        row = cursor.fetchone()
        cursor.fetchall()
        if row is None:
            raise BookingNotFoundError(f"No booking with id {booking_id}.")
        trip_id, group_id = int(row[0]), int(row[1])
        current = {
            "stateroom_id": int(row[2]),
            "price_per_night": str(Decimal(str(row[3])).quantize(Decimal("0.01"))),
            "type_name": str(decode_db_value(row[5])),
            "ship_part": str(decode_db_value(row[6])),
            "is_current": True,
        }
        cursor.execute(_SELECT_SELECTED_PACKAGES, (int(booking_id),))
        selected = [
            {"customer_id": int(r[0]), "package_id": int(r[1])} for r in cursor.fetchall()
        ]

    # Same lists the customer's booking panel uses (raises BookingRejectedError if sailed).
    options = get_booking_options(trip_id, group_id).as_dict()
    rooms = [current] + [
        {k: r[k] for k in ("stateroom_id", "type_name", "ship_part", "price_per_night")}
        for r in options["rooms"]
    ]
    return {
        "booking_id": int(booking_id),
        "trip_id": trip_id,
        "group_id": group_id,
        "ship_name": options["ship_name"],
        "start_date": options["start_date"],
        "end_date": options["end_date"],
        "nights": options["nights"],
        "rooms": rooms,
        "packages": options["packages"],
        "travelers": options["travelers"],
        "selected": selected,
    }


_OWED_AND_PAID = (
    "SELECT DATEDIFF(t.END_DATE, t.START_DATE) * b.STATEROOM_PRICE_PER_NIGHT "
    "+ COALESCE((SELECT SUM(p.RATE * IF(p.RATE_TYPE = 'N', DATEDIFF(t.END_DATE, t.START_DATE), 1)) "
    "FROM ADH_PACKAGE_BOOKED pb JOIN ADH_PACKAGE p ON p.PACKAGE_ID = pb.PACKAGE_ID "
    "WHERE pb.BOOKING_ID = b.BOOKING_ID), 0), "
    "COALESCE((SELECT SUM(CASE WHEN x.TRANSACTION_TYPE = 'REFUND' "
    "THEN -x.PAYMENT_AMOUNT ELSE x.PAYMENT_AMOUNT END) FROM ADH_TRANSACTION x "
    "WHERE x.BOOKING_ID = b.BOOKING_ID), 0) "
    "FROM ADH_BOOKING b JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID WHERE b.BOOKING_ID = %s"
)


def _refund_overpayment(cursor, booking_id: int) -> Decimal:
    """Refund whatever the customer has paid beyond the booking's current total.

    Runs inside the caller's transaction, so it sees the booking as just changed and
    commits or rolls back together with it. Returns the amount refunded (0 if none).
    """
    cursor.execute(_OWED_AND_PAID, (int(booking_id),))
    total_due, paid = cursor.fetchone()
    cursor.fetchall()
    extra = Decimal(str(paid)) - Decimal(str(total_due))
    if extra <= 0:
        return Decimal("0.00")

    # Back to the way the customer last paid.
    cursor.execute(
        "SELECT PAYMENT_METHOD FROM ADH_TRANSACTION WHERE BOOKING_ID = %s "
        "AND TRANSACTION_TYPE = 'PAYMENT' ORDER BY PAYMENT_DATE DESC, TRANSACTION_ID DESC LIMIT 1",
        (int(booking_id),),
    )
    row = cursor.fetchone()
    cursor.fetchall()
    if row is None:  # nothing was ever paid, so nothing can be overpaid
        return Decimal("0.00")
    cursor.execute(
        "INSERT INTO ADH_TRANSACTION "
        "(PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, TRANSACTION_TYPE, BOOKING_ID) "
        "VALUES (CURDATE(), %s, %s, 'REFUND', %s)",
        (str(extra.quantize(Decimal("0.01"))), decode_db_value(row[0]), int(booking_id)),
    )
    return extra


def update_booking(booking_id: int, stateroom_id: int, packages: list[tuple[int, int]]) -> dict:
    """Change a booking's stateroom and/or its packages, all or nothing.

    - Only for trips that haven't sailed.
    - A different room must be on the trip's ship, free, and priced on this trip.
      Moving to another room of the same kind keeps the nightly price the booking
      was made at; a different kind takes the trip's current price for that kind.
    - The package list replaces the old one. Packages are per traveler, so each
      customer must be in the booking's group.
    The invoice date and earlier payments stay as they are, so the balance can change.
    If the new total is less than what the customer has paid, the difference is
    refunded automatically: a REFUND row is added to ADH_TRANSACTION in the same
    transaction as the change, back to the method of their latest payment.

    Locking (held until the transaction commits; plain reads elsewhere never wait):
    - the booking row: FOR UPDATE (exclusive), so two saves of it run one after the other;
    - the rows it only checks (the new stateroom and its price, the group's members,
      the packages): LOCK IN SHARE MODE, so nobody can change them mid-save, while
      other transactions can still read and share-lock them too.
    """
    bid = int(booking_id)
    choices = sorted({(int(c), int(p)) for c, p in packages})
    try:
        with db_transaction() as cursor:
            cursor.execute(_SELECT_BOOKING_FOR_EDIT + " FOR UPDATE", (bid,))
            row = cursor.fetchone()
            cursor.fetchall()
            if row is None:
                raise BookingNotFoundError(f"No booking with id {booking_id}.")
            trip_id, group_id = int(row[0]), int(row[1])
            old_room, old_price, old_type = int(row[2]), Decimal(str(row[3])), int(row[4])

            cursor.execute("SELECT START_DATE, SHIP_ID FROM ADH_TRIP WHERE TRIP_ID = %s", (trip_id,))
            trip = cursor.fetchone()
            cursor.fetchall()
            start = trip[0].date() if hasattr(trip[0], "date") else trip[0]
            if start < date.today():
                raise BookingRejectedError("This trip has already sailed, so its bookings can't be edited.")

            if int(stateroom_id) != old_room:
                cursor.execute(
                    "SELECT r.SHIP_ID, r.SR_TYPE_ID, price.PRICE_PER_NIGHT FROM ADH_STATEROOM r "
                    "LEFT JOIN ADH_TRIP_ROOM_PRICE price "
                    "ON price.TRIP_ID = %s AND price.SR_TYPE_ID = r.SR_TYPE_ID "
                    "WHERE r.STATEROOM_ID = %s LOCK IN SHARE MODE",
                    (trip_id, int(stateroom_id)),
                )
                room = cursor.fetchone()
                cursor.fetchall()
                if room is None:
                    raise BookingRejectedError(f"No stateroom with id {stateroom_id}.")
                if int(room[0]) != int(trip[1]):
                    raise BookingRejectedError("That stateroom is not on this trip's ship.")
                if room[2] is None:
                    raise BookingRejectedError("This kind of room has no price on this trip yet.")
                cursor.execute(
                    "SELECT BOOKING_ID FROM ADH_BOOKING WHERE TRIP_ID = %s AND STATEROOM_ID = %s",
                    (trip_id, int(stateroom_id)),
                )
                taken = cursor.fetchone()
                cursor.fetchall()
                if taken is not None:
                    raise BookingRejectedError("That stateroom is already booked for this trip.")
                new_price = old_price if int(room[1]) == old_type else Decimal(str(room[2]))
                cursor.execute(
                    "UPDATE ADH_BOOKING SET STATEROOM_ID = %s, STATEROOM_PRICE_PER_NIGHT = %s "
                    "WHERE BOOKING_ID = %s",
                    (int(stateroom_id), str(new_price), bid),
                )

            if choices:
                cursor.execute(
                    "SELECT CUSTOMER_ID FROM ADH_CUSTOMER WHERE GROUP_ID = %s LOCK IN SHARE MODE",
                    (group_id,),
                )
                members = {int(r[0]) for r in cursor.fetchall()}
                cursor.execute("SELECT PACKAGE_ID FROM ADH_PACKAGE LOCK IN SHARE MODE", ())
                package_ids = {int(r[0]) for r in cursor.fetchall()}
                for customer_id, package_id in choices:
                    if customer_id not in members:
                        raise BookingRejectedError("Packages can only be added for travelers in this booking's group.")
                    if package_id not in package_ids:
                        raise BookingRejectedError(f"No package with id {package_id}.")
            cursor.execute("DELETE FROM ADH_PACKAGE_BOOKED WHERE BOOKING_ID = %s", (bid,))
            for customer_id, package_id in choices:
                cursor.execute(
                    "INSERT INTO ADH_PACKAGE_BOOKED (BOOKING_ID, CUSTOMER_ID, PACKAGE_ID) "
                    "VALUES (%s, %s, %s)",
                    (bid, customer_id, package_id),
                )

            refunded = _refund_overpayment(cursor, bid)
    except mysql.connector.IntegrityError as exc:
        if getattr(exc, "errno", None) == MYSQL_DUPLICATE_ENTRY_ERRNO:
            raise BookingRejectedError("That stateroom was just booked by someone else.") from exc
        raise
    except mysql.connector.Error as exc:
        # 1213: chosen as a deadlock victim; 1205: waited too long for a lock.
        if getattr(exc, "errno", None) in (1213, 1205):
            raise BookingRejectedError(
                "Someone else was changing this booking at the same moment. Please try again."
            ) from exc
        raise

    summary = get_booking_payments(bid)
    return {**summary.as_dict(), "refunded": str(refunded.quantize(Decimal("0.01")))}
