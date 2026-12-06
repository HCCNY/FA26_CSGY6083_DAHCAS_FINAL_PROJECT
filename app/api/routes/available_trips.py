"""Available-trips endpoint: GET /available_trips.

Public: lists the trips anyone can browse on the Book a cruise page.
"""

import mysql.connector
from fastapi import APIRouter, Depends, HTTPException, status

from app.database.trips import get_available_trips, get_customer_home
from app.dependencies.auth import get_current_user
from app.repositories.user_repository import AuthenticatedUser
from app.services.port_locations import get_port_locations, locate_city
from app.services.trips_near_home import trips_near

router = APIRouter(tags=["trips"])


@router.get("/available_trips")
def list_available_trips():
    """Return every trip starting today or later, with its ship and port stops.

    Returns {"trips": [...]}, an empty list when nothing is scheduled, or
    HTTP 503 if MySQL can't be reached.
    """
    try:
        trips = get_available_trips()
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        # mysql.connector.Error: MySQL unreachable or the query failed.
        # KeyError / ValueError: a MYSQL_* setting is missing or invalid.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve available trips from MySQL",
        ) from exc

    return {"trips": trips}


@router.get("/available_trips/near_me")
def list_trips_near_me(current_user: AuthenticatedUser | None = Depends(get_current_user)):
    """Upcoming voyages that leave from near the signed-in customer's home city.

    Returns {"home": {"CITY", "STATE", "COUNTRY"} or null, "located": bool,
    "nearby": bool, "trips": [{"TRIP_ID", "MILES", "HOME_CITY", "DEPARTS_FROM"}]},
    closest departure first. "nearby" is true when these leave within
    500 miles; otherwise they are just the 3 closest. Visitors and admins (no
    home address) get home = null. "located" is false when the home city
    couldn't be placed on the map yet.
    """
    empty = {"home": None, "located": False, "nearby": False, "trips": []}
    if current_user is None or current_user.customer_id is None:
        return empty
    try:
        home = get_customer_home(current_user.customer_id)
        if home is None:
            return empty
        where = locate_city(home["CITY"], home.get("STATE"), home["COUNTRY"])
        if where is None:
            return {**empty, "home": home}
        trips = get_available_trips()
        first_ports = sorted({t["PORT_STOPS"][0]["PORT_ID"] for t in trips if t["PORT_STOPS"]})
        locations = get_port_locations(first_ports)
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not retrieve voyages near you",
        ) from exc
    suggestions, nearby = trips_near(where, trips, locations)
    return {"home": home, "located": True, "nearby": nearby, "trips": suggestions}
