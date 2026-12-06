from datetime import datetime
from unittest.mock import Mock, patch

import mysql.connector
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


@patch("app.api.routes.current_port_stops.get_connection")
def test_current_port_stops_returns_requested_columns(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = [
        {
            "STOP_NO": 1,
            "PSTART_DATE": datetime(2027, 1, 10, 11),
            "PEND_DATE": datetime(2027, 1, 10, 16),
            "TRIP_ID": 1,
            "PORT_ID": 2,
        },
        {
            "STOP_NO": 2,
            "PSTART_DATE": datetime(2027, 1, 12, 8),
            "PEND_DATE": datetime(2027, 1, 12, 17),
            "TRIP_ID": 1,
            "PORT_ID": 3,
        },
    ]
    mock_get_connection.return_value = connection

    response = client.get("/current_port_stops")

    assert response.status_code == 200
    assert response.json() == {
        "port_stops": [
            {
                "STOP_NO": 1,
                "PSTART_DATE": "2027-01-10T11:00:00",
                "PEND_DATE": "2027-01-10T16:00:00",
                "TRIP_ID": 1,
                "PORT_ID": 2,
            },
            {
                "STOP_NO": 2,
                "PSTART_DATE": "2027-01-12T08:00:00",
                "PEND_DATE": "2027-01-12T17:00:00",
                "TRIP_ID": 1,
                "PORT_ID": 3,
            },
        ]
    }
    connection.cursor.assert_called_once_with(dictionary=True)
    assert " ".join(cursor.execute.call_args.args[0].split()) == (
        "SELECT STOP_NO, PSTART_DATE, PEND_DATE, TRIP_ID, PORT_ID "
        "FROM ADH_PORT_STOP ORDER BY TRIP_ID, STOP_NO"
    )
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_port_stops.get_connection")
def test_current_port_stops_returns_empty_list(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = []
    mock_get_connection.return_value = connection

    response = client.get("/current_port_stops")

    assert response.status_code == 200
    assert response.json() == {"port_stops": []}
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_port_stops.get_connection")
def test_current_port_stops_returns_503_on_query_error(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = mysql.connector.Error("query failed")
    mock_get_connection.return_value = connection

    response = client.get("/current_port_stops")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not retrieve port stops from MySQL"}
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_port_stops.get_connection")
def test_current_port_stops_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")

    response = client.get("/current_port_stops")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not retrieve port stops from MySQL"}
