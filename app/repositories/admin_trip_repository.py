"""Admin trip list: one filtered, sorted page of cruise trips with their port stops."""

from datetime import date, datetime

from app.database.session import db_cursor, db_transaction

PAGE_SIZE = 20
SORTS = (
    "default", "start_asc", "start_desc", "nights_asc", "nights_desc", "ship_asc", "ship_desc",
)

# Values always go in as %s placeholders. The only text joined into the SQL is
# the fixed ORDER BY snippets below, picked from this table (never user input).
_FROM = """
    FROM ADH_TRIP t
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    WHERE 1 = 1
"""
_NIGHTS = "DATEDIFF(t.END_DATE, t.START_DATE)"
_ORDER_SQL = {
    "default": " ORDER BY t.TRIP_ID",
    "start_asc": " ORDER BY t.START_DATE, t.TRIP_ID",
    "start_desc": " ORDER BY t.START_DATE DESC, t.TRIP_ID DESC",
    "nights_asc": f" ORDER BY {_NIGHTS}, t.START_DATE, t.TRIP_ID",
    "nights_desc": f" ORDER BY {_NIGHTS} DESC, t.START_DATE, t.TRIP_ID",
    "ship_asc": " ORDER BY s.SHIP_NAME, t.START_DATE, t.TRIP_ID",
    "ship_desc": " ORDER BY s.SHIP_NAME DESC, t.START_DATE, t.TRIP_ID",
}

_SELECT_STOPS = """
    SELECT TRIP_ID, STOP_NO, PSTART_DATE, PEND_DATE, PORT_ID
    FROM ADH_PORT_STOP
    WHERE TRIP_ID IN ({marks})
    ORDER BY TRIP_ID, STOP_NO
"""


