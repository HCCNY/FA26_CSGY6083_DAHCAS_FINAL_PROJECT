import logging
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
    ],
}


@patch("app.api.routes.create_trip.get_connection")
def test_trip_creation_logs_received_stops_and_commit(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    connection = Mock()
    connection.cursor.return_value.lastrowid = 42
    mock_connection.return_value = connection

    response = client.post("/create_trip", json=TRIP)

    assert response.status_code == 201
    assert "Creating trip ship_id=1 start_date=2027-01-10 end_date=2027-01-17 port_stop_count=1" in caplog.text
    assert "Inserting port stop trip_id=42 stop_no=1 port_id=3" in caplog.text
    assert "Committed trip trip_id=42 port_stop_count=1" in caplog.text


@patch("app.api.routes.create_trip.get_connection")
def test_failed_stop_insert_logs_rollback_without_success(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.lastrowid = 42
    cursor.execute.side_effect = [None, mysql.connector.Error("insert failed")]
    mock_connection.return_value = connection

    response = client.post("/create_trip", json=TRIP)

    assert response.status_code == 503
    assert "Inserting port stop trip_id=42 stop_no=1 port_id=3" in caplog.text
    assert "Trip creation failed due to a database or configuration error" in caplog.text
    assert "Rolled back trip creation" in caplog.text
    assert "Committed trip" not in caplog.text


@patch("app.api.routes.create_port_stop.get_connection")
def test_standalone_port_stop_logs_commit(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = Mock()
    stop = {**TRIP["port_stops"][0], "trip_id": 42}

    response = client.post("/create_port_stop", json=stop)

    assert response.status_code == 201
    assert "Creating port stop trip_id=42 stop_no=1 port_id=3" in caplog.text
    assert "Committed port stop trip_id=42 stop_no=1 port_id=3" in caplog.text


@patch("app.api.routes.create_port.get_connection")
def test_port_creation_logs_commit(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    connection = Mock()
    connection.cursor.return_value.lastrowid = 7
    mock_connection.return_value = connection

    response = client.post("/create_port", json={
        "port_name": "Test Port", "street": "Harbor Road", "city": "Nassau",
        "country": "Bahamas", "nearest_airport": "Nassau Airport",
    })

    assert response.status_code == 201
    assert "Creating port port_name='Test Port'" in caplog.text
    assert "Committed port port_id=7 port_name='Test Port'" in caplog.text
