from datetime import date
from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)


@patch("app.api.routes.trips.get_connection")
def test_create_trip_inserts_row_and_returns_generated_id(mock_get_connection):
    cursor = Mock()
    cursor.lastrowid = 42
    connection = Mock()
    connection.cursor.return_value = cursor
    mock_get_connection.return_value = connection

    response = client.post(
        "/trips",
        json={
            "start_date": "2027-01-10",
            "end_date": "2027-01-17",
            "ship_id": 1,
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "trip_id": 42,
        "start_date": "2027-01-10",
        "end_date": "2027-01-17",
        "ship_id": 1,
    }
    cursor.execute.assert_called_once_with(
        """
            INSERT INTO ADH_TRIP (START_DATE, END_DATE, SHIP_ID)
            VALUES (%s, %s, %s)
            """,
        (
            date(2027, 1, 10),
            date(2027, 1, 17),
            1,
        ),
    )
    connection.commit.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.trips.get_connection")
def test_create_trip_rejects_end_date_before_start_date(mock_get_connection):
    response = client.post(
        "/trips",
        json={
            "start_date": "2027-01-17",
            "end_date": "2027-01-10",
            "ship_id": 1,
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "end_date must be after start_date"
    mock_get_connection.assert_not_called()


@patch("app.api.routes.trips.get_connection")
def test_create_trip_rejects_unknown_ship(mock_get_connection):
    cursor = Mock()
    cursor.execute.side_effect = mysql.connector.IntegrityError(
        msg="foreign key constraint fails",
        errno=1452,
    )
    connection = Mock()
    connection.cursor.return_value = cursor
    mock_get_connection.return_value = connection

    response = client.post(
        "/trips",
        json={
            "start_date": "2027-01-10",
            "end_date": "2027-01-17",
            "ship_id": 999,
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "ship_id does not refer to an existing cruise ship"
    )
    connection.rollback.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.trips.get_connection")
def test_create_trip_returns_service_unavailable_on_database_error(
    mock_get_connection,
):
    mock_get_connection.side_effect = mysql.connector.Error("database unavailable")

    response = client.post(
        "/trips",
        json={
            "start_date": "2027-01-10",
            "end_date": "2027-01-17",
            "ship_id": 1,
        },
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Could not create trip in MySQL"
