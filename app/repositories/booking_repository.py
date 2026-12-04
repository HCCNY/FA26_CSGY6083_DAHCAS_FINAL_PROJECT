"""Booking a trip: what can be chosen, and saving the choice.

The nightly price of each kind of room on a trip is set by an admin when the
trip is created (ADH_TRIP_ROOM_PRICE). A booking copies the price for its
room's type, so later price changes don't alter bookings already made.

A booking is two kinds of rows, written together in ONE database transaction:

  ADH_BOOKING          one row: the group's stateroom on the trip, with the
                       trip's STATEROOM_PRICE_PER_NIGHT for that kind of room.
  ADH_PACKAGE_BOOKED   one row per traveler per package they chose.

That is everything app/repositories/payment_repository.py needs to work out
what is owed:

  total due = nights x STATEROOM_PRICE_PER_NIGHT          (the room is per group)
            + for each traveler's package: RATE x nights  (per night, 'N')
                                         or RATE once     (per trip, 'T')

No payment is taken here. The customer pays from /my-bookings.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import mysql.connector

from app.database.session import db_cursor, db_transaction, decode_db_value

# MySQL error number for a duplicate key: here, the same room on the same trip.
MYSQL_DUPLICATE_ENTRY_ERRNO = 1062


class TripNotFoundError(Exception):
    """No trip with that id."""


class BookingRejectedError(Exception):
    """The booking is not allowed; the message says why."""


@dataclass(frozen=True)
class Room:
    stateroom_id: int
    type_name: str
    ship_part: str
    size: int
    beds: int
    bathrooms: int
    balconies: int
    price_per_night: Decimal


@dataclass(frozen=True)
class PackageOption:
    package_id: int
    name: str
    rate: Decimal
    rate_type: str  # 'N' = per night, 'T' = once per trip


@dataclass(frozen=True)
class Traveler:
    customer_id: int
    first_name: str
    last_name: str


@dataclass(frozen=True)
class Group:
    group_id: int
    members: str  # "Maria Gonzalez, Carlos Gonzalez, ..."


@dataclass(frozen=True)
class BookingOptions:
    """Everything the booking panel shows for one trip (and one group, once chosen)."""

    trip_id: int
    ship_name: str
    start_date: date
    end_date: date
    nights: int
    rooms: list[Room]
    packages: list[PackageOption]
    groups: list[Group]  # only filled in for admins, who pick the group
    group_id: int | None
    travelers: list[Traveler]

    def as_dict(self) -> dict:
        return {
            "trip_id": self.trip_id,
            "ship_name": self.ship_name,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "nights": self.nights,
            "rooms": [
                {**vars(r), "price_per_night": str(r.price_per_night)} for r in self.rooms
            ],
            "packages": [
                {"package_id": p.package_id, "name": p.name,
                 "rate": str(p.rate), "rate_type": p.rate_type}
                for p in self.packages
            ],
            "groups": [vars(g) for g in self.groups],
            "group_id": self.group_id,
            "travelers": [vars(t) for t in self.travelers],
        }


def _as_date(value):
    """Some MySQL setups return DATE columns as datetimes; compare them as dates."""
    return value.date() if isinstance(value, datetime) else value


# --- the queries --------------------------------------------------------------
# All use %s placeholders, so a value from the browser never becomes SQL.

_SELECT_TRIP = """
    SELECT t.START_DATE, t.END_DATE, t.SHIP_ID, s.SHIP_NAME
    FROM ADH_TRIP t
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    WHERE t.TRIP_ID = %s
"""

# Rooms on the trip's ship that nobody has booked for this trip yet and whose
# kind has a price on this trip, cheapest first.
_SELECT_FREE_ROOMS = """
    SELECT r.STATEROOM_ID, ty.SR_TYPE_NAME, p.CS_PART_NAME, ty.`SIZE`,
           ty.NO_BEDS, ty.NO_BATHROOMS, ty.BALCONY, price.PRICE_PER_NIGHT
    FROM ADH_STATEROOM r
    JOIN ADH_STATEROOM_TYPE ty ON ty.SR_TYPE_ID = r.SR_TYPE_ID
    JOIN ADH_CRUISE_SHIP_PART p ON p.CS_PART_ID = r.CS_PART_ID
    JOIN ADH_TRIP_ROOM_PRICE price
      ON price.TRIP_ID = %s AND price.SR_TYPE_ID = r.SR_TYPE_ID
    WHERE r.SHIP_ID = %s
      AND NOT EXISTS (SELECT 1 FROM ADH_BOOKING b
                      WHERE b.TRIP_ID = %s AND b.STATEROOM_ID = r.STATEROOM_ID)
    ORDER BY price.PRICE_PER_NIGHT, ty.SR_TYPE_NAME, r.STATEROOM_ID
