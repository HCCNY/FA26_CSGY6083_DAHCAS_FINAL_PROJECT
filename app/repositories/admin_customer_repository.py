"""Admin customer management: list customer accounts and delete one."""

from decimal import Decimal

from app.core.security import validate_customer_profile
from app.database.session import db_cursor, db_transaction, decode_db_value

PAGE_SIZE = 20


class CustomerNotFoundError(Exception):
    """No customer has that id."""


class CustomerInvalidError(Exception):
    """The new details are not valid; .errors lists what to fix."""

    def __init__(self, errors: list[str]):
        super().__init__(" ".join(errors))
        self.errors = errors


# Values always go in as %s placeholders, never formatted into the SQL.
_FROM_WHERE = """
    FROM ADH_CUSTOMER c
    LEFT JOIN ADH_USER_ACCOUNT u ON u.CUSTOMER_ID = c.CUSTOMER_ID
    WHERE (%s = '' OR CONCAT(c.F_NAME, ' ', c.L_NAME) LIKE %s
                   OR CONCAT(c.L_NAME, ' ', c.F_NAME) LIKE %s
                   OR CONCAT(c.L_NAME, ', ', c.F_NAME) LIKE %s
                   OR c.EMAIL LIKE %s
                   OR u.USERNAME LIKE %s)
"""

_SELECT_PAGE = """
    SELECT c.CUSTOMER_ID, c.F_NAME, c.L_NAME, c.EMAIL, c.PHONE, c.GROUP_ID, u.USERNAME,
           c.DOB, c.STREET, c.CITY, c.STATE, c.ZIPCODE, c.COUNTRY, c.GENDER, c.NATIONALITY,
           (SELECT COUNT(*) FROM ADH_CUSTOMER m WHERE m.GROUP_ID = c.GROUP_ID),
           (SELECT COUNT(*) FROM ADH_BOOKING b WHERE b.GROUP_ID = c.GROUP_ID),
           (SELECT COALESCE(SUM(CASE WHEN x.TRANSACTION_TYPE = 'REFUND'
                                     THEN -x.PAYMENT_AMOUNT ELSE x.PAYMENT_AMOUNT END), 0)
              FROM ADH_TRANSACTION x
              JOIN ADH_BOOKING b2 ON b2.BOOKING_ID = x.BOOKING_ID
             WHERE b2.GROUP_ID = c.GROUP_ID)
""" + _FROM_WHERE + """
    ORDER BY c.L_NAME, c.F_NAME, c.CUSTOMER_ID
    LIMIT %s OFFSET %s
"""

_SELECT_MEMBERS = """
    SELECT CUSTOMER_ID, F_NAME, L_NAME FROM ADH_CUSTOMER
    WHERE GROUP_ID = %s ORDER BY CUSTOMER_ID
"""