def search_trips(
    page: int = 1,
    *,
    ship_id: int | None = None,
    start_from: date | None = None,
    end_to: date | None = None,
    sort: str = "default",
    trip_id: int | None = None,
) -> dict:
    """One page (PAGE_SIZE) of trips that match the filters.

    start_from keeps trips that start on or after that date; end_to keeps trips
    that end on or before it. Returns total, page and pages for the pager.
    """
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort!r}")

    where = ""
    params: list = []
    if ship_id is not None:
        where += " AND t.SHIP_ID = %s"
        params.append(int(ship_id))
    if start_from is not None:
        where += " AND t.START_DATE >= %s"
        params.append(start_from)
    if end_to is not None:
        where += " AND t.END_DATE <= %s"
        params.append(end_to)
    if trip_id is not None:
        where += " AND t.TRIP_ID = %s"
        params.append(int(trip_id))

    with db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*)" + _FROM + where, tuple(params))
        total = int(cursor.fetchone()[0])
        cursor.fetchall()
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(1, int(page)), pages)

        cursor.execute(
            "SELECT t.TRIP_ID, t.START_DATE, t.END_DATE, t.SHIP_ID"
            + _FROM + where + _ORDER_SQL[sort] + " LIMIT %s OFFSET %s",
            tuple(params) + (PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
        trips = [
            {
                "TRIP_ID": int(r[0]),
                "START_DATE": r[1].isoformat(),
                "END_DATE": r[2].isoformat(),
                "SHIP_ID": int(r[3]),
                "stops": [],
            }
            for r in cursor.fetchall()
        ]

        if trips:
            by_id = {t["TRIP_ID"]: t for t in trips}
            marks = ", ".join(["%s"] * len(by_id))
            cursor.execute(_SELECT_STOPS.format(marks=marks), tuple(by_id))
            for r in cursor.fetchall():
                by_id[int(r[0])]["stops"].append(
                    {
                        "STOP_NO": int(r[1]),
                        "PSTART_DATE": r[2].isoformat(),
                        "PEND_DATE": r[3].isoformat(),
                        "PORT_ID": int(r[4]),
                    }
                )

    return {"trips": trips, "total": total, "page": page, "pages": pages}


class TripNotFoundError(Exception):
    """No trip has that id."""


class TripEditRejectedError(Exception):
    """The new dates break a rule; the message says which and what to do."""


def update_trip_dates(trip_id: int, start_date: date, end_date: date) -> dict:
    """Change a trip's start and end dates, all or nothing.

    A trip that has not left yet:
    - can't be moved into the past;
    - if it already has bookings, can't change its number of nights (each booking
      was priced per night), though both dates can move together;
    - if it keeps its length, its port stops move with it by the same number of
      days; if the length changes (no bookings), every port stop must still fit.

    A trip that has already left (its start date is past):
    - keeps its start date, but the end date can still change, e.g. after a delay;
    - every port stop must still fit inside the new end date;
    - the number of nights is not frozen, so the totals owed on its bookings follow
      the new length (they are always worked out from the trip's dates).
    """
    today = date.today()
    tid = int(trip_id)
    with db_transaction() as cursor:
        cursor.execute(
            "SELECT START_DATE, END_DATE FROM ADH_TRIP WHERE TRIP_ID = %s FOR UPDATE", (tid,)
        )
        row = cursor.fetchone()
        cursor.fetchall()
        if row is None:
            raise TripNotFoundError(f"No trip with id {trip_id}.")
        old_start, old_end = row[0], row[1]
        has_sailed = old_start < today

        if has_sailed and start_date != old_start:
            raise TripEditRejectedError(
                "This trip has already sailed, so its start date can't change. "
                "You can still change the end date."
            )
        if not has_sailed and start_date < today:
            raise TripEditRejectedError("The new start date can't be in the past.")

        old_nights = (old_end - old_start).days
        new_nights = (end_date - start_date).days

        # Share-lock the trip's bookings while deciding: none can be added or have
        # its trip changed until this commits, but they can still be read.
        cursor.execute(
            "SELECT COUNT(*) FROM ADH_BOOKING WHERE TRIP_ID = %s LOCK IN SHARE MODE", (tid,)
        )
        bookings = int(cursor.fetchone()[0])
        if bookings and new_nights != old_nights and not has_sailed:
            raise TripEditRejectedError(
                f"This trip has {bookings} booking{'s' if bookings != 1 else ''} priced for "
                f"{old_nights} nights, so it has to stay {old_nights} nights. "
                "Move both dates by the same amount instead."
            )

        stops_shifted = 0
        delta = (start_date - old_start).days
        if delta and new_nights == old_nights:
            cursor.execute(
                "UPDATE ADH_PORT_STOP SET PSTART_DATE = DATE_ADD(PSTART_DATE, INTERVAL %s DAY), "
                "PEND_DATE = DATE_ADD(PEND_DATE, INTERVAL %s DAY) WHERE TRIP_ID = %s",
                (delta, delta, tid),
            )
            stops_shifted = cursor.rowcount
        elif new_nights != old_nights:
            cursor.execute(
                "SELECT COUNT(*) FROM ADH_PORT_STOP WHERE TRIP_ID = %s "
                "AND (DATE(PSTART_DATE) < %s OR DATE(PEND_DATE) > %s)",
                (tid, start_date, end_date),
            )
            outside = int(cursor.fetchone()[0])
            if outside:
                raise TripEditRejectedError(
                    f"{outside} port stop{'s' if outside != 1 else ''} would fall outside the new "
                    "dates. Remove or adjust those stops first."
                )

        cursor.execute(
            "UPDATE ADH_TRIP SET START_DATE = %s, END_DATE = %s WHERE TRIP_ID = %s",
            (start_date, end_date, tid),
        )

    return {
        "trip_id": tid,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "bookings": bookings,
        "stops_shifted": stops_shifted,
        "nights_changed": new_nights != old_nights,
    }


class StopNotFoundError(Exception):
    """The trip has no port stop with that number."""


def _lock_trip(cursor, trip_id: int) -> tuple[date, date]:
    """Lock a trip row and return its dates. Sailed trips are fine: a port stop can be
    corrected after the fact too, e.g. when a delay changed when the ship called there."""
    cursor.execute(
        "SELECT START_DATE, END_DATE FROM ADH_TRIP WHERE TRIP_ID = %s FOR UPDATE", (int(trip_id),)
    )
    row = cursor.fetchone()
    cursor.fetchall()
    if row is None:
        raise TripNotFoundError(f"No trip with id {trip_id}.")
    return row[0], row[1]


def update_port_stop(trip_id: int, stop_no: int, arrival: datetime, departure: datetime) -> dict:
    """Change one port stop's arrival and departure, all or nothing.

    The stop must stay inside the trip's dates, leave after it arrives, and not
    overlap the stop before it or the stop after it.
    """
    tid, number = int(trip_id), int(stop_no)
    with db_transaction() as cursor:
        trip_start, trip_end = _lock_trip(cursor, tid)

        cursor.execute(
            "SELECT STOP_NO FROM ADH_PORT_STOP WHERE TRIP_ID = %s AND STOP_NO = %s FOR UPDATE",
            (tid, number),
        )
        found = cursor.fetchone()
        cursor.fetchall()
        if found is None:
            raise StopNotFoundError(f"Trip {trip_id} has no stop {stop_no}.")

        if departure <= arrival:
            raise TripEditRejectedError("Departure must be after arrival.")
        if arrival.date() < trip_start or departure.date() > trip_end:
            raise TripEditRejectedError(
                f"The stop must be within the trip dates ({trip_start} to {trip_end})."
            )

        cursor.execute(
            "SELECT STOP_NO, PSTART_DATE, PEND_DATE FROM ADH_PORT_STOP "
            "WHERE TRIP_ID = %s AND STOP_NO IN (%s, %s)",
            (tid, number - 1, number + 1),
        )
        for neighbour_no, n_arrival, n_departure in cursor.fetchall():
            if int(neighbour_no) == number - 1 and arrival < n_departure:
                raise TripEditRejectedError(
                    f"Arrival is before stop {number - 1} departs ({n_departure:%Y-%m-%d %H:%M})."
                )
            if int(neighbour_no) == number + 1 and departure > n_arrival:
                raise TripEditRejectedError(
                    f"Departure is after stop {number + 1} arrives ({n_arrival:%Y-%m-%d %H:%M})."
                )

        cursor.execute(
            "UPDATE ADH_PORT_STOP SET PSTART_DATE = %s, PEND_DATE = %s "
            "WHERE TRIP_ID = %s AND STOP_NO = %s",
            (arrival, departure, tid, number),
        )

    return {
        "trip_id": tid,
        "stop_no": number,
        "pstart_date": arrival.isoformat(),
        "pend_date": departure.isoformat(),
    }


def remove_port_stop(trip_id: int, stop_no: int) -> dict:
    """Remove one port stop and renumber the stops after it so numbering stays 1, 2, 3..."""
    tid, number = int(trip_id), int(stop_no)
    with db_transaction() as cursor:
        _lock_trip(cursor, tid)
        cursor.execute(
            "DELETE FROM ADH_PORT_STOP WHERE TRIP_ID = %s AND STOP_NO = %s", (tid, number)
        )
        if cursor.rowcount == 0:
            raise StopNotFoundError(f"Trip {trip_id} has no stop {stop_no}.")
        # Lowest number first, so each stop moves into the gap the one before it left.
        cursor.execute(
            "UPDATE ADH_PORT_STOP SET STOP_NO = STOP_NO - 1 "
            "WHERE TRIP_ID = %s AND STOP_NO > %s ORDER BY STOP_NO",
            (tid, number),
        )
        renumbered = cursor.rowcount

    return {"trip_id": tid, "removed_stop": number, "renumbered": renumbered}
