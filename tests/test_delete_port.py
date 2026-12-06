from unittest.mock import Mock, patch

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("act_as_admin")

client = TestClient(app)


@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_deletes_and_commits(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 1
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port/42")

    assert response.status_code == 200
    assert response.json() == {"message": "Port with ID 42 deleted successfully"}
    sql, params = cursor.execute.call_args.args
    assert " ".join(sql.split()) == "DELETE FROM ADH_PORT WHERE PORT_ID = %s"
    assert params == (42,)
    connection.commit.assert_called_once()
    connection.rollback.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_returns_404_for_missing_port(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 0
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port/42")

    assert response.status_code == 404
    assert response.json() == {"detail": "Port with ID 42 not found"}
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (mysql.connector.IntegrityError("port is referenced", errno=1451), 409,
         "Port cannot be deleted due to database constraints"),
        (mysql.connector.Error("database failure"), 503,
         "Could not delete port from MySQL"),
    ],
)
@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_rolls_back_on_database_error(
    mock_get_connection, error, status_code, detail
):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.execute.side_effect = error
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port/42")

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_rolls_back_on_commit_failure(mock_get_connection):
    connection = Mock()
    cursor = connection.cursor.return_value
    cursor.rowcount = 1
    connection.commit.side_effect = mysql.connector.Error("commit failed")
    mock_get_connection.return_value = connection

    response = client.delete("/delete_port/42")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not delete port from MySQL"}
    connection.rollback.assert_called_once()
    cursor.close.assert_called_once()
    connection.close.assert_called_once()


@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_returns_503_on_connection_error(mock_get_connection):
    mock_get_connection.side_effect = mysql.connector.Error("connection failed")

    response = client.delete("/delete_port/42")

    assert response.status_code == 503
    assert response.json() == {"detail": "Could not delete port from MySQL"}


@patch("app.api.routes.delete_port.get_connection")
def test_delete_port_rejects_non_integer_id(mock_get_connection):
    response = client.delete("/delete_port/not-a-number")

    assert response.status_code == 422
    mock_get_connection.assert_not_called()
