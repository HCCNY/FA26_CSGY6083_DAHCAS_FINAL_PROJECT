"""Admin trip list: one filtered, sorted page of cruise trips with their port stops."""

from datetime import date

from app.database.session import db_cursor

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
