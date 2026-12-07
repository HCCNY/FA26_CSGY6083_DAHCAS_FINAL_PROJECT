"""Which upcoming voyages leave from near a customer's home, for the
"Sailing from near you" row on Book a cruise.

A voyage leaves from its first port stop. Distances are straight-line miles
between the customer's home city and that port (both placed on the map by
app/services/port_locations.py), so no schema change is needed.
"""

from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.8
NEARBY_MILES = 500      # ports within this distance count as "near you"
FALLBACK = 3            # if none are that close, show the 3 closest instead
HOME_CITY_MILES = 30    # this close counts as leaving from your home city


def miles_between(a: dict, b: dict) -> float:
    """Great-circle distance in miles between two {"lat", "lon"} points."""
    lat1, lon1, lat2, lon2 = map(radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(h))


def trips_near(home: dict, trips: list[dict], port_locations: dict) -> tuple[list[dict], bool]:
    """The voyages to suggest, closest departure port first (then soonest).

    home: {"lat", "lon"}. trips: as from get_available_trips(). port_locations:
    {port_id: {"lat", "lon"} or None}. Returns (suggestions, nearby): every
    voyage leaving within NEARBY_MILES with nearby=True, or, if there are none,
    the FALLBACK closest with nearby=False. Each suggestion is {"TRIP_ID",
    "MILES", "HOME_CITY", "DEPARTS_FROM"}. Trips with no stops or an unplaced
    port are skipped.
    """
    ranked = []
    for trip in trips:
        if not trip.get("PORT_STOPS"):
            continue
        first = trip["PORT_STOPS"][0]
        where = port_locations.get(first["PORT_ID"])
        if where is None:
            continue
        miles = miles_between(home, where)
        place = ", ".join(p for p in (first["CITY"], first.get("STATE")) if p)
        ranked.append({
            "TRIP_ID": trip["TRIP_ID"],
            "MILES": round(miles),
            "HOME_CITY": miles <= HOME_CITY_MILES,
            "DEPARTS_FROM": place,
            "_start": str(trip["START_DATE"]),
        })
    ranked.sort(key=lambda r: (r["MILES"], r["_start"], r["TRIP_ID"]))
    nearby = [r for r in ranked if r["MILES"] <= NEARBY_MILES]
    chosen = nearby or ranked[:FALLBACK]
    for r in chosen:
        del r["_start"]
    return chosen, bool(nearby)
