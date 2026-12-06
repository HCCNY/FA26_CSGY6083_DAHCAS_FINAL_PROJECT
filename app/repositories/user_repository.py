"""Login and customer database access (ADH_USER_ACCOUNT, ADH_CUSTOMER, ADH_GROUP).

Every query uses %s placeholders with a prepared cursor, so user input is never
pasted into the SQL text. That is our SQL injection protection.
"""

from dataclasses import dataclass

import mysql.connector

from app.core.security import RegistrationData, normalize_username
from app.database.session import db_cursor, db_transaction, decode_db_value

MYSQL_DUPLICATE_ENTRY_ERRNO = 1062

ROLE_CUSTOMER = "CUSTOMER"
ROLE_ADMIN = "ADMIN"


class DuplicateUsernameError(Exception):
    """Raised when a username is already taken."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Safe user representation for routes and templates (never holds the password hash)."""

    user_id: int
    username: str
    role: str
    customer_id: int | None
    group_id: int | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None

    @property
    def is_customer(self) -> bool:
        return self.role == ROLE_CUSTOMER

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def display_name(self) -> str:
        full_name = " ".join(
            part for part in (self.first_name, self.last_name) if part
        ).strip()
        return full_name or self.username


@dataclass(frozen=True)
class UserRecord:
    """Internal record that also carries the bcrypt hash, only used while logging in."""

    user: AuthenticatedUser
    password_hash: str


# Columns 0-3 come from ADH_USER_ACCOUNT, 4-9 from ADH_CUSTOMER (NULL for an admin).
_SELECT_USER = """
    SELECT
        u.USER_ID,
        u.USERNAME,
        u.ROLE,
        u.CUSTOMER_ID,
        c.GROUP_ID,
        c.F_NAME,
        c.L_NAME,
        c.EMAIL,
        c.PHONE,
        u.PASSWORD_HASH
    FROM ADH_USER_ACCOUNT u
    LEFT JOIN ADH_CUSTOMER c ON u.CUSTOMER_ID = c.CUSTOMER_ID
"""


def _opt_str(value: object) -> str | None:
    if value is None:
        return None
    return str(decode_db_value(value))


def _opt_int(value: object) -> int | None:
    return int(value) if value is not None else None


def _row_to_user(row: tuple) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=int(row[0]),
        username=str(decode_db_value(row[1])),
        role=str(decode_db_value(row[2])).upper(),
        customer_id=_opt_int(row[3]),
        group_id=_opt_int(row[4]),
        first_name=_opt_str(row[5]),
        last_name=_opt_str(row[6]),
        email=_opt_str(row[7]),
        phone=_opt_str(row[8]),
    )


def get_user_by_username(username: str) -> UserRecord | None:
    """Find a login by username (used at sign-in). Returns None if it does not exist."""
    sql = _SELECT_USER + " WHERE u.USERNAME = %s"
    with db_cursor() as cursor:
        cursor.execute(sql, (normalize_username(username),))
        row = cursor.fetchone()
    if row is None:
        return None
    return UserRecord(
        user=_row_to_user(row),
        password_hash=str(decode_db_value(row[9])),
    )


def get_user_by_id(user_id: int) -> AuthenticatedUser | None:
    """Find a logged-in user by id (used on every request that reads the session)."""
    sql = _SELECT_USER + " WHERE u.USER_ID = %s"
    with db_cursor() as cursor:
        cursor.execute(sql, (int(user_id),))
        row = cursor.fetchone()
    if row is None:
        return None
    return _row_to_user(row)


def record_login(user_id: int) -> None:
    """Remember when this user last signed in."""
    sql = "UPDATE ADH_USER_ACCOUNT SET LAST_LOGIN_AT = NOW() WHERE USER_ID = %s"
    with db_transaction() as cursor:
        cursor.execute(sql, (int(user_id),))