"""

_SELECT_PACKAGES = """
    SELECT PACKAGE_ID, PACKAGE_NAME, RATE, RATE_TYPE
    FROM ADH_PACKAGE
    ORDER BY PACKAGE_NAME
"""

# Every travel group with its members' names, for an admin to pick from.
_SELECT_GROUPS = """
    SELECT GROUP_ID,
           GROUP_CONCAT(CONCAT(F_NAME, ' ', L_NAME) ORDER BY F_NAME, L_NAME SEPARATOR ', ')
    FROM ADH_CUSTOMER
    GROUP BY GROUP_ID
    ORDER BY MIN(L_NAME), MIN(F_NAME), GROUP_ID
"""

_SELECT_TRAVELERS = """
    SELECT CUSTOMER_ID, F_NAME, L_NAME
    FROM ADH_CUSTOMER
    WHERE GROUP_ID = %s
    ORDER BY F_NAME, L_NAME, CUSTOMER_ID
"""

# The room's ship, and the trip's price for its kind of room (NULL if none).
_SELECT_ROOM_AND_PRICE = """
    SELECT r.SHIP_ID, price.PRICE_PER_NIGHT
    FROM ADH_STATEROOM r
    LEFT JOIN ADH_TRIP_ROOM_PRICE price
      ON price.TRIP_ID = %s AND price.SR_TYPE_ID = r.SR_TYPE_ID
    WHERE r.STATEROOM_ID = %s
"""

_SELECT_ROOM_TAKEN = """
    SELECT BOOKING_ID FROM ADH_BOOKING
    WHERE TRIP_ID = %s AND STATEROOM_ID = %s
"""

_INSERT_BOOKING = """
    INSERT INTO ADH_BOOKING
        (INVOICE_DATE, STATEROOM_PRICE_PER_NIGHT, GROUP_ID, TRIP_ID, STATEROOM_ID)
    VALUES (%s, %s, %s, %s, %s)
"""

_INSERT_PACKAGE_BOOKED = """
    INSERT INTO ADH_PACKAGE_BOOKED (BOOKING_ID, CUSTOMER_ID, PACKAGE_ID)
    VALUES (%s, %s, %s)
"""


def _read_trip(cursor, trip_id: int, today: date) -> tuple:
    """Return (start, end, ship_id, ship_name) for a trip that hasn't sailed yet."""
    cursor.execute(_SELECT_TRIP, (int(trip_id),))
    row = cursor.fetchone()
    cursor.fetchall()  # leave nothing unread on the connection
    if row is None:
        raise TripNotFoundError(f"No trip with id {trip_id}.")
    start_date, end_date = _as_date(row[0]), _as_date(row[1])
    # Same rule as the Book a cruise list (START_DATE >= today).
    if start_date < today:
        raise BookingRejectedError("This trip has already sailed and can't be booked.")
    return start_date, end_date, int(row[2]), str(decode_db_value(row[3]))


def _read_travelers(cursor, group_id: int) -> list[Traveler]:
    cursor.execute(_SELECT_TRAVELERS, (int(group_id),))
    return [
        Traveler(customer_id=int(r[0]), first_name=str(decode_db_value(r[1])),
                 last_name=str(decode_db_value(r[2])))
        for r in cursor.fetchall()
    ]


