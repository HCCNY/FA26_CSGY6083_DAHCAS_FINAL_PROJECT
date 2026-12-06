from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)

PORT = {
    "port_name": "PortMiami",
    "street": "1015 N America Way",
    "city": "Miami",
    "state": "FL",
    "zipcode": "00123",
    "country": "USA",
    "nearest_airport": "Miami International Airport",
    "parking_capacity": 500,
}


@patch("app.api.routes.create_port.get_connection")
def test_create_port_inserts_and_returns_generated_id(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.lastrowid = 42
    mock_get_connection.return_value = connection

    response = client.post("/create_port", json=PORT)

    assert response.status_code == 201
    assert response.json() == {"port_id": 42}
    sql, params = cursor.execute.call_args.args
    assert " ".join(sql.split()) == (
        "INSERT INTO ADH_PORT (PORT_NAME, STREET, CITY, STATE, ZIPCODE, COUNTRY, "
        "NEAREST_AIRPORT, PARKING_CAPACITY) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
    )
    assert params == (
        "PortMiami", "1015 N America Way", "Miami", "FL", "00123", "USA",
        "Miami International Airport", 500,
    )
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.create_port.get_connection")
def test_create_port_accepts_missing_optional_fields(mock_get_connection):
    connection = Mock()
    connection.cursor.return_value.lastrowid = 9
    mock_get_connection.return_value = connection
    port = {key: value for key, value in PORT.items()
            if key not in {"state", "zipcode", "parking_capacity"}}

    response = client.post("/create_port", json=port)

    assert response.status_code == 201
    assert response.json() == {"port_id": 9}
    assert connection.cursor.return_value.execute.call_args.args[1] == (
        "PortMiami", "1015 N America Way", "Miami", None, None, "USA",
        "Miami International Airport", None,
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("port_name", "  "),
        ("port_name", "x" * 101),
        ("street", "x" * 151),
        ("city", "x" * 101),
        ("state", "fl"),
        ("state", "FL\n"),
        ("zipcode", "1234"),
        ("zipcode", "1234a"),
        ("zipcode", "１２３４５"),
        ("country", "x" * 31),
        ("nearest_airport", "x" * 51),
        ("parking_capacity", -1),
        ("parking_capacity", 1000),
        ("parking_capacity", 1.5),
    ],
)
@patch("app.api.routes.create_port.get_connection")
def test_create_port_rejects_invalid_fields(mock_get_connection, field, value):
    response = client.post("/create_port", json={**PORT, field: value})

    assert response.status_code == 422
    mock_get_connection.assert_not_called()


@pytest.mark.parametrize("field", ["port_name", "street", "city", "country", "nearest_airport"])
@patch("app.api.routes.create_port.get_connection")
def test_create_port_requires_mandatory_fields(mock_get_connection, field):
    port = {key: value for key, value in PORT.items() if key != field}

    response = client.post("/create_port", json=port)

    assert response.status_code == 422
    mock_get_connection.assert_not_called()

@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (mysql.connector.IntegrityError("constraint failure"), 409,
         "Port conflicts with a database constraint"),
        (mysql.connector.Error("database failure"), 503,
         "Could not create port in MySQL"),
    ],
)
@patch("app.api.routes.create_port.get_connection")
def test_create_port_rolls_back_on_insert_error(mock_get_connection, error, status_code, detail):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = error
    mock_get_connection.return_value = connection

    response = client.post("/create_port", json=PORT)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.create_port.get_connection")
def test_create_port_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")

    response = client.post("/create_port", json=PORT)

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not create port in MySQL"}
