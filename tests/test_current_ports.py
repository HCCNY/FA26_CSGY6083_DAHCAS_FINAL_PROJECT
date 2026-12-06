from unittest.mock import Mock, patch

import mysql.connector
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


@patch("app.api.routes.current_ports.get_connection")
def test_current_ports_returns_all_requested_columns(mock_get_connection):
    ports = [
        {
            "PORT_ID": 1,
            "PORT_NAME": "PortMiami",
            "STREET": "1015 N America Way",
            "CITY": "Miami",
            "STATE": "FL",
            "ZIPCODE": "33132",
            "COUNTRY": "USA",
            "NEAREST_AIRPORT": "Miami International Airport",
            "PARKING_CAPACITY": 500,
        },
        {
            "PORT_ID": 2,
            "PORT_NAME": "International Port",
            "STREET": "1 Harbor Road",
            "CITY": "Nassau",
            "STATE": None,
            "ZIPCODE": None,
            "COUNTRY": "Bahamas",
            "NEAREST_AIRPORT": "Nassau International Airport",
            "PARKING_CAPACITY": None,
        },
    ]
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = ports
    mock_get_connection.return_value = connection

    response = client.get("/current_ports")

    assert response.status_code == 200
    assert response.json() == {"ports": ports}
    connection.cursor.assert_called_once_with(dictionary=True)
    assert " ".join(cursor.execute.call_args.args[0].split()) == (
        "SELECT PORT_ID, PORT_NAME, STREET, CITY, STATE, ZIPCODE, COUNTRY, "
        "NEAREST_AIRPORT, PARKING_CAPACITY FROM ADH_PORT ORDER BY PORT_ID"
    )
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_ports.get_connection")
def test_current_ports_returns_empty_list(mock_get_connection):
    connection = Mock()
    connection.cursor.return_value.fetchall.return_value = []
    mock_get_connection.return_value = connection

    response = client.get("/current_ports")

    assert response.status_code == 200
    assert response.json() == {"ports": []}
    connection.cursor.return_value.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_ports.get_connection")
def test_current_ports_returns_503_on_query_error(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = mysql.connector.Error("query failed")
    mock_get_connection.return_value = connection

    response = client.get("/current_ports")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not retrieve ports from MySQL"}
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.current_ports.get_connection")
def test_current_ports_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")

    response = client.get("/current_ports")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not retrieve ports from MySQL"}
