"""In-memory fake MySQL that understands the login/registration SQL we use.

It checks that application queries use prepared cursors and supports transactions
(commit keeps changes, rollback throws them away), so tests can prove that
registration is all-or-nothing without needing a real database.
"""

from copy import deepcopy
from datetime import date
from typing import Any

import mysql.connector

_JOIN = (
    "FROM ADH_USER_ACCOUNT U LEFT JOIN ADH_CUSTOMER C "
    "ON U.CUSTOMER_ID = C.CUSTOMER_ID"
)


class FakePreparedCursor:
    def __init__(self, connection: "FakeMySQLConnection", prepared: bool = False) -> None:
        self._connection = connection
        self.prepared = prepared
        self.lastrowid: int | None = None
        self._rows: list[tuple[Any, ...]] = []
        self.closed = False

    def _user_row(self, user: dict[str, Any]) -> tuple[Any, ...]:
        cust = self._connection.tx["customers"].get(user["CUSTOMER_ID"])
        return (
            user["USER_ID"],
            user["USERNAME"],
            user["ROLE"],
            user["CUSTOMER_ID"],
            cust["GROUP_ID"] if cust else None,
            cust["F_NAME"] if cust else None,
            cust["L_NAME"] if cust else None,
            cust["EMAIL"] if cust else None,
            cust["PHONE"] if cust else None,
            user["PASSWORD_HASH"],
        )

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        if not self.prepared:
            raise AssertionError("Expected cursor(prepared=True) for application queries.")

        normalized = " ".join(sql.split()).upper()
        self._connection.db.executed_queries.append((sql, params, self.prepared))
        tx = self._connection.tx
        self._rows = []

        if normalized == "SELECT USER_ID FROM ADH_USER_ACCOUNT WHERE USERNAME = %S":
            assert params is not None and len(params) == 1
            self._rows = [
                (u["USER_ID"],) for u in tx["users"].values() if u["USERNAME"] == params[0]
            ]
            return

        if normalized == "INSERT INTO ADH_GROUP () VALUES ()":
            group_id = tx["next"]["group"]
            tx["next"]["group"] += 1
            tx["groups"].add(group_id)
            self.lastrowid = group_id
            return

        if normalized.startswith("INSERT INTO ADH_CUSTOMER"):
            assert params is not None and len(params) == 13
            customer_id = tx["next"]["customer"]
            tx["next"]["customer"] += 1
            keys = (
                "F_NAME", "L_NAME", "DOB", "STREET", "CITY", "STATE", "ZIPCODE",
                "COUNTRY", "GENDER", "NATIONALITY", "EMAIL", "PHONE", "GROUP_ID",
            )
            tx["customers"][customer_id] = {"CUSTOMER_ID": customer_id, **dict(zip(keys, params))}
            self.lastrowid = customer_id
            return

        if normalized.startswith("INSERT INTO ADH_USER_ACCOUNT"):
            assert params is not None and len(params) == 4
            username, password_hash, role, customer_id = params
            if any(u["USERNAME"] == username for u in tx["users"].values()):
                raise mysql.connector.IntegrityError(msg="Duplicate entry", errno=1062)
            user_id = tx["next"]["user"]
            tx["next"]["user"] += 1
            tx["users"][user_id] = {
                "USER_ID": user_id,
                "USERNAME": username,
                "PASSWORD_HASH": password_hash,
                "ROLE": role,
                "CUSTOMER_ID": customer_id,
                "LAST_LOGIN_AT": None,
            }
            self.lastrowid = user_id
            return

        if normalized.endswith(_JOIN + " WHERE U.USERNAME = %S"):
            assert params is not None and len(params) == 1
            self._rows = [
                self._user_row(u) for u in tx["users"].values() if u["USERNAME"] == params[0]
            ]
            return

        if normalized.endswith(_JOIN + " WHERE U.USER_ID = %S"):
            assert params is not None and len(params) == 1
            user = tx["users"].get(int(params[0]))
            self._rows = [self._user_row(user)] if user else []
            return

        if normalized == "UPDATE ADH_USER_ACCOUNT SET LAST_LOGIN_AT = NOW() WHERE USER_ID = %S":
            assert params is not None and len(params) == 1
            user = tx["users"].get(int(params[0]))
            if user:
                user["LAST_LOGIN_AT"] = "now"
            return

        raise AssertionError(f"Unexpected SQL executed in fake DB: {sql}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows.pop(0) if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        rows = list(self._rows)
        self._rows.clear()
        return rows

    def close(self) -> None:
        self.closed = True


class FakeMySQLConnection:
    def __init__(self, db: "FakeAuthDatabase") -> None:
        self.db = db
        self.autocommit = True
        self.closed = False
        self.tx = deepcopy(db.state)

    def cursor(self, prepared: bool = False) -> FakePreparedCursor:
        return FakePreparedCursor(self, prepared=prepared)

    def commit(self) -> None:
        self.db.state = deepcopy(self.tx)
        self.db.commits += 1

    def rollback(self) -> None:
        self.tx = deepcopy(self.db.state)
        self.db.rollbacks += 1

    def close(self) -> None:
        self.closed = True


class FakeAuthDatabase:
    def __init__(self) -> None:
        self.state: dict[str, Any] = {
            "groups": set(),
            "customers": {},
            "users": {},
            "next": {"group": 1, "customer": 1, "user": 1},
        }
        self.commits = 0
        self.rollbacks = 0
        self.executed_queries: list[tuple[str, tuple[Any, ...] | None, bool]] = []

    # Handy views for assertions.
    @property
    def groups(self) -> set[int]:
        return self.state["groups"]

    @property
    def customers(self) -> dict[int, dict[str, Any]]:
        return self.state["customers"]

    @property
    def users(self) -> dict[int, dict[str, Any]]:
        return self.state["users"]

    def connect(self) -> FakeMySQLConnection:
        return FakeMySQLConnection(self)

    def seed_customer(
        self,
        *,
        username: str,
        password_hash: str,
        first_name: str = "Test",
        last_name: str = "Customer",
        email: str = "test@example.com",
        phone: str = "212-555-0100",
    ) -> tuple[int, int]:
        nxt = self.state["next"]
        group_id = nxt["group"]
        nxt["group"] += 1
        self.groups.add(group_id)
        customer_id = nxt["customer"]
        nxt["customer"] += 1
        self.customers[customer_id] = {
            "CUSTOMER_ID": customer_id,
            "F_NAME": first_name,
            "L_NAME": last_name,
            "DOB": date(1990, 1, 1),
            "STREET": "1 Pier Plaza",
            "CITY": "New York",
            "STATE": "NY",
            "ZIPCODE": "10001",
            "COUNTRY": "USA",
            "GENDER": None,
            "NATIONALITY": "American",
            "EMAIL": email,
            "PHONE": phone,
            "GROUP_ID": group_id,
        }
        user_id = nxt["user"]
        nxt["user"] += 1
        self.users[user_id] = {
            "USER_ID": user_id,
            "USERNAME": username,
            "PASSWORD_HASH": password_hash,
            "ROLE": "CUSTOMER",
            "CUSTOMER_ID": customer_id,
            "LAST_LOGIN_AT": None,
        }
        return customer_id, user_id

    def seed_admin(self, *, username: str, password_hash: str) -> int:
        nxt = self.state["next"]
        user_id = nxt["user"]
        nxt["user"] += 1
        self.users[user_id] = {
            "USER_ID": user_id,
            "USERNAME": username,
            "PASSWORD_HASH": password_hash,
            "ROLE": "ADMIN",
            "CUSTOMER_ID": None,
            "LAST_LOGIN_AT": None,
        }
        return user_id
