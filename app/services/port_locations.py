"""Where each port is on a map, looked up from its address on OpenStreetMap.

The Book a cruise route maps need a latitude and longitude for every port, but
ADH_PORT stores only an address. So the first time a port is needed, we ask
OpenStreetMap's Nominatim geocoder and save the answer in
app/data/port_coordinates.json. After that the saved answer is used: commit the
file so teammates don't have to look the ports up again.

Nominatim's usage policy (https://operations.osmfoundation.org/policies/nominatim/):
at most one request per second, a User-Agent that names the app, and cache
the results. All three are done here. Map data © OpenStreetMap contributors.

To look up every port in advance (about one second per port):

    python -m app.services.port_locations
"""

import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from app.database.mysql import get_connection

CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "port_coordinates.json"
# Customers' home cities, for "Sailing from near you" on Book a cruise. Only the
# city, state and country are ever sent, never a street address.
CITY_CACHE_FILE = CACHE_FILE.with_name("city_coordinates.json")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "ADH-Cruises/1.0 (CS-GY 6083 class project; local demo)"
SECONDS_BETWEEN_REQUESTS = 1.1
REQUEST_TIMEOUT_SECONDS = 10
ATTRIBUTION = "Port locations © OpenStreetMap contributors"

PORTS_SQL = """
    SELECT PORT_ID, PORT_NAME, CITY, STATE, COUNTRY
    FROM ADH_PORT
    WHERE PORT_ID IN ({placeholders})
"""
ALL_PORTS_SQL = "SELECT PORT_ID, PORT_NAME, CITY, STATE, COUNTRY FROM ADH_PORT ORDER BY PORT_ID"

# One lookup at a time, at most one per second, across all requests.
_lock = threading.Lock()
_last_request_at = 0.0


def _address_key(port: dict) -> str:
    """The saved answer is filed under the port's address, not its id, so it
    stays right if the database is rebuilt or a port is re-added."""
    parts = (port["PORT_NAME"], port["CITY"], port.get("STATE") or "", port["COUNTRY"])
    return " | ".join(str(part).strip() for part in parts)


def _queries(port: dict) -> list[str]:
    """What to search for, most precise first. Port names like "PortMiami"
    are often found directly; otherwise the city is close enough for a map."""
    city_state = ", ".join(p for p in (port["CITY"], port.get("STATE")) if p)
    return [
        f"{port['PORT_NAME']}, {city_state}, {port['COUNTRY']}",
        f"{city_state}, {port['COUNTRY']}",
    ]


def _load_cache(path: Path | None = None) -> dict:
    path = path or CACHE_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict, path: Path | None = None) -> None:
    path = path or CACHE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def _nominatim(query: str) -> tuple[float, float] | None:
    """Ask Nominatim for one place. Returns (lat, lon), or None if not found.
    Network problems raise OSError."""
    global _last_request_at
    wait = SECONDS_BETWEEN_REQUESTS - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    url = NOMINATIM_URL + "?" + urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "limit": 1}
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"}
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            results = json.loads(response.read().decode("utf-8"))
    finally:
        _last_request_at = time.monotonic()
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])


def _locate(port: dict) -> dict:
    """Look one port up. Returns what gets saved for it."""
    for query in _queries(port):
        found = _nominatim(query)
        if found is not None:
            lat, lon = found
            return {"lat": round(lat, 4), "lon": round(lon, 4), "query": query}
    return {"lat": None, "lon": None, "query": None, "not_found": True}


def _read_ports(port_ids: list[int] | None) -> list[dict]:
    with get_connection() as connection, connection.cursor(dictionary=True) as cursor:
        if port_ids is None:
            cursor.execute(ALL_PORTS_SQL)
        else:
            placeholders = ", ".join(["%s"] * len(port_ids))
            cursor.execute(PORTS_SQL.format(placeholders=placeholders), port_ids)
        return cursor.fetchall()


def get_port_locations(port_ids: list[int] | None) -> dict[int, dict | None]:
    """{port_id: {"lat": .., "lon": ..} or None} for the given ports (or all).

    Ports not saved yet are looked up now, one per second. If the geocoder
    can't be reached, those ports come back as None and are tried again next
    time; a port the geocoder doesn't know is remembered as not found.
    """
    if port_ids is not None and not port_ids:
        return {}
    ports = _read_ports(port_ids)

    locations: dict[int, dict | None] = {}
    with _lock:
        cache = _load_cache()
        changed = False
        reachable = True
        for port in ports:
            key = _address_key(port)
            if key not in cache and reachable:
                try:
                    cache[key] = _locate(port)
                    changed = True
                except (OSError, ValueError, KeyError):
                    reachable = False  # offline: don't keep trying this time
            saved = cache.get(key)
            if saved and saved.get("lat") is not None:
                locations[int(port["PORT_ID"])] = {"lat": saved["lat"], "lon": saved["lon"]}
            else:
                locations[int(port["PORT_ID"])] = None
        if changed:
            _save_cache(cache)
    return locations


def locate_city(city: str, state: str | None, country: str) -> dict | None:
    """{"lat", "lon"} of a city, or None if it can't be placed.

    Works like the ports: saved in app/data/city_coordinates.json after the
    first lookup. If OpenStreetMap can't be reached, returns None and tries
    again next time; a city it doesn't know is remembered as not found.
    """
    parts = [str(p).strip() for p in (city, state or "", country)]
    if not parts[0]:
        return None
    key = " | ".join(parts)
    with _lock:
        cache = _load_cache(CITY_CACHE_FILE)
        if key not in cache:
            query = ", ".join(p for p in parts if p)
            try:
                found = _nominatim(query)
            except (OSError, ValueError, KeyError):
                return None  # offline: try again next time
            cache[key] = (
                {"lat": round(found[0], 4), "lon": round(found[1], 4), "query": query}
                if found else {"lat": None, "lon": None, "query": query, "not_found": True}
            )
            _save_cache(cache, CITY_CACHE_FILE)
        saved = cache[key]
    if saved.get("lat") is None:
        return None
    return {"lat": saved["lat"], "lon": saved["lon"]}


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    ports = _read_ports(None)
    print(f"Looking up {len(ports)} ports on OpenStreetMap (about 1 second each)...")
    found = get_port_locations(None)
    for port in ports:
        where = found.get(int(port["PORT_ID"]))
        text = f"{where['lat']}, {where['lon']}" if where else "not found / not reachable"
        print(f"  {port['PORT_NAME']} ({port['CITY']}): {text}")
    print(f"Saved in {CACHE_FILE}")
