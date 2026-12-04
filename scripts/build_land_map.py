"""Build app/static/geo/land.json: coastlines for the Book a cruise route maps.

Source: Natural Earth 1:50m land (public domain), from the `world-atlas` npm
package (ISC). Run once after `npm install world-atlas` in any folder:

    python scripts/build_land_map.py path/to/node_modules/world-atlas/land-50m.json

Keeps only land in the region the trips sail (the Americas, the Caribbean,
Hawaii and Alaska), simplified (Douglas-Peucker, about 2 km) and rounded to
0.01 degree, as flat [lon, lat, lon, lat, ...] rings.
"""

import json
import sys
from pathlib import Path

REGION = (-180.0, -10.0, -30.0, 75.0)  # west, south, east, north (degrees)
TOLERANCE = 0.02  # degrees (about 2 km): detail finer than this isn't visible on the maps
OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "geo" / "land.json"


def decode_arcs(topology):
    (sx, sy), (tx, ty) = topology["transform"]["scale"], topology["transform"]["translate"]
    arcs = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x += dx
            y += dy
            points.append((x * sx + tx, y * sy + ty))
        arcs.append(points)
    return arcs


def ring_points(arcs, indexes):
    points = []
    for index in indexes:
        arc = arcs[index] if index >= 0 else list(reversed(arcs[~index]))
        points.extend(arc if not points else arc[1:])
    return points


def simplify(points, tolerance):
    """Douglas-Peucker: drop points closer than `tolerance` to the line between
    the points kept around them. Iterative, so long coastlines don't recurse deeply."""
    if len(points) < 4:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        dx, dy = x2 - x1, y2 - y1
        length = (dx * dx + dy * dy) ** 0.5
        farthest, index = 0.0, None
        for i in range(first + 1, last):
            px, py = points[i]
            if length == 0:
                distance = ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
            else:
                distance = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / length
            if distance > farthest:
                farthest, index = distance, i
        if index is not None and farthest > tolerance:
            keep[index] = True
            stack.extend([(first, index), (index, last)])
    return [p for p, k in zip(points, keep) if k]


def main(source):
    topology = json.loads(Path(source).read_text())
    arcs = decode_arcs(topology)
    west, south, east, north = REGION
    rings = []
    for geometry in topology["objects"]["land"]["geometries"]:
        polygons = geometry["arcs"] if geometry["type"] == "MultiPolygon" else [geometry["arcs"]]
        for polygon in polygons:
            for ring in polygon:
                points = ring_points(arcs, ring)
                lons = [p[0] for p in points]
                lats = [p[1] for p in points]
                if max(lons) < west or min(lons) > east or max(lats) < south or min(lats) > north:
                    continue
                flat, last = [], None
                for lon, lat in simplify(points, TOLERANCE):
                    point = (round(lon, 2), round(lat, 2))
                    if point != last:
                        flat.extend(point)
                        last = point
                if len(flat) >= 6:
                    rings.append(flat)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Natural Earth 1:50m land (public domain), via world-atlas",
        "region": REGION,
        "rings": rings,
    }, separators=(",", ":")))
    print(f"{len(rings)} rings, {sum(len(r) // 2 for r in rings)} points, "
          f"{OUT.stat().st_size // 1024} KB -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