def get_booking_options(trip_id: int, group_id: int | None = None, *,
                        include_groups: bool = False,
                        today: date | None = None) -> BookingOptions:
    """Read-only: free priced rooms and packages for one trip.

    With a group_id, also that group's travelers (packages are chosen per person).
    include_groups lists every travel group; only admins should get that.
    """
    today = today or date.today()
    with db_cursor() as cursor:
        start_date, end_date, ship_id, ship_name = _read_trip(cursor, trip_id, today)

        cursor.execute(_SELECT_FREE_ROOMS, (int(trip_id), ship_id, int(trip_id)))
        rooms = [
            Room(stateroom_id=int(r[0]), type_name=str(decode_db_value(r[1])),
                 ship_part=str(decode_db_value(r[2])), size=int(r[3]), beds=int(r[4]),
                 bathrooms=int(r[5]), balconies=int(r[6]),
                 price_per_night=Decimal(str(r[7])))
            for r in cursor.fetchall()
        ]

        cursor.execute(_SELECT_PACKAGES, ())
        packages = [
            PackageOption(package_id=int(r[0]), name=str(decode_db_value(r[1])),
                          rate=Decimal(str(r[2])), rate_type=str(decode_db_value(r[3])))
            for r in cursor.fetchall()
        ]

        groups = []
        if include_groups:
            cursor.execute(_SELECT_GROUPS, ())
            groups = [Group(group_id=int(r[0]), members=str(decode_db_value(r[1])))
                      for r in cursor.fetchall()]

        travelers = _read_travelers(cursor, group_id) if group_id is not None else []
        if group_id is not None and not travelers:
            raise BookingRejectedError(f"No travel group with id {group_id}.")

    return BookingOptions(
        trip_id=int(trip_id), ship_name=ship_name, start_date=start_date,
        end_date=end_date, nights=(end_date - start_date).days, rooms=rooms,
        packages=packages, groups=groups, group_id=group_id, travelers=travelers,
    )


def create_booking(
    *,
    group_id: int,
    trip_id: int,
    stateroom_id: int,
    packages: Iterable[tuple[int, int]] = (),
    today: date | None = None,
) -> int:
    """Book one stateroom on one trip for a group, at the trip's price for that
    kind of room, plus each traveler's packages.

    `packages` is (customer_id, package_id) pairs. Everything is checked and
    written in one transaction: if any step fails, nothing is saved.
    Returns the new BOOKING_ID.
    """
    today = today or date.today()
    choices = sorted({(int(c), int(p)) for c, p in packages})

    try:
        with db_transaction() as cursor:
            # 1. The trip exists and hasn't sailed.
            _, _, trip_ship_id, _ = _read_trip(cursor, trip_id, today)

            # 2. The group exists.
            group_members = {t.customer_id for t in _read_travelers(cursor, group_id)}
            if not group_members:
                raise BookingRejectedError(f"No travel group with id {group_id}.")

            # 3. The room exists, is on this trip's ship, has a price on this
            #    trip, and is still free.
            cursor.execute(_SELECT_ROOM_AND_PRICE, (int(trip_id), int(stateroom_id)))
            room = cursor.fetchone()
            cursor.fetchall()
            if room is None:
                raise BookingRejectedError(f"No stateroom with id {stateroom_id}.")
            if int(room[0]) != trip_ship_id:
                raise BookingRejectedError("That stateroom is not on this trip's ship.")
            if room[1] is None:
                raise BookingRejectedError(
                    "This kind of room has no price on this trip yet, so it can't be booked."
                )
            price_per_night = Decimal(str(room[1]))

            cursor.execute(_SELECT_ROOM_TAKEN, (int(trip_id), int(stateroom_id)))
            taken = cursor.fetchone()
            cursor.fetchall()
            if taken is not None:
                raise BookingRejectedError(
                    "That stateroom is already booked for this trip. Please pick another."
                )

            # 4. Packages go only to travelers in this group, and must exist.
            if choices:
                cursor.execute(_SELECT_PACKAGES, ())
                package_ids = {int(r[0]) for r in cursor.fetchall()}
                for customer_id, package_id in choices:
                    if customer_id not in group_members:
                        raise BookingRejectedError(
                            "Packages can only be added for travelers in this group."
                        )
                    if package_id not in package_ids:
                        raise BookingRejectedError(f"No package with id {package_id}.")

            # 5. Save the booking, then each traveler's packages.
            cursor.execute(
                _INSERT_BOOKING,
                (today, str(price_per_night), int(group_id), int(trip_id), int(stateroom_id)),
            )
            booking_id = int(cursor.lastrowid)
            for customer_id, package_id in choices:
                cursor.execute(_INSERT_PACKAGE_BOOKED, (booking_id, customer_id, package_id))
    except mysql.connector.IntegrityError as exc:
        # Two people chose the same room at the same moment: the unique key on
        # (TRIP_ID, STATEROOM_ID) lets only one of them through.
        if getattr(exc, "errno", None) == MYSQL_DUPLICATE_ENTRY_ERRNO:
            raise BookingRejectedError(
                "That stateroom was just booked by someone else. Please pick another."
            ) from exc
        raise

    return booking_id
