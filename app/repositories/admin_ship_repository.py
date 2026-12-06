"""Admin ship management: list ships, add one with its staterooms, remove an unused one."""

from app.database.session import db_cursor, db_transaction

PAGE_SIZE = 20
MAX_ROOMS_PER_TYPE = 500
MAX_ROOMS_PER_SHIP = 2000


class ShipInvalidError(Exception):
    """The new ship is not valid; .errors lists what to fix."""

    def __init__(self, errors: list[str]):
        super().__init__(" ".join(errors))
        self.errors = errors


class ShipNotFoundError(Exception):
    """No ship has that id."""


class ShipInUseError(Exception):
    """The ship has trips, so it cannot be removed."""


SORTS = (
    "name_asc", "name_desc", "floors_asc", "floors_desc",
    "rooms_asc", "rooms_desc", "trips_asc", "trips_desc",
)

# Values always go in as %s placeholders. The only text joined into the SQL is the fixed
# ORDER BY snippets below, picked from this table (never user input).
_ROOMS_SQL = "(SELECT COUNT(*) FROM ADH_STATEROOM r WHERE r.SHIP_ID = s.SHIP_ID)"
_TRIPS_SQL = "(SELECT COUNT(*) FROM ADH_TRIP t WHERE t.SHIP_ID = s.SHIP_ID)"
_ORDER_SQL = {
    "name_asc": " ORDER BY s.SHIP_NAME, s.SHIP_ID",
    "name_desc": " ORDER BY s.SHIP_NAME DESC, s.SHIP_ID",
    "floors_asc": " ORDER BY s.NO_OF_FLOORS, s.SHIP_NAME, s.SHIP_ID",
    "floors_desc": " ORDER BY s.NO_OF_FLOORS DESC, s.SHIP_NAME, s.SHIP_ID",
    "rooms_asc": f" ORDER BY {_ROOMS_SQL}, s.SHIP_NAME, s.SHIP_ID",
    "rooms_desc": f" ORDER BY {_ROOMS_SQL} DESC, s.SHIP_NAME, s.SHIP_ID",
    "trips_asc": f" ORDER BY {_TRIPS_SQL}, s.SHIP_NAME, s.SHIP_ID",
    "trips_desc": f" ORDER BY {_TRIPS_SQL} DESC, s.SHIP_NAME, s.SHIP_ID",
}

_SELECT_SHIPS = (
    f"SELECT s.SHIP_ID, s.SHIP_NAME, s.NO_OF_FLOORS, {_ROOMS_SQL}, {_TRIPS_SQL} "
    "FROM ADH_CRUISE_SHIP s"
)

_SELECT_SHIP_ROOMS = """
    SELECT r.SHIP_ID, ty.SR_TYPE_NAME, COUNT(*)
    FROM ADH_STATEROOM r
    JOIN ADH_STATEROOM_TYPE ty ON ty.SR_TYPE_ID = r.SR_TYPE_ID
    WHERE r.SHIP_ID IN ({marks})
    GROUP BY r.SHIP_ID, ty.SR_TYPE_ID, ty.SR_TYPE_NAME, ty.`SIZE`
    ORDER BY r.SHIP_ID, ty.`SIZE`, ty.SR_TYPE_NAME
"""

_SELECT_TYPES = """
    SELECT SR_TYPE_ID, SR_TYPE_NAME, `SIZE`, NO_BEDS, BALCONY
    FROM ADH_STATEROOM_TYPE ORDER BY `SIZE`, SR_TYPE_NAME
"""


def list_ships(page: int = 1, sort: str = "name_asc") -> dict:
    """One sorted page of ships with room and trip counts, plus the room types a new ship can use."""
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort!r}")
    with db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM ADH_CRUISE_SHIP")
        total = int(cursor.fetchone()[0])
        cursor.fetchall()
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(1, int(page)), pages)
        cursor.execute(
            _SELECT_SHIPS + _ORDER_SQL[sort] + " LIMIT %s OFFSET %s",
            (PAGE_SIZE, (page - 1) * PAGE_SIZE),
        )
        ship_rows = cursor.fetchall()
        room_rows = []
        if ship_rows:
            marks = ", ".join(["%s"] * len(ship_rows))
            cursor.execute(
                _SELECT_SHIP_ROOMS.format(marks=marks), tuple(int(r[0]) for r in ship_rows)
            )
            room_rows = cursor.fetchall()
        cursor.execute(_SELECT_TYPES)
        type_rows = cursor.fetchall()

    rooms: dict[int, list[dict]] = {}
    for ship_id, type_name, count in room_rows:
        rooms.setdefault(int(ship_id), []).append({"type": _text(type_name), "count": int(count)})
    ships = [
        {
            "ship_id": int(r[0]),
            "ship_name": _text(r[1]),
            "floors": int(r[2]),
            "rooms": int(r[3]),
            "trips": int(r[4]),
            "room_types": rooms.get(int(r[0]), []),
        }
        for r in ship_rows
    ]
    types = [
        {
            "sr_type_id": int(t[0]),
            "name": _text(t[1]),
            "size": int(t[2]),
            "beds": int(t[3]),
            "balconies": int(t[4]),
        }
        for t in type_rows
    ]
    return {"ships": ships, "room_types": types, "total": total, "page": page, "pages": pages}