def register_customer(
    data: RegistrationData, password_hash: str
) -> AuthenticatedUser:
    """Create a group, a customer and a login in ONE database transaction.

    Every customer must belong to a group (ADH_CUSTOMER.GROUP_ID is NOT NULL), so a
    new sign-up starts a new group of one. If any step fails, MySQL rolls back all
    of them, so we never leave a customer without a login or a group without a
    customer.
    """
    check_username_sql = "SELECT USER_ID FROM ADH_USER_ACCOUNT WHERE USERNAME = %s"
    insert_group_sql = "INSERT INTO ADH_GROUP () VALUES ()"
    insert_customer_sql = """
        INSERT INTO ADH_CUSTOMER
            (F_NAME, L_NAME, DOB, STREET, CITY, STATE, ZIPCODE, COUNTRY,
             GENDER, NATIONALITY, EMAIL, PHONE, GROUP_ID)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    insert_account_sql = """
        INSERT INTO ADH_USER_ACCOUNT (USERNAME, PASSWORD_HASH, ROLE, CUSTOMER_ID)
        VALUES (%s, %s, %s, %s)
    """

    try:
        with db_transaction() as cursor:
            cursor.execute(check_username_sql, (data.username,))
            if cursor.fetchone() is not None:
                raise DuplicateUsernameError("That username is already taken.")

            cursor.execute(insert_group_sql)
            group_id = int(cursor.lastrowid)

            cursor.execute(
                insert_customer_sql,
                (
                    data.first_name,
                    data.last_name,
                    data.dob,
                    data.street,
                    data.city,
                    data.state,
                    data.zipcode,
                    data.country,
                    data.gender,
                    data.nationality,
                    data.email,
                    data.phone,
                    group_id,
                ),
            )
            customer_id = int(cursor.lastrowid)

            cursor.execute(
                insert_account_sql,
                (data.username, password_hash, ROLE_CUSTOMER, customer_id),
            )
            user_id = int(cursor.lastrowid)
    except mysql.connector.IntegrityError as exc:
        # Someone else took the username between our check and our insert.
        if getattr(exc, "errno", None) == MYSQL_DUPLICATE_ENTRY_ERRNO:
            raise DuplicateUsernameError("That username is already taken.") from exc
        raise

    return AuthenticatedUser(
        user_id=user_id,
        username=data.username,
        role=ROLE_CUSTOMER,
        customer_id=customer_id,
        group_id=group_id,
        first_name=data.first_name,
        last_name=data.last_name,
        email=data.email,
        phone=data.phone,
    )


# --- the signed-in user's own account page --------------------------------------

PROFILE_FIELDS = (
    "first_name", "last_name", "dob", "gender", "street", "city", "state",
    "zipcode", "country", "nationality", "email", "phone",
)


def get_customer_profile(customer_id: int) -> dict | None:
    """A customer's details as strings, ready to fill the account form. None if missing."""
    sql = (
        "SELECT F_NAME, L_NAME, DOB, GENDER, STREET, CITY, STATE, ZIPCODE, COUNTRY, "
        "NATIONALITY, EMAIL, PHONE FROM ADH_CUSTOMER WHERE CUSTOMER_ID = %s"
    )
    with db_cursor() as cursor:
        cursor.execute(sql, (int(customer_id),))
        row = cursor.fetchone()
    if row is None:
        return None
    values = []
    for value in row:
        if value is None:
            values.append("")
        elif hasattr(value, "isoformat"):  # the date of birth
            values.append(value.isoformat())
        else:
            values.append(str(decode_db_value(value)))
    return dict(zip(PROFILE_FIELDS, values))


def get_password_hash(user_id: int) -> str | None:
    """The stored bcrypt hash for a login, to check a 'current password'. None if missing."""
    with db_cursor() as cursor:
        cursor.execute("SELECT PASSWORD_HASH FROM ADH_USER_ACCOUNT WHERE USER_ID = %s", (int(user_id),))
        row = cursor.fetchone()
    return None if row is None else str(decode_db_value(row[0]))


def set_password_hash(user_id: int, password_hash: str) -> None:
    """Store a new password hash (never the password itself) for a login."""
    with db_transaction() as cursor:
        cursor.execute(
            "UPDATE ADH_USER_ACCOUNT SET PASSWORD_HASH = %s WHERE USER_ID = %s",
            (password_hash, int(user_id)),
        )
