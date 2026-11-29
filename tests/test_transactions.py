"""Unit tests: prepared statements and all-or-nothing (transactional) registration."""

from datetime import date
from unittest.mock import MagicMock, patch

import mysql.connector
import pytest

from app.core.security import RegistrationData, hash_password
from app.repositories.user_repository import (
    DuplicateUsernameError,
    get_user_by_username,
    register_customer,
)

DATA = RegistrationData(
    username="grace.hopper",
    first_name="Grace",
    last_name="Hopper",
    dob=date(1985, 12, 9),
    street="100 Ocean Ave",
    city="New York",
    state="NY",
    zipcode="10001",
    country="USA",
    gender=None,
    nationality="American",
    email="grace@example.com",
    phone="212-555-0100",
    password="ValidPass123!",
)


def _mock_connection(fail_on: str | None = None, error: Exception | None = None):
    """A MagicMock connection whose cursor hands out ids and can fail on one table."""
    conn = MagicMock()
    cursor = MagicMock()
    conn.cursor.return_value = cursor
    cursor.fetchone.return_value = None  # username is free

    def execute(sql, params=None):
        text = " ".join(sql.split()).upper()
        if fail_on and fail_on in text:
            raise error
        if "INSERT INTO ADH_GROUP" in text:
            cursor.lastrowid = 11
        elif "INSERT INTO ADH_CUSTOMER" in text:
            cursor.lastrowid = 42
        elif "INSERT INTO ADH_USER_ACCOUNT" in text:
            cursor.lastrowid = 7

    cursor.execute.side_effect = execute
    return conn, cursor


@patch("app.database.session.get_connection")
def test_register_customer_uses_one_prepared_transaction_and_commits(mock_get_connection):
    conn, cursor = _mock_connection()
    mock_get_connection.return_value = conn

    user = register_customer(DATA, hash_password("ValidPass123!"))

    assert (user.group_id, user.customer_id, user.user_id) == (11, 42, 7)
    assert user.role == "CUSTOMER"
    conn.cursor.assert_called_once_with(prepared=True)
    assert conn.autocommit is False
    conn.commit.assert_called_once()
    conn.rollback.assert_not_called()
    cursor.close.assert_called_once()
    conn.close.assert_called_once()
    # Order matters: group first, then customer (needs group id), then login (needs customer id).
    tables = [" ".join(c.args[0].split()).upper() for c in cursor.execute.call_args_list]
    assert "ADH_GROUP" in tables[1]
    assert "ADH_CUSTOMER" in tables[2]
    assert "ADH_USER_ACCOUNT" in tables[3]


@patch("app.database.session.get_connection")
def test_register_customer_rolls_everything_back_when_the_login_insert_fails(mock_get_connection):
    conn, cursor = _mock_connection(
        fail_on="INSERT INTO ADH_USER_ACCOUNT",
        error=mysql.connector.DatabaseError("Simulated login insert failure"),
    )
    mock_get_connection.return_value = conn

    with pytest.raises(mysql.connector.DatabaseError, match="Simulated login"):
        register_customer(DATA, hash_password("ValidPass123!"))

    conn.commit.assert_not_called()
    conn.rollback.assert_called_once()
    cursor.close.assert_called_once()
    conn.close.assert_called_once()


@patch("app.database.session.get_connection")
def test_register_customer_turns_a_duplicate_username_race_into_a_clear_error(mock_get_connection):
    conn, _ = _mock_connection(
        fail_on="INSERT INTO ADH_USER_ACCOUNT",
        error=mysql.connector.IntegrityError(msg="Duplicate entry", errno=1062),
    )
    mock_get_connection.return_value = conn

    with pytest.raises(DuplicateUsernameError):
        register_customer(DATA, hash_password("ValidPass123!"))

    conn.commit.assert_not_called()
    conn.rollback.assert_called_once()


@patch("app.database.session.get_connection")
def test_register_customer_stops_before_inserting_when_username_exists(mock_get_connection):
    conn, cursor = _mock_connection()
    cursor.fetchone.return_value = (5,)  # username already used
    mock_get_connection.return_value = conn

    with pytest.raises(DuplicateUsernameError):
        register_customer(DATA, hash_password("ValidPass123!"))

    assert cursor.execute.call_count == 1  # only the SELECT ran
    conn.commit.assert_not_called()


@patch("app.database.session.get_connection")
def test_sql_injection_payload_passed_as_bound_parameter(mock_get_connection):
    conn, cursor = _mock_connection()
    mock_get_connection.return_value = conn

    payload = "' OR '1'='1' -- "
    assert get_user_by_username(payload) is None

    conn.cursor.assert_called_once_with(prepared=True)
    executed_sql, executed_params = cursor.execute.call_args.args
    assert "%s" in executed_sql
    assert payload not in executed_sql
    assert executed_params == (payload.strip().lower(),)
