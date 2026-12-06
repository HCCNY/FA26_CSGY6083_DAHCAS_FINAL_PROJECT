"""Tests for booking a trip, trip room prices and port map locations.

Two kinds:
  * Endpoint tests: the database calls are replaced, so these always run.
  * Database tests: run against the real MySQL from .env and check that
    Ahana's payment code sees the right total. They skip themselves when
    MySQL isn't running or hasn't been set up, and they remove what they add.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import mysql.connector
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from app.dependencies.auth import get_current_user
from app.repositories.booking_repository import (
    BookingRejectedError,
    TripNotFoundError,
    create_booking,
    get_booking_options,
)
from app.repositories.payment_repository import BookingPayments, get_booking_payments
from app.repositories.user_repository import AuthenticatedUser
from app.services import port_locations
from main import app

CUSTOMER = AuthenticatedUser(user_id=1, username="maria.gonzalez", role="CUSTOMER",
                             customer_id=1, group_id=1, first_name="Maria", last_name="Gonzalez")
ADMIN = AuthenticatedUser(user_id=99, username="admin", role="ADMIN", customer_id=None)

SUMMARY = BookingPayments(
    booking_id=1031, group_id=1, invoice_date=date(2026, 11, 29), nights=7,
    stateroom_charge=Decimal("1050.00"), package_charge=Decimal("280.00"),
    total_due=Decimal("1330.00"), total_paid=Decimal("0.00"),
    balance=Decimal("1330.00"), payments=[],
)
BOOKING = {"trip_id": 1, "stateroom_id": 7, "packages": [{"customer_id": 1, "package_id": 1}]}


@pytest.fixture
def client_as():
    """client_as(user) gives a test client signed in as that user (or nobody)."""
    def make(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)
    yield make
    app.dependency_overrides.clear()


# --- booking endpoints ----------------------------------------------------------

def test_booking_needs_login(client_as):
    client = client_as(None)
    assert client.post("/book_trip", json=BOOKING).status_code == 401
    assert client.get("/book_trip/1/options").status_code == 401


def test_a_customer_books_for_their_own_group_with_packages(client_as):
    with patch("app.api.routes.book_trip.create_booking", return_value=1031) as create, \
         patch("app.api.routes.book_trip.get_booking_payments", return_value=SUMMARY):
        response = client_as(CUSTOMER).post("/book_trip", json=BOOKING)

    assert response.status_code == 201
    assert response.json()["total_due"] == "1330.00"
    create.assert_called_once_with(group_id=1, trip_id=1, stateroom_id=7, packages=[(1, 1)])


def test_a_customer_cannot_book_for_another_group(client_as):
    with patch("app.api.routes.book_trip.create_booking") as create:
        response = client_as(CUSTOMER).post("/book_trip", json={**BOOKING, "group_id": 2})
    assert response.status_code == 403
    create.assert_not_called()


def test_customers_never_get_the_list_of_groups(client_as):
    with patch("app.api.routes.book_trip.get_booking_options") as options:
        options.return_value.as_dict.return_value = {}
        client_as(CUSTOMER).get("/book_trip/1/options?group_id=1")
    options.assert_called_once_with(1, 1, include_groups=False)


def test_an_admin_books_for_the_group_they_choose(client_as):
    with patch("app.api.routes.book_trip.create_booking", return_value=1031) as create, \
         patch("app.api.routes.book_trip.get_booking_payments", return_value=SUMMARY):
        response = client_as(ADMIN).post("/book_trip", json={**BOOKING, "group_id": 4})
    assert response.status_code == 201
    create.assert_called_once_with(group_id=4, trip_id=1, stateroom_id=7, packages=[(1, 1)])


def test_an_admin_must_choose_a_group(client_as):
    with patch("app.api.routes.book_trip.create_booking") as create:
        response = client_as(ADMIN).post("/book_trip", json=BOOKING)
    assert response.status_code == 422
    create.assert_not_called()


@pytest.mark.parametrize("error, code", [
    (BookingRejectedError("That stateroom is already booked for this trip."), 400),
    (TripNotFoundError("No trip with id 5."), 404),
    (mysql.connector.Error("down"), 503),
])
def test_booking_errors_become_status_codes(client_as, error, code):
    with patch("app.api.routes.book_trip.create_booking", side_effect=error):
        response = client_as(CUSTOMER).post("/book_trip", json=BOOKING)
    assert response.status_code == code


def test_the_trip_pages_load_the_booking_panel_and_maps(client_as):
    admin_page = client_as(ADMIN).get("/admin/cruise-trips")
    assert admin_page.status_code == 200
    assert "trip-booking.js" in admin_page.text
    assert 'id="room-prices"' in admin_page.text

    public_page = client_as(None).get("/book-cruise")
    assert "trip-booking.js" in public_page.text
    assert "route-map.js" in public_page.text


# --- port locations (OpenStreetMap is replaced by a fake) ---------------------------

PORTS = [
    {"PORT_ID": 1, "PORT_NAME": "PortMiami", "CITY": "Miami", "STATE": "FL", "COUNTRY": "USA"},
    {"PORT_ID": 2, "PORT_NAME": "Nowhere Dock", "CITY": "Atlantis", "STATE": None, "COUNTRY": "Sea"},
]


@pytest.fixture
def geocoder(tmp_path, monkeypatch):
    """A fake Nominatim that knows Miami only, and a throwaway cache file."""
    asked = []

    def fake_nominatim(query):
        asked.append(query)
        return (25.7781, -80.1794) if "Miami" in query else None

    monkeypatch.setattr(port_locations, "CACHE_FILE", tmp_path / "coords.json")
    monkeypatch.setattr(port_locations, "_nominatim", fake_nominatim)
    monkeypatch.setattr(port_locations, "_read_ports",
                        lambda ids: [p for p in PORTS if ids is None or p["PORT_ID"] in ids])
    return asked


def test_ports_are_looked_up_once_and_saved(geocoder):
    first = port_locations.get_port_locations([1, 2])
    assert first == {1: {"lat": 25.7781, "lon": -80.1794}, 2: None}
    asked_first = len(geocoder)

    second = port_locations.get_port_locations([1, 2])
    assert second == first
    assert len(geocoder) == asked_first  # answered from the saved file, not asked again


def test_an_unreachable_geocoder_is_tried_again_later(geocoder, monkeypatch):
    def offline(query):
        raise OSError("no network")

    monkeypatch.setattr(port_locations, "_nominatim", offline)
    assert port_locations.get_port_locations([1]) == {1: None}
    assert not port_locations.CACHE_FILE.exists()  # nothing saved, so it retries


def test_the_port_locations_endpoint(geocoder):
    response = TestClient(app).get("/port_locations?port_id=1&port_id=2")
    assert response.status_code == 200
    body = response.json()
    assert body["locations"] == {"1": {"lat": 25.7781, "lon": -80.1794}, "2": None}
    assert "OpenStreetMap" in body["attribution"]


# --- database tests -------------------------------------------------------------

def _mysql_ready() -> bool:
    load_dotenv()
    try:
        get_booking_options(1)
        return True
    except Exception:  # not running, not set up, or no trip 1
        return False


needs_mysql = pytest.mark.skipif(not _mysql_ready(), reason="MySQL with the demo data isn't available")


def _run(sql: str, params: tuple = ()) -> list[tuple]:
    from app.database.mysql import get_connection
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall() if cursor.with_rows else []
        connection.commit()
        return rows


@pytest.fixture
def cleanup():
    """Collects booking ids made by a test and deletes them afterwards."""
    made: list[int] = []
    yield made
    for booking_id in made:
        _run("DELETE FROM ADH_TRANSACTION WHERE BOOKING_ID = %s", (booking_id,))
        _run("DELETE FROM ADH_BOOKING WHERE BOOKING_ID = %s", (booking_id,))  # packages cascade


@needs_mysql
def test_a_booking_uses_the_trips_room_price_and_feeds_the_payments_total(cleanup):
    options = get_booking_options(1, group_id=1)
    room = options.rooms[0]
    per_night = next(p for p in options.packages if p.rate_type == "N")
    per_trip = next(p for p in options.packages if p.rate_type == "T")
    first, second = options.travelers[0].customer_id, options.travelers[1].customer_id

    booking_id = create_booking(group_id=1, trip_id=1, stateroom_id=room.stateroom_id,
                                packages=[(first, per_night.package_id),
                                          (second, per_night.package_id),
                                          (second, per_trip.package_id)])
    cleanup.append(booking_id)

    trip_price = _run(
        "SELECT p.PRICE_PER_NIGHT FROM ADH_TRIP_ROOM_PRICE p JOIN ADH_STATEROOM r "
        "ON r.SR_TYPE_ID = p.SR_TYPE_ID WHERE p.TRIP_ID = 1 AND r.STATEROOM_ID = %s",
        (room.stateroom_id,))[0][0]
    assert room.price_per_night == trip_price

    summary = get_booking_payments(booking_id)
    nights = options.nights
    assert summary.group_id == 1
    assert summary.stateroom_charge == trip_price * nights
    assert summary.package_charge == per_night.rate * nights * 2 + per_trip.rate
    assert summary.balance == summary.total_due
    assert room.stateroom_id not in {r.stateroom_id for r in get_booking_options(1).rooms}


@needs_mysql
def test_customers_options_have_no_group_list():
    assert get_booking_options(1, 1).groups == []
    assert len(get_booking_options(1, include_groups=True).groups) > 1


@needs_mysql
def test_the_same_room_cannot_be_booked_twice(cleanup):
    room = get_booking_options(1).rooms[0]
    cleanup.append(create_booking(group_id=1, trip_id=1, stateroom_id=room.stateroom_id))
    with pytest.raises(BookingRejectedError):
        create_booking(group_id=2, trip_id=1, stateroom_id=room.stateroom_id)


@needs_mysql
def test_a_room_on_another_ship_is_refused():
    trip_ship = _run("SELECT SHIP_ID FROM ADH_TRIP WHERE TRIP_ID = 1")[0][0]
    other_room = _run("SELECT MIN(STATEROOM_ID) FROM ADH_STATEROOM WHERE SHIP_ID <> %s",
                      (trip_ship,))[0][0]
    with pytest.raises(BookingRejectedError, match="ship"):
        create_booking(group_id=1, trip_id=1, stateroom_id=other_room)


@needs_mysql
def test_nothing_is_saved_when_a_package_is_for_someone_outside_the_group():
    room = get_booking_options(1).rooms[0]
    outsider = _run("SELECT MIN(CUSTOMER_ID) FROM ADH_CUSTOMER WHERE GROUP_ID <> 1")[0][0]
    before = _run("SELECT COUNT(*) FROM ADH_BOOKING")[0][0]

    with pytest.raises(BookingRejectedError, match="group"):
        create_booking(group_id=1, trip_id=1, stateroom_id=room.stateroom_id,
                       packages=[(outsider, 1)])

    assert _run("SELECT COUNT(*) FROM ADH_BOOKING")[0][0] == before


@needs_mysql
def test_creating_a_trip_saves_a_price_for_every_room_type_on_the_ship(act_as_admin):
    client = TestClient(app)
    ship_id = _run("SELECT SHIP_ID FROM ADH_TRIP WHERE TRIP_ID = 1")[0][0]
    room_types = client.get(f"/ship_room_types/{ship_id}").json()["room_types"]
    assert room_types

    start = date.today() + timedelta(days=400)
    trip = {"ship_id": ship_id, "start_date": str(start),
            "end_date": str(start + timedelta(days=5)), "port_stops": []}

    # Missing one room type: refused, and no trip is left behind.
    before = _run("SELECT COUNT(*) FROM ADH_TRIP")[0][0]
    partial = [{"sr_type_id": t["SR_TYPE_ID"], "price_per_night": "100.00"} for t in room_types[1:]]
    assert client.post("/create_trip", json={**trip, "room_prices": partial}).status_code == 422
    assert _run("SELECT COUNT(*) FROM ADH_TRIP")[0][0] == before

    prices = [{"sr_type_id": t["SR_TYPE_ID"], "price_per_night": f"{100 + i * 50}.00"}
              for i, t in enumerate(room_types)]
    response = client.post("/create_trip", json={**trip, "room_prices": prices})
    assert response.status_code == 201
    trip_id = response.json()["trip_id"]
    try:
        saved = _run("SELECT COUNT(*), MIN(PRICE_PER_NIGHT) FROM ADH_TRIP_ROOM_PRICE "
                     "WHERE TRIP_ID = %s", (trip_id,))[0]
        assert saved[0] == len(room_types)
        assert saved[1] == Decimal("100.00")
        listed = {t["TRIP_ID"]: t for t in client.get("/available_trips").json()["trips"]}
        assert Decimal(str(listed[trip_id]["FROM_PRICE"])) == Decimal("100.00")
        # Bookable at those prices.
        assert {r.price_per_night for r in get_booking_options(trip_id).rooms} <= {
            Decimal(p["price_per_night"]) for p in prices}
    finally:
        _run("DELETE FROM ADH_TRIP WHERE TRIP_ID = %s", (trip_id,))  # prices cascade
