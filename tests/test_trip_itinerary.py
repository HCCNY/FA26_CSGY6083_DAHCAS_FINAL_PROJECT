from datetime import date, datetime
from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)
TRIP = {
    "ship_id": 1,
    "start_date": "2027-01-10",
    "end_date": "2027-01-17",
    "port_stops": [
        {"stop_no": 1, "port_id": 3, "pstart_date": "2027-01-10T11:00",
         "pend_date": "2027-01-10T16:00"},
        {"stop_no": 2, "port_id": 4, "pstart_date": "2027-01-12T08:00",
         "pend_date": "2027-01-12T17:00"},
    ],
}


@patch("app.api.routes.create_trip.get_connection")
def test_trip_and_stops_commit_together(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.lastrowid = 42
    mock_get_connection.return_value = connection

    response = client.post("/create_trip", json=TRIP)

    assert response.status_code == 201
    assert response.json() == {
        "trip_id": 42, "ship_id": 1, "start_date": "2027-01-10", "end_date": "2027-01-17",
    }
    calls = cursor.execute.call_args_list
    assert len(calls) == 3
    assert calls[0].args[1] == (date(2027, 1, 10), date(2027, 1, 17), 1)
    assert "INSERT INTO ADH_PORT_STOP" in calls[1].args[0]
    assert calls[1].args[1] == (1, datetime(2027, 1, 10, 11), datetime(2027, 1, 10, 16), 42, 3)
    assert calls[2].args[1] == (2, datetime(2027, 1, 12, 8), datetime(2027, 1, 12, 17), 42, 4)
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.create_trip.get_connection")
def test_trip_without_stops_remains_supported(mock_get_connection):
    connection = Mock()
    connection.cursor.return_value.lastrowid = 42
    mock_get_connection.return_value = connection
    response = client.post("/create_trip", json={k: v for k, v in TRIP.items() if k != "port_stops"})
    assert response.status_code == 201
    assert connection.cursor.return_value.execute.call_count == 1
    connection.commit.assert_called_once()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stop_no", 2),
        ("pstart_date", "2027-01-09T12:00"),
        ("pend_date", "2027-01-18T12:00"),
        ("pend_date", "2027-01-10T11:00"),
        ("pstart_date", "2027-01-10T11:00:00Z"),
        ("pend_date", "2027-01-10T16:00:00.001"),
    ],
)
@patch("app.api.routes.create_trip.get_connection")
def test_invalid_itinerary_rejected_before_connection(mock_get_connection, field, value):
    stop = {**TRIP["port_stops"][0], field: value}
    response = client.post("/create_trip", json={**TRIP, "port_stops": [stop]})
    assert response.status_code == 422
    mock_get_connection.assert_not_called()


@patch("app.api.routes.create_trip.get_connection")
def test_overlapping_stops_rejected_before_connection(mock_get_connection):
    stops = [TRIP["port_stops"][0], {**TRIP["port_stops"][1],
             "pstart_date": "2027-01-10T15:00", "pend_date": "2027-01-10T17:00"}]
    response = client.post("/create_trip", json={**TRIP, "port_stops": stops})
    assert response.status_code == 422
    mock_get_connection.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (mysql.connector.IntegrityError("missing port", errno=1452), 422,
         "port_id does not refer to an existing port"),
        (mysql.connector.Error("database failure"), 503, "Could not create trip in MySQL"),
    ],
)
@patch("app.api.routes.create_trip.get_connection")
def test_stop_insert_failure_rolls_back_trip(mock_get_connection, error, status_code, detail):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.lastrowid = 42
    cursor.execute.side_effect = [None, None, error]
    mock_get_connection.return_value = connection

    response = client.post("/create_trip", json=TRIP)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.create_trip.get_connection")
def test_commit_failure_rolls_back_trip_and_stops(mock_get_connection):
    connection = Mock()
    connection.cursor.return_value.lastrowid = 42
    connection.commit.side_effect = mysql.connector.Error("commit failed")
    mock_get_connection.return_value = connection
    response = client.post("/create_trip", json=TRIP)
    assert response.status_code == 503
    connection.rollback.assert_called_once()
