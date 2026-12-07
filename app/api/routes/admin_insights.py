"""Admin-only insights: the numbers behind the charts on the Insights page."""

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.dependencies.auth import require_admin
from app.repositories.admin_insights_repository import MONTH_PATTERN, YEAR_PATTERN, get_insights
from app.repositories.user_repository import AuthenticatedUser

router = APIRouter(tags=["admin"])


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


@router.get("/api/admin/insights")
def admin_insights(
    ship_month: str | None = Query(
        default=None,
        description="Per-ship charts only: a month of the year, 01 to 12 (that month in every year "
        "unless ship_year is given); blank = every month",
    ),
    ship_year: str | None = Query(
        default=None, description="Per-ship charts only: just this year (YYYY); blank = all years"
    ),
    year: str | None = Query(
        default=None, description="Bookings-per-month chart only: just this year (YYYY); blank = all years"
    ),
    _admin: AuthenticatedUser = Depends(require_admin),
) -> dict:
    """Bookings per ship and revenue per ship (optionally for a month and/or a year), and
    bookings per month (optionally for one year). The two sets of filters are independent."""
    if ship_month and not MONTH_PATTERN.match(ship_month):
        raise _bad("ship_month must be 01 to 12")
    if ship_year and not YEAR_PATTERN.match(ship_year):
        raise _bad("ship_year must look like 2027")
    if year and not YEAR_PATTERN.match(year):
        raise _bad("year must look like 2027")
    try:
        return get_insights(ship_month or None, ship_year or None, year or None)
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not load the insights from MySQL",
        ) from exc