def _like_pattern(text: str) -> str:
    """'%text%' with LIKE's own wildcards in the text made literal."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_customers(name: str = "", page: int = 1) -> dict:
    """One page (PAGE_SIZE) of customer accounts, optionally matching name/email/username."""
    name = " ".join(name.split())
    pattern = _like_pattern(name)
    match = (name, pattern, pattern, pattern, pattern, pattern)

    with db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*)" + _FROM_WHERE, match)
        total = int(cursor.fetchone()[0])
        cursor.fetchall()
        pages = max(1, -(-total // PAGE_SIZE))
        page = min(max(1, int(page)), pages)

        cursor.execute(_SELECT_PAGE, match + (PAGE_SIZE, (page - 1) * PAGE_SIZE))
        rows = cursor.fetchall()

        members: dict[int, list[dict]] = {}
        customers = []
        for r in rows:
            customer_id, group_id = int(r[0]), int(r[5])
            if group_id not in members:
                cursor.execute(_SELECT_MEMBERS, (group_id,))
                members[group_id] = [
                    {
                        "customer_id": int(m[0]),
                        "name": f"{decode_db_value(m[1])} {decode_db_value(m[2])}",
                    }
                    for m in cursor.fetchall()
                ]
            username = decode_db_value(r[6])
            customers.append(
                {
                    "customer_id": customer_id,
                    "first_name": str(decode_db_value(r[1])),
                    "last_name": str(decode_db_value(r[2])),
                    "email": str(decode_db_value(r[3])),
                    "phone": str(decode_db_value(r[4])),
                    "group_id": group_id,
                    "username": None if username is None else str(username),
                    "dob": r[7].isoformat(),
                    "street": str(decode_db_value(r[8])),
                    "city": str(decode_db_value(r[9])),
                    "state": str(decode_db_value(r[10]) or ""),
                    "zipcode": str(decode_db_value(r[11]) or ""),
                    "country": str(decode_db_value(r[12])),
                    "gender": str(decode_db_value(r[13]) or ""),
                    "nationality": str(decode_db_value(r[14])),
                    "group_size": int(r[15]),
                    "group_bookings": int(r[16]),
                    "group_paid": str(Decimal(str(r[17])).quantize(Decimal("0.01"))),
                    "other_travelers": [
                        m["name"] for m in members[group_id] if m["customer_id"] != customer_id
                    ],
                }
            )

    return {"customers": customers, "total": total, "page": page, "pages": pages}


def delete_customer(customer_id: int) -> dict:
    """Delete a customer, all or nothing.

    Bookings belong to a travel group, not to one customer, so:
    - If other travelers remain in the group, the bookings stay. Only this
      customer's package purchases and login are removed.
    - If this is the group's last customer, every booking of the group is
      cancelled (with its payments) and the empty group is deleted too.
    """
    cid = int(customer_id)
    with db_transaction() as cursor:
        cursor.execute("SELECT GROUP_ID FROM ADH_CUSTOMER WHERE CUSTOMER_ID = %s FOR UPDATE", (cid,))
        row = cursor.fetchone()
        cursor.fetchall()
        if row is None:
            raise CustomerNotFoundError(f"No customer with id {customer_id}.")
        group_id = int(row[0])

        # Lock the whole group so two admins can't both think they're deleting the last member.
        cursor.execute(
            "SELECT CUSTOMER_ID FROM ADH_CUSTOMER WHERE GROUP_ID = %s FOR UPDATE", (group_id,)
        )
        members = cursor.fetchall()
        last_member = len(members) == 1

        cursor.execute("DELETE FROM ADH_PACKAGE_BOOKED WHERE CUSTOMER_ID = %s", (cid,))
        packages_removed = cursor.rowcount

        bookings_cancelled = 0
        refund_due = Decimal("0.00")
        if last_member:
            cursor.execute(
                "SELECT BOOKING_ID FROM ADH_BOOKING WHERE GROUP_ID = %s FOR UPDATE", (group_id,)
            )
            booking_ids = [int(b[0]) for b in cursor.fetchall()]
            for booking_id in booking_ids:
                cursor.execute(
                    "SELECT COALESCE(SUM(CASE WHEN TRANSACTION_TYPE = 'REFUND' "
                    "THEN -PAYMENT_AMOUNT ELSE PAYMENT_AMOUNT END), 0) FROM ADH_TRANSACTION "
                    "WHERE BOOKING_ID = %s",
                    (booking_id,),
                )
                refund_due += Decimal(str(cursor.fetchone()[0]))
                cursor.execute("DELETE FROM ADH_TRANSACTION WHERE BOOKING_ID = %s", (booking_id,))
                cursor.execute("DELETE FROM ADH_BOOKING WHERE BOOKING_ID = %s", (booking_id,))
            bookings_cancelled = len(booking_ids)

        # Their login goes with them (the schema cascades).
        cursor.execute("DELETE FROM ADH_CUSTOMER WHERE CUSTOMER_ID = %s", (cid,))
        if last_member:
            cursor.execute("DELETE FROM ADH_GROUP WHERE GROUP_ID = %s", (group_id,))

    return {
        "customer_id": cid,
        "group_deleted": last_member,
        "bookings_cancelled": bookings_cancelled,
        "refund_due": str(refund_due.quantize(Decimal("0.01"))),
        "packages_removed": packages_removed,
    }


def update_customer(customer_id: int, fields: dict) -> dict:
    """Change a customer's details, all or nothing.

    The details are checked with the same rules as registration. A customer who
    has a login must stay 18 or older. The login name, password and travel group
    are not touched, and neither are their bookings.
    """
    cid = int(customer_id)
    with db_transaction() as cursor:
        cursor.execute("SELECT CUSTOMER_ID FROM ADH_CUSTOMER WHERE CUSTOMER_ID = %s FOR UPDATE", (cid,))
        found = cursor.fetchone()
        cursor.fetchall()
        if found is None:
            raise CustomerNotFoundError(f"No customer with id {customer_id}.")

        # Share lock: their login can't be added or removed while the age rule is checked.
        cursor.execute(
            "SELECT COUNT(*) FROM ADH_USER_ACCOUNT WHERE CUSTOMER_ID = %s LOCK IN SHARE MODE", (cid,)
        )
        has_login = int(cursor.fetchone()[0]) > 0

        clean, errors = validate_customer_profile(**fields, needs_adult=has_login)
        if errors or clean is None:
            raise CustomerInvalidError(errors)

        cursor.execute(
            "UPDATE ADH_CUSTOMER SET F_NAME = %s, L_NAME = %s, DOB = %s, STREET = %s, CITY = %s, "
            "STATE = %s, ZIPCODE = %s, COUNTRY = %s, GENDER = %s, NATIONALITY = %s, "
            "EMAIL = %s, PHONE = %s WHERE CUSTOMER_ID = %s",
            (
                clean["first_name"], clean["last_name"], clean["dob"], clean["street"],
                clean["city"], clean["state"], clean["zipcode"], clean["country"],
                clean["gender"], clean["nationality"], clean["email"], clean["phone"], cid,
            ),
        )
    return {"customer_id": cid, "first_name": clean["first_name"], "last_name": clean["last_name"]}
