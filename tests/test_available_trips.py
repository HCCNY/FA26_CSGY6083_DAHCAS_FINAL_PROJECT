"""Tests for the Book a cruise flow: get_available_trips(), GET /available_trips
and the /book-cruise page.

MySQL itself is never contacted: get_connection is replaced with a mock, so
these tests run without XAMPP.
"""

from datetime import date, datetime
from unittest.mock import MagicMock, patch

import mysql.connector
from fastapi.testclient import TestClient

from app.database.trips import get_available_trips
from main import app


client = TestClient(app)


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def fake_connection(*results):
    """A mock connection whose cursor returns each of results in turn from fetchall()."""
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchall.side_effect = list(results)
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value = cursor
    return connection, cursor


TRIP_ROWS = [
    {"TRIP_ID": 1, "START_DATE": date(2027, 1, 10), "END_DATE": date(2027, 1, 17),
     "NIGHTS": 7, "SHIP_ID": 1, "SHIP_NAME": "Ocean Waves"},
    {"TRIP_ID": 3, "START_DATE": date(2027, 2, 7), "END_DATE": date(2027, 2, 12),
     "NIGHTS": 5, "SHIP_ID": 3, "SHIP_NAME": "Starry Night"},
]
STOP_ROWS = [
    {"TRIP_ID": 1, "STOP_NO": 1, "PSTART_DATE": datetime(2027, 1, 10, 11), "PEND_DATE": datetime(2027, 1, 10, 16),
     "PORT_ID": 1, "PORT_NAME": "PortMiami", "CITY": "Miami", "COUNTRY": "USA"},
    {"TRIP_ID": 1, "STOP_NO": 2, "PSTART_DATE": datetime(2027, 1, 12, 8), "PEND_DATE": datetime(2027, 1, 12, 17),
     "PORT_ID": 8, "PORT_NAME": "Port of San Juan", "CITY": "San Juan", "COUNTRY": "Puerto Rico"},
]


# -----------------------------------------------------------------------------
# get_available_trips()
# -----------------------------------------------------------------------------

def test_query_only_returns_trips_starting_today_or_later():
    connection, cursor = fake_connection([], [])
    with patch("app.database.trips.get_connection", return_value=connection):
        get_available_trips()
    trips_sql = cursor.execute.call_args_list[0].args[0]
    assert "START_DATE >= CURDATE()" in trips_sql
    assert "ORDER BY t.START_DATE" in trips_sql


def test_trips_come_back_with_their_port_stops():
    connection, cursor = fake_connection([dict(r) for r in TRIP_ROWS], [dict(r) for r in STOP_ROWS])
    with patch("app.database.trips.get_connection", return_value=connection):
        trips = get_available_trips()

    assert [t["TRIP_ID"] for t in trips] == [1, 3]
    assert [s["PORT_NAME"] for s in trips[0]["PORT_STOPS"]] == ["PortMiami", "Port of San Juan"]
    assert "TRIP_ID" not in trips[0]["PORT_STOPS"][0]
    assert trips[1]["PORT_STOPS"] == []
    # The stops query passes the trip IDs as parameters, not pasted into the SQL.
    stops_sql, params = cursor.execute.call_args_list[1].args
    assert "IN (%s, %s)" in stops_sql
    assert params == [1, 3]


def test_no_upcoming_trips_skips_the_stops_query():
    connection, cursor = fake_connection([])
    with patch("app.database.trips.get_connection", return_value=connection):
        assert get_available_trips() == []
    assert cursor.execute.call_count == 1


# -----------------------------------------------------------------------------
# GET /available_trips
# -----------------------------------------------------------------------------

def test_endpoint_returns_trips_as_json():
    trips = [dict(TRIP_ROWS[0], PORT_STOPS=[])]
    with patch("app.api.routes.available_trips.get_available_trips", return_value=trips):
        response = client.get("/available_trips")
    assert response.status_code == 200
    assert response.json()["trips"][0]["SHIP_NAME"] == "Ocean Waves"
    assert response.json()["trips"][0]["START_DATE"] == "2027-01-10"


def test_endpoint_returns_an_empty_list_when_nothing_is_scheduled():
    with patch("app.api.routes.available_trips.get_available_trips", return_value=[]):
        response = client.get("/available_trips")
    assert response.status_code == 200
    assert response.json() == {"trips": []}


def test_endpoint_returns_503_when_mysql_is_unavailable():
    error = mysql.connector.Error("connection refused")
    with patch("app.api.routes.available_trips.get_available_trips", side_effect=error):
        response = client.get("/available_trips")
    assert response.status_code == 503


# -----------------------------------------------------------------------------
# /book-cruise page
# -----------------------------------------------------------------------------

def test_book_cruise_page():
    response = client.get("/book-cruise")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Upcoming voyages" in response.text
    assert "book-cruise.js" in response.text


def test_home_page_links_to_book_cruise():
    response = client.get("/")
    assert 'href="/book-cruise"' in response.text


def test_pages_ask_browsers_to_check_for_a_newer_copy():
    """Otherwise a browser can keep an old page that points at old scripts."""
    response = client.get("/book-cruise")
    assert response.headers["cache-control"] == "no-cache"
    assert 'book-cruise.js?v=' in response.text


# ---------------------------------------------------------------------------
# /available_trips/near_me: voyages leaving near the customer's home city
# ---------------------------------------------------------------------------

from app.services.trips_near_home import trips_near  # noqa: E402

BOSTON = {"lat": 42.3601, "lon": -71.0589}
PORTS = {1: {"lat": 40.665, "lon": -74.0725},   # Bayonne, NJ (~195 mi)
         2: {"lat": 25.7781, "lon": -80.1794},  # Miami (~1,250 mi)
         3: {"lat": 42.35, "lon": -71.04},      # Boston harbor
         4: None}                               # not placed yet


def _trip(trip_id, port_id, start, city="X", state="ST"):
    return {"TRIP_ID": trip_id, "START_DATE": start,
            "PORT_STOPS": [{"PORT_ID": port_id, "CITY": city, "STATE": state}]}


def test_nearby_voyages_come_closest_first_then_soonest():
    trips = [_trip(1, 2, "2027-01-01", "Miami", "FL"), _trip(2, 1, "2027-03-01", "Bayonne", "NJ"),
             _trip(3, 3, "2027-05-01", "Boston", "MA"), _trip(4, 1, "2027-02-01", "Bayonne", "NJ"),
             _trip(5, 4, "2027-01-05"), {"TRIP_ID": 6, "START_DATE": "2027-01-02", "PORT_STOPS": []}]

    found, nearby = trips_near(BOSTON, trips, PORTS)

    assert nearby is True
    assert [t["TRIP_ID"] for t in found] == [3, 4, 2]   # Miami is too far
    assert found[0]["HOME_CITY"] is True and found[0]["DEPARTS_FROM"] == "Boston, MA"
    assert found[1]["HOME_CITY"] is False and 150 < found[1]["MILES"] < 250


def test_with_nothing_nearby_the_closest_three_are_offered():
    trips = [_trip(i, 2, f"2027-0{i}-01") for i in range(1, 6)]

    found, nearby = trips_near(BOSTON, trips, PORTS)

    assert nearby is False
    assert [t["TRIP_ID"] for t in found] == [1, 2, 3]


def test_visitors_get_no_home_row():
    response = TestClient(app).get("/available_trips/near_me")

    assert response.status_code == 200
    assert response.json() == {"home": None, "located": False, "nearby": False, "trips": []}
