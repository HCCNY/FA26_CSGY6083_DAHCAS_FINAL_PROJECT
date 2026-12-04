"""Port map locations for the Book a cruise route maps."""

import mysql.connector
from fastapi import APIRouter, HTTPException, Query, status

from app.services.port_locations import ATTRIBUTION, get_port_locations

router = APIRouter(tags=["trips"])


@router.get("/port_locations")
def port_locations(port_id: list[int] = Query(default=[], max_length=100)):
    """Latitude and longitude of each requested port (?port_id=1&port_id=2).

    A port that can't be located yet comes back as null. The first request for a
    port may take about a second, while it is looked up on OpenStreetMap.
    """
    try:
        locations = get_port_locations(sorted(set(port_id)))
    except (mysql.connector.Error, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not read ports from MySQL",
        ) from exc
    return {
        "locations": {str(pid): where for pid, where in locations.items()},
        "attribution": ATTRIBUTION,
    }
