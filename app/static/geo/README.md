# Map data

`land.json` holds the coastlines drawn on the Book a cruise route maps: Natural
Earth 1:50m land (public domain, https://www.naturalearthdata.com), from the
`world-atlas` npm package (ISC license), cut to the region the trips sail and
simplified. Rebuild it with `scripts/build_land_map.py` (see that file).

Port locations come from OpenStreetMap (© OpenStreetMap contributors); see
`app/services/port_locations.py`.
