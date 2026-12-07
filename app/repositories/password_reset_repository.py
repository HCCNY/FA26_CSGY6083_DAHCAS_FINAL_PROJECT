"""Password reset links: make one for a customer login, check one, and use one.

Only the SHA-256 of a token is stored, so a copy of the database can't be used to reset
anyone's password. Times come from MySQL (NOW()) so they agree with each other. Every
query uses %s placeholders; the only text put into SQL is the fixed constants below.
"""

import hashlib
import hmac
import secrets

from app.core.security import normalize_email, normalize_username
from app.database.session import db_cursor, db_transaction, decode_db_value

TOKEN_LIFETIME_MINUTES = 15
COOLDOWN_SECONDS = 60  # at most one new link per account per minute


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def find_customer_login(username: str, email: str) -> int | None:
    """USER_ID of the customer login with this username AND this email, else None.

    Admin logins are never returned: they have no customer email to check.
    """
    username = normalize_username(username)
    email = normalize_email(email)
    if not username or not email:
        return None
    with db_cursor() as cursor:
        cursor.execute(
            """
            SELECT u.USER_ID, c.EMAIL
            FROM ADH_USER_ACCOUNT u
            JOIN ADH_CUSTOMER c ON c.CUSTOMER_ID = u.CUSTOMER_ID
            WHERE u.USERNAME = %s AND u.ROLE = 'CUSTOMER'
            """,
            (username,),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    stored = normalize_email(str(decode_db_value(row[1])))
    return int(row[0]) if hmac.compare_digest(stored, email) else None


def create_reset_token(user_id: int) -> str | None:
    """Make a new single-use token for this login and return it (None if one was made
    under a minute ago). Any older link for the login is removed, so only the newest works."""
    token = secrets.token_urlsafe(32)
    with db_transaction() as cursor:
        # Lock the login row so two requests for it can't both pass the cooldown check.
        cursor.execute(
            "SELECT USER_ID FROM ADH_USER_ACCOUNT WHERE USER_ID = %s FOR UPDATE", (int(user_id),)
        )
        if cursor.fetchone() is None:
            return None
        cursor.execute(
            "SELECT COUNT(*) FROM ADH_PASSWORD_RESET WHERE USER_ID = %s "
            f"AND CREATED_AT > DATE_SUB(NOW(), INTERVAL {COOLDOWN_SECONDS} SECOND)",
            (int(user_id),),
        )
        if cursor.fetchone()[0]:
            return None
        cursor.execute("DELETE FROM ADH_PASSWORD_RESET WHERE USER_ID = %s", (int(user_id),))
        cursor.execute(
            "INSERT INTO ADH_PASSWORD_RESET (USER_ID, TOKEN_HASH, EXPIRES_AT) "
            f"VALUES (%s, %s, DATE_ADD(NOW(), INTERVAL {TOKEN_LIFETIME_MINUTES} MINUTE))",
            (int(user_id), hash_token(token)),
        )
    return token


def token_is_valid(token: str) -> bool:
    """True if the token exists, is unused and has not expired."""
    if not token:
        return False
    with db_cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) FROM ADH_PASSWORD_RESET "
            "WHERE TOKEN_HASH = %s AND USED_AT IS NULL AND EXPIRES_AT > NOW()",
            (hash_token(token),),
        )
        return bool(cursor.fetchone()[0])


def redeem_token(token: str, new_password_hash: str) -> bool:
    """Use the token to set the new password, in one transaction. False if it is invalid.

    The token row is locked first, so two people using the same link at once can't both
    succeed: the second waits, then finds it already used.
    """
    if not token:
        return False
    with db_transaction() as cursor:
        cursor.execute(
            "SELECT RESET_ID, USER_ID FROM ADH_PASSWORD_RESET "
            "WHERE TOKEN_HASH = %s AND USED_AT IS NULL AND EXPIRES_AT > NOW() FOR UPDATE",
            (hash_token(token),),
        )
        row = cursor.fetchone()
        if row is None:
            return False
        cursor.execute(
            "UPDATE ADH_USER_ACCOUNT SET PASSWORD_HASH = %s WHERE USER_ID = %s",
            (new_password_hash, int(row[1])),
        )
        cursor.execute(
            "UPDATE ADH_PASSWORD_RESET SET USED_AT = NOW() WHERE RESET_ID = %s", (int(row[0]),)
        )
    return True