def _text(value) -> str:
    return value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else str(value)


def create_ship(name: str, floors: int, rooms: list[tuple[int, int]]) -> dict:
    """Add a ship and its staterooms in one transaction.

    `rooms` is (stateroom type id, how many). Rooms are spread evenly over the ship's parts
    (bow, stern, port, starboard) so every room has the part the schema requires.
    """
    name = " ".join(name.split())
    errors: list[str] = []
    if not name:
        errors.append("Enter the ship's name.")
    elif len(name) > 30:
        errors.append("The ship's name can be at most 30 characters.")
    if not 1 <= floors <= 99:
        errors.append("Floors must be between 1 and 99.")

    wanted: dict[int, int] = {}
    for type_id, count in rooms:
        if count < 0 or count > MAX_ROOMS_PER_TYPE:
            errors.append(f"Each room type can have 0 to {MAX_ROOMS_PER_TYPE} rooms.")
            break
        if count:
            wanted[type_id] = wanted.get(type_id, 0) + count
    total = sum(wanted.values())
    if total == 0:
        errors.append("Add at least one room: a ship with no rooms can't be booked.")
    elif total > MAX_ROOMS_PER_SHIP:
        errors.append(f"A ship can have at most {MAX_ROOMS_PER_SHIP} rooms.")
    if errors:
        raise ShipInvalidError(errors)

    with db_transaction() as cursor:
        cursor.execute(
            "SELECT COUNT(*) FROM ADH_CRUISE_SHIP WHERE LOWER(SHIP_NAME) = LOWER(%s)", (name,)
        )
        if cursor.fetchone()[0]:
            raise ShipInvalidError([f'A ship called "{name}" already exists.'])

        cursor.execute("SELECT SR_TYPE_ID FROM ADH_STATEROOM_TYPE")
        known = {int(r[0]) for r in cursor.fetchall()}
        if not set(wanted) <= known:
            raise ShipInvalidError(["One of the room types doesn't exist."])
        cursor.execute("SELECT CS_PART_ID FROM ADH_CRUISE_SHIP_PART ORDER BY CS_PART_ID")
        parts = [int(r[0]) for r in cursor.fetchall()]
        if not parts:
            raise ShipInvalidError(["No ship parts are set up, so rooms can't be placed."])

        cursor.execute(
            "INSERT INTO ADH_CRUISE_SHIP (SHIP_NAME, NO_OF_FLOORS) VALUES (%s, %s)", (name, floors)
        )
        ship_id = int(cursor.lastrowid)
        n = 0
        for type_id in sorted(wanted):
            for _ in range(wanted[type_id]):
                cursor.execute(
                    "INSERT INTO ADH_STATEROOM (SR_TYPE_ID, CS_PART_ID, SHIP_ID) VALUES (%s, %s, %s)",
                    (type_id, parts[n % len(parts)], ship_id),
                )
                n += 1
    return {"ship_id": ship_id, "ship_name": name, "floors": floors, "rooms": total}


def delete_ship(ship_id: int) -> dict:
    """Remove a ship that has no trips (its rooms, restaurants and activities go with it)."""
    with db_transaction() as cursor:
        cursor.execute("SELECT SHIP_NAME FROM ADH_CRUISE_SHIP WHERE SHIP_ID = %s FOR UPDATE", (ship_id,))
        row = cursor.fetchone()
        if row is None:
            raise ShipNotFoundError(f"Ship {ship_id} was not found.")
        name = _text(row[0])
        cursor.execute("SELECT COUNT(*) FROM ADH_TRIP WHERE SHIP_ID = %s", (ship_id,))
        trips = int(cursor.fetchone()[0])
        if trips:
            raise ShipInUseError(
                f"{name} has {trips} trip{'s' if trips != 1 else ''}. Delete those trips "
                "first (and cancel their bookings)."
            )
        cursor.execute("DELETE FROM ADH_CRUISE_SHIP WHERE SHIP_ID = %s", (ship_id,))
    return {"ship_id": ship_id, "ship_name": name}
