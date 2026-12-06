"""A tiny in-memory stand-in for MySQL that understands the payment queries.

It records every statement, so tests can prove we lock the booking row and use
prepared statements, and it behaves like a real transaction: an insert is only
kept if the transaction commits.
"""

from datetime import date
from decimal import Decimal
from typing import Any


class FakePaymentCursor:
    def __init__(self, connection: "FakePaymentConnection", prepared: bool = False) -> None:
        self._connection = connection
        self.prepared = prepared
        self.lastrowid: int | None = None
        self.closed = False
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        if not self.prepared:
            raise AssertionError("Expected cursor(prepared=True) for application queries.")

        text = " ".join(sql.split()).upper()
        db = self._connection.db
        db.queries.append((text, params))
        self._rows = []

        if db.deadlocks_to_raise and "FOR UPDATE" in text:
            db.deadlocks_to_raise -= 1
            import mysql.connector

            raise mysql.connector.Error(msg="Deadlock found", errno=1213)

        if text.startswith("SELECT GROUP_ID, INVOICE_DATE"):
            if "FOR UPDATE" in text:
                db.locked_bookings.append(params[0] if params else None)
            booking = db.booking
            if booking is not None and params and int(params[0]) == booking["booking_id"]:
                self._rows = [
                    (
                        booking["group_id"],
                        booking["invoice_date"],
                        booking["price_per_night"],
                        booking["trip_id"],
                    )
                ]
            return

        if "DATEDIFF" in text:
            self._rows = [(db.nights,)]
            return

        if "ADH_PACKAGE_BOOKED" in text:
            self._rows = list(db.packages)
            return

        if "COALESCE(SUM" in text:
            total = sum(
                (-p[2] if p[4] == "REFUND" else p[2] for p in self._connection.payments),
                Decimal("0.00"),
            )
            self._rows = [(total,)]
            return

        if text.startswith("SELECT TRANSACTION_ID"):
            self._rows = list(self._connection.payments)
            return

        if text.startswith("INSERT INTO ADH_TRANSACTION"):
            assert params is not None and len(params) == 4
            when, amount, method, booking_id = params
            transaction_id = self._connection.next_id
            self._connection.next_id += 1
            self._connection.payments.append(
                (transaction_id, when, Decimal(str(amount)), method, "PAYMENT")
            )
            self.lastrowid = transaction_id
            return

        raise AssertionError(f"Unexpected SQL executed in fake payments DB: {sql}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows.pop(0) if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows = list(self._rows)
        self._rows.clear()
        return rows

    def close(self) -> None:
        self.closed = True


class FakePaymentConnection:
    def __init__(self, db: "FakePaymentsDB") -> None:
        self.db = db
        self.autocommit = True
        self.closed = False
        self.payments = list(db.payments)
        self.next_id = db.next_transaction_id

    def cursor(self, prepared: bool = False) -> FakePaymentCursor:
        return FakePaymentCursor(self, prepared=prepared)

    def commit(self) -> None:
        self.db.payments = list(self.payments)
        self.db.next_transaction_id = self.next_id
        self.db.commits += 1

    def rollback(self) -> None:
        self.payments = list(self.db.payments)
        self.next_id = self.db.next_transaction_id
        self.db.rollbacks += 1

    def close(self) -> None:
        self.closed = True


class FakePaymentsDB:
    """One booking, its trip length, its packages and its payments."""

    def __init__(
        self,
        *,
        booking_id: int = 1001,
        group_id: int = 1,
        invoice_date: date = date(2026, 1, 10),
        price_per_night: str = "200.00",
        nights: int = 7,
        packages: list[tuple[str, str]] | None = None,
    ) -> None:
        self.booking = {
            "booking_id": booking_id,
            "group_id": group_id,
            "invoice_date": invoice_date,
            "price_per_night": Decimal(price_per_night),
            "trip_id": 500,
        }
        self.nights = nights
        # (RATE, RATE_TYPE) rows, one per customer who bought the package
        self.packages = [(Decimal(rate), kind) for rate, kind in (packages or [])]
        # (TRANSACTION_ID, date, amount, method, type)
        self.payments: list[tuple[int, date, Decimal, str, str]] = []
        self.next_transaction_id = 1
        self.queries: list[tuple[str, tuple[Any, ...] | None]] = []
        self.locked_bookings: list[Any] = []
        self.deadlocks_to_raise = 0
        self.commits = 0
        self.rollbacks = 0

    def connect(self) -> FakePaymentConnection:
        return FakePaymentConnection(self)
