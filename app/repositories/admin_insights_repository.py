"""Admin insights: bookings per ship, revenue per ship, and bookings per month.

A booking belongs to the month its trip STARTS in ("cruises sailing that month").
Revenue is the payments received on those bookings, minus refunds. The per-ship charts can
be limited to a year, a month of the year (January in every year), or both. Values always
go in as %s placeholders; the only text put into SQL is the fixed snippets below.
"""

import re
from decimal import Decimal

from app.database.session import db_cursor, decode_db_value

MONTH_PATTERN = re.compile(r"^(0[1-9]|1[0-2])$")  # a month of the year: 01 to 12
YEAR_PATTERN = re.compile(r"^\d{4}$")

_TRIP_MONTH = "DATE_FORMAT(t.START_DATE, '%Y-%m')"
_AND_YEAR = " AND YEAR(t.START_DATE) = %s"
_AND_MONTH = " AND MONTH(t.START_DATE) = %s"

_BOOKINGS_PER_SHIP = """
    SELECT s.SHIP_NAME, COUNT(*) AS BOOKINGS
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    WHERE 1 = 1{filters}
    GROUP BY s.SHIP_ID, s.SHIP_NAME
    ORDER BY BOOKINGS DESC, s.SHIP_NAME
"""

_REVENUE_PER_SHIP = """
    SELECT s.SHIP_NAME,
           SUM(CASE WHEN x.TRANSACTION_TYPE = 'REFUND'
                    THEN -x.PAYMENT_AMOUNT ELSE x.PAYMENT_AMOUNT END) AS REVENUE
    FROM ADH_TRANSACTION x
    JOIN ADH_BOOKING b ON b.BOOKING_ID = x.BOOKING_ID
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    JOIN ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
    WHERE 1 = 1{filters}
    GROUP BY s.SHIP_ID, s.SHIP_NAME
    HAVING REVENUE <> 0
    ORDER BY REVENUE DESC, s.SHIP_NAME
"""

_BOOKINGS_PER_MONTH = f"""
    SELECT {_TRIP_MONTH} AS TRIP_MONTH, COUNT(*)
    FROM ADH_BOOKING b
    JOIN ADH_TRIP t ON t.TRIP_ID = b.TRIP_ID
    GROUP BY TRIP_MONTH
    ORDER BY TRIP_MONTH
"""


def _text(value) -> str:
    return str(decode_db_value(value))


def fill_months(counts: dict[str, int], year: str | None = None) -> list[dict]:
    """Quiet months show as zero. For one year: January to December of it. Otherwise: every
    month from the first with data to the last."""
    if year is not None:
        return [
            {"month": f"{year}-{m:02d}", "bookings": counts.get(f"{year}-{m:02d}", 0)}
            for m in range(1, 13)
        ]
    if not counts:
        return []
    first, last = min(counts), max(counts)
    year, month = int(first[:4]), int(first[5:])
    last_year, last_month = int(last[:4]), int(last[5:])
    out = []
    while (year, month) <= (last_year, last_month):
        key = f"{year:04d}-{month:02d}"
        out.append({"month": key, "bookings": counts.get(key, 0)})
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def get_insights(
    ship_month: str | None = None,
    ship_year: str | None = None,
    year: str | None = None,
) -> dict:
    """The three charts' data.

    `ship_month` ('01'-'12', a month of the year) and `ship_year` ('YYYY') limit the two
    per-ship charts; with only a month it covers that month in every year. `year` ('YYYY')
    limits the bookings-per-month chart to that year.
    """
    if ship_month is not None and not MONTH_PATTERN.match(ship_month):
        raise ValueError("month must be 01 to 12")
    for name, value in (("ship_year", ship_year), ("year", year)):
        if value is not None and not YEAR_PATTERN.match(value):
            raise ValueError(f"{name} must look like 2027")

    filters = ""
    params: list = []
    if ship_year:
        filters += _AND_YEAR
        params.append(int(ship_year))
    if ship_month:
        filters += _AND_MONTH
        params.append(int(ship_month))

    with db_cursor() as cursor:
        cursor.execute(_BOOKINGS_PER_SHIP.format(filters=filters), tuple(params))
        per_ship = [{"ship": _text(r[0]), "bookings": int(r[1])} for r in cursor.fetchall()]
        cursor.execute(_REVENUE_PER_SHIP.format(filters=filters), tuple(params))
        revenue = [
            {"ship": _text(r[0]), "revenue": str(Decimal(str(r[1])).quantize(Decimal("0.01")))}
            for r in cursor.fetchall()
        ]
        cursor.execute(_BOOKINGS_PER_MONTH)
        by_month = {_text(r[0]): int(r[1]) for r in cursor.fetchall()}
    return {
        "ship_month": ship_month,
        "ship_year": ship_year,
        "year": year,
        "years": sorted({key[:4] for key in by_month}),
        "bookings_per_ship": per_ship,
        "revenue_per_ship": revenue,
        "bookings_per_month": fill_months(by_month, year),
    }
