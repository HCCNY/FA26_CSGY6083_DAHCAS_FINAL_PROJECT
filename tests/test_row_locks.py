"""What the row locks in the save queries allow and block, on the real database.

Saves lock the row they change with SELECT ... FOR UPDATE (exclusive) and the rows
they only check with LOCK IN SHARE MODE (shared). Both last until the transaction
commits. Ordinary reads never wait for either.
"""

from contextlib import contextmanager

import mysql.connector
import pytest

from app.database.mysql import get_connection
from tests.test_book_trip import needs_mysql

pytestmark = needs_mysql
LOCK_WAIT_TIMEOUT = 1205


@contextmanager
def transaction():
    """A connection in its own transaction that gives up on a lock after 1 second."""
    connection = get_connection()
    connection.autocommit = False
    cursor = connection.cursor()
    cursor.execute("SET SESSION innodb_lock_wait_timeout = 1")
    try:
        yield cursor
    finally:
        connection.rollback()
        cursor.close()
        connection.close()


def blocked(cursor, sql, params=()) -> bool:
    """True if the statement had to wait for another transaction's lock."""
    try:
        cursor.execute(sql, params)
        if cursor.with_rows:
            cursor.fetchall()
        return False
    except mysql.connector.Error as exc:
        if exc.errno == LOCK_WAIT_TIMEOUT:
            return True
        raise


def test_a_row_being_saved_can_be_read_but_not_changed():
    with transaction() as saving, transaction() as other:
        saving.execute("SELECT BOOKING_ID FROM ADH_BOOKING WHERE BOOKING_ID = 1001 FOR UPDATE")
        saving.fetchall()

        # Reading it is fine (no wait)...
        assert not blocked(other, "SELECT * FROM ADH_BOOKING WHERE BOOKING_ID = 1001")
        # ...but locking or changing it waits until the save commits.
        assert blocked(other, "SELECT BOOKING_ID FROM ADH_BOOKING WHERE BOOKING_ID = 1001 FOR UPDATE")
        assert blocked(other, "UPDATE ADH_BOOKING SET INVOICE_DATE = INVOICE_DATE WHERE BOOKING_ID = 1001")


def test_a_share_locked_row_can_be_read_and_share_locked_but_not_changed():
    with transaction() as checking, transaction() as other:
        checking.execute("SELECT PACKAGE_ID FROM ADH_PACKAGE WHERE PACKAGE_ID = 1 LOCK IN SHARE MODE")
        checking.fetchall()

        assert not blocked(other, "SELECT * FROM ADH_PACKAGE WHERE PACKAGE_ID = 1")
        assert not blocked(other, "SELECT PACKAGE_ID FROM ADH_PACKAGE WHERE PACKAGE_ID = 1 LOCK IN SHARE MODE")
        assert blocked(other, "UPDATE ADH_PACKAGE SET RATE = RATE WHERE PACKAGE_ID = 1")


def test_saves_use_these_locks():
    """The save queries themselves carry the lock clauses."""
    import inspect

    from app.repositories import admin_booking_repository, admin_customer_repository, admin_trip_repository

    booking = inspect.getsource(admin_booking_repository.update_booking)
    assert "FOR UPDATE" in booking and booking.count("LOCK IN SHARE MODE") >= 3
    assert "LOCK IN SHARE MODE" in inspect.getsource(admin_trip_repository.update_trip_dates)
    customer = inspect.getsource(admin_customer_repository.update_customer)
    assert "FOR UPDATE" in customer and "LOCK IN SHARE MODE" in customer
