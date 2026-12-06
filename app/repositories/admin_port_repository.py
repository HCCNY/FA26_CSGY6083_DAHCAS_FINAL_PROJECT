"""Admin port list: one sorted page of ports with how many trip stops use each."""

from app.database.session import db_cursor

PAGE_SIZE = 20
SORTS = (
    "name_asc", "name_desc",
    "stops_desc", "stops_asc", "parking_desc", "parking_asc",
)

# Values always go in as %s placeholders. The only text joined into the SQL is the fixed
# ORDER BY snippets below, picked from this table (never user input).
_STOPS_SQL = "(SELECT COUNT(*) FROM ADH_PORT_STOP ps WHERE ps.PORT_ID = p.PORT_ID)"
_TIE = ", p.PORT_NAME, p.PORT_ID"
_ORDER_SQL = {
    "name_asc": " ORDER BY p.PORT_NAME, p.PORT_ID",
    "name_desc": " ORDER BY p.PORT_NAME DESC, p.PORT_ID",
    "stops_desc": f" ORDER BY {_STOPS_SQL} DESC" + _TIE,
    "stops_asc": f" ORDER BY {_STOPS_SQL}" + _TIE,
    # Ports with no parking figure sort as the smallest.
    "parking_desc": " ORDER BY COALESCE(p.PARKING_CAPACITY, -1) DESC" + _TIE,
    "parking_asc": " ORDER BY COALESCE(p.PARKING_CAPACITY, -1)" + _TIE,
}

_SELECT = (
    "SELECT p.PORT_ID, p.PORT_NAME, p.STREET, p.CITY, p.STATE, p.ZIPCODE, p.COUNTRY, "
    f"p.NEAREST_AIRPORT, p.PARKING_CAPACITY, {_STOPS_SQL} FROM ADH_PORT p"
)


def _text(value) -> str:
    if value is None:
        return ""
    return value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else str(value)


def list_ports(page: int = 1, sort: str = "name_asc") -> dict:
    """One sorted page of ports."""
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort!r}")
    with db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM ADH_PORT")
        total = int(cursor.fetchone()[0])
        cursor.fetchall()
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(1, int(page)), pages)
        cursor.execute(
            _SELECT + _ORDER_SQL[sort] + " LIMIT %s OFFSET %s",
            (PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
        rows = cursor.fetchall()
    ports = [
        {
            "port_id": int(r[0]),
            "port_name": _text(r[1]),
            "street": _text(r[2]),
            "city": _text(r[3]),
            "state": _text(r[4]),
            "zipcode": _text(r[5]),
            "country": _text(r[6]),
            "nearest_airport": _text(r[7]),
            "parking_capacity": None if r[8] is None else int(r[8]),
            "stops": int(r[9]),
        }
        for r in rows
    ]
    return {"ports": ports, "total": total, "page": page, "pages": pages}
