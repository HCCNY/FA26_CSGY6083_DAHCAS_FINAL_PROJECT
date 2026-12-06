import logging
from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)


def _connection(rowcount=1, execute_error=None):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = rowcount
    if execute_error:
        cursor.execute.side_effect = execute_error
    return connection


@patch("app.api.routes.delete_trip.get_connection")
def test_delete_trip_logs_request_and_commit(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection()

    assert client.delete("/delete_trip/7").status_code == 200
    assert "Delete trip request received trip_id=7" in caplog.text
    assert "Committed trip deletion trip_id=7" in caplog.text


@patch("app.api.routes.delete_trip.get_connection")
def test_delete_trip_not_found_logs_warning(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection(rowcount=0)

    assert client.delete("/delete_trip/7").status_code == 404
    assert "trip_id=7 not found" in caplog.text
    assert "Committed" not in caplog.text


@patch("app.api.routes.delete_trip.get_connection")
def test_delete_trip_constraint_error_logs_and_rolls_back(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    connection = _connection(execute_error=mysql.connector.IntegrityError("fk"))
    mock_connection.return_value = connection

    assert client.delete("/delete_trip/7").status_code == 409
    assert "blocked by constraints trip_id=7" in caplog.text
    assert "Rolled back trip deletion trip_id=7" in caplog.text
    connection.rollback.assert_called_once()


@patch("app.api.routes.delete_trip.get_connection")
def test_delete_trip_db_error_logs_and_rolls_back(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection(
        execute_error=mysql.connector.Error("down")
    )

    assert client.delete("/delete_trip/7").status_code == 503
    assert "Database error deleting trip trip_id=7" in caplog.text
    assert "Rolled back trip deletion trip_id=7" in caplog.text


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_logs_request_and_commit(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection()

    assert client.delete("/delete_port_stop/7/2").status_code == 200
    assert "Delete port stop request received trip_id=7 stop_no=2" in caplog.text
    assert "Committed port stop deletion trip_id=7 stop_no=2" in caplog.text


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_not_found_logs_warning(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection(rowcount=0)

    assert client.delete("/delete_port_stop/7/2").status_code == 404
    assert "trip_id=7 stop_no=2 not found" in caplog.text


@patch("app.api.routes.delete_port_stop.get_connection")
def test_delete_port_stop_db_error_logs_and_rolls_back(mock_connection, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    mock_connection.return_value = _connection(
        execute_error=mysql.connector.Error("down")
    )

    assert client.delete("/delete_port_stop/7/2").status_code == 503
    assert "Database error deleting port stop trip_id=7 stop_no=2" in caplog.text
    assert "Rolled back port stop deletion trip_id=7 stop_no=2" in caplog.text
