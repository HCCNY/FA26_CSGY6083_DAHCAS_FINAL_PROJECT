from datetime import datetime
from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)
STOP = {
    "stop_no": 2,
    "pstart_date": "2027-01-12T08:00:00",
    "pend_date": "2027-01-12T17:00:00",
    "trip_id": 7,
    "port_id": 3,
}


@patch("app.api.routes.create_port_stop.get_connection")
def test_create_port_stop_inserts_and_returns_key(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    mock_get_connection.return_value = connection

    response = client.post("/create_port_stop", json=STOP)

    assert response.status_code == 201
    assert response.json() == {"trip_id": 7, "stop_no": 2}
    sql, params = cursor.execute.call_args.args
    assert " ".join(sql.split()) == (
        "INSERT INTO ADH_PORT_STOP (STOP_NO, PSTART_DATE, PEND_DATE, TRIP_ID, PORT_ID) "
        "VALUES (%s, %s, %s, %s, %s)"
    )
    assert params == (2, datetime(2027, 1, 12, 8), datetime(2027, 1, 12, 17), 7, 3)
    connection.commit.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()

@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stop_no", 0), ("stop_no", 32768), ("trip_id", 0),
        ("port_id", 2147483648), ("pstart_date", "not-a-date"),
        ("pstart_date", "2027-01-12T08:00:00Z"),
        ("pend_date", "2027-01-12T17:00:00+05:00"),
        ("pstart_date", "2027-01-12T08:00:00.123"),
        ("pend_date", "2027-01-12T07:59:59"),
    ],
)
@patch("app.api.routes.create_port_stop.get_connection")
def test_create_port_stop_rejects_invalid_values(mock_get_connection, field, value):
    response = client.post("/create_port_stop", json={**STOP, field: value})

    assert response.status_code == 422
    mock_get_connection.assert_not_called()


@pytest.mark.parametrize("field", list(STOP))
@patch("app.api.routes.create_port_stop.get_connection")
def test_create_port_stop_requires_all_fields(mock_get_connection, field):
    response = client.post("/create_port_stop", json={k: v for k, v in STOP.items() if k != field})

    assert response.status_code == 422
    mock_get_connection.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (mysql.connector.IntegrityError("missing reference", errno=1452), 422,
         "trip_id or port_id does not refer to an existing record"),
        (mysql.connector.IntegrityError("duplicate key", errno=1062), 409,
         "Port stop conflicts with a database constraint"),
        (mysql.connector.Error("database failure"), 503, "Could not create port stop in MySQL"),
    ],
)
@patch("app.api.routes.create_port_stop.get_connection")
def test_create_port_stop_rolls_back_on_insert_error(mock_get_connection, error, status_code, detail):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = error
    mock_get_connection.return_value = connection

    response = client.post("/create_port_stop", json=STOP)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.create_port_stop.get_connection")
def test_create_port_stop_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")
    response = client.post("/create_port_stop", json=STOP)
    assert response.status_code == 503


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_deletes_by_composite_key(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 1
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port_stop/7/2")

    assert response.status_code == 200
    assert response.json() == {"message": "Port stop 2 for trip 7 deleted successfully"}
    sql, params = cursor.execute.call_args.args
    assert " ".join(sql.split()) == (
        "DELETE FROM ADH_PORT_STOP WHERE TRIP_ID = %s AND STOP_NO = %s"
    )
    assert params == (7, 2)
    connection.commit.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_returns_404_for_missing_stop(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 0
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port_stop/7/2")

    assert response.status_code == 404
    assert response.json() == {"detail": "Port stop 2 for trip 7 not found"}
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (mysql.connector.IntegrityError("constraint failure"), 409,
         "Port stop cannot be deleted due to database constraints"),
        (mysql.connector.Error("database failure"), 503, "Could not delete port stop from MySQL"),
    ],
)
@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_rolls_back_on_error(mock_get_connection, error, status_code, detail):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = error
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port_stop/7/2")

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")
    response = client.delete("/delete_port_stop/7/2")
    assert response.status_code == 503
