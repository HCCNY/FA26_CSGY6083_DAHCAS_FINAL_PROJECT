// Route maps for Book a cruise: draws a trip's port stops as an SVG map.
//
//   window.drawRouteMap(container, stops)
//     stops: [{ stopNo, name, city, lat, lon }] in sailing order
//            (stops without lat/lon are skipped)
//
// Coastlines: Natural Earth (public domain), from /static/geo/land.json.
// Port locations: OpenStreetMap (© OpenStreetMap contributors), from /port_locations.
// Everything is drawn with createElementNS and textContent, never innerHTML.

(() => {
  const SVG = "http://www.w3.org/2000/svg";
  const WIDTH = 640;
  const HEIGHT = 360;
  const PADDING = 0.3; // extra space around the stops, as a share of their spread
  const MIN_SPAN_DEGREES = 7; // so a short hop still shows some coastline

  let landPromise = null;

  function loadLand() {
    if (!landPromise) {
      landPromise = fetch("/static/geo/land.json")
        .then((response) => (response.ok ? response.json() : { rings: [] }))
        .then((data) => data.rings.map((flat) => {
          let west = 180, east = -180, south = 90, north = -90;
          for (let i = 0; i < flat.length; i += 2) {
            west = Math.min(west, flat[i]); east = Math.max(east, flat[i]);
            south = Math.min(south, flat[i + 1]); north = Math.max(north, flat[i + 1]);
          }
          return { flat, west, east, south, north };
        }))
        .catch(() => []);
    }
    return landPromise;
  }

  function svgEl(tag, attributes = {}, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // The view: a lon/lat box around the stops, widened to the map's shape.
  // Longitude is squeezed by cos(latitude) so places keep a natural shape.
  function makeView(points) {
    let west = Math.min(...points.map((p) => p.lon));
    let east = Math.max(...points.map((p) => p.lon));
    let south = Math.min(...points.map((p) => p.lat));
    let north = Math.max(...points.map((p) => p.lat));
    const midLat = (south + north) / 2;
    const squeeze = Math.cos((midLat * Math.PI) / 180);

    let spanX = Math.max((east - west) * squeeze, MIN_SPAN_DEGREES * squeeze);
    let spanY = Math.max(north - south, MIN_SPAN_DEGREES * 0.55);
    spanX *= 1 + PADDING * 2;
    spanY *= 1 + PADDING * 2;
    // Match the map's width:height.
    if (spanX / spanY > WIDTH / HEIGHT) spanY = (spanX * HEIGHT) / WIDTH;
    else spanX = (spanY * WIDTH) / HEIGHT;

    const centerLon = (west + east) / 2;
    const centerLat = midLat;
    const scale = WIDTH / spanX;
    return {
      x: (lon) => (lon - centerLon) * squeeze * scale + WIDTH / 2,
      y: (lat) => (centerLat - lat) * scale + HEIGHT / 2,
      west: centerLon - spanX / squeeze / 2,
      east: centerLon + spanX / squeeze / 2,
      south: centerLat - spanY / 2,
      north: centerLat + spanY / 2,
    };
  }

  function landPath(rings, view) {
    let d = "";
    for (const ring of rings) {
      if (ring.east < view.west || ring.west > view.east ||
          ring.north < view.south || ring.south > view.north) continue;
      const flat = ring.flat;
      for (let i = 0; i < flat.length; i += 2) {
        d += `${i === 0 ? "M" : "L"}${view.x(flat[i]).toFixed(1)},${view.y(flat[i + 1]).toFixed(1)}`;
      }
      d += "Z";
    }
    return d;
  }

  // A gentle arc between two stops (a straight line looks mechanical).
  function arc(a, b) {
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const bend = 0.16;
    return `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${(mx - dy * bend).toFixed(1)},${(my + dx * bend).toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`;
  }

  // Ports close together would print their names on top of each other: move
  // each label down (or up, near the bottom) until it clears the ones before it.
  function spreadLabels(labels) {
    const placed = [];
    const overlaps = (a, b) =>
      a.x < b.x + b.width + 2 && b.x < a.x + a.width + 2 &&
      a.y < b.y + b.height && b.y < a.y + a.height;
    const ordered = [...labels].sort((a, b) => a.getBBox().y - b.getBBox().y);
    for (const label of ordered) {
      const startY = Number(label.getAttribute("y"));
      const step = startY > HEIGHT - 40 ? -15 : 15;
      let box = label.getBBox();
      for (let tries = 0; tries < 8 && placed.some((other) => overlaps(box, other)); tries += 1) {
        label.setAttribute("y", (Number(label.getAttribute("y")) + step).toFixed(1));
        box = label.getBBox();
      }
      placed.push(box);
    }
  }

  window.drawRouteMap = async (container, stops) => {
    const located = stops.filter((s) => Number.isFinite(s.lat) && Number.isFinite(s.lon));
    container.replaceChildren();
    if (located.length === 0) {
      const empty = document.createElement("p");
      empty.className = "route-map-empty";
      empty.textContent = "Map unavailable: the ports haven't been located yet.";
      container.append(empty);
      return;
    }

    const rings = await loadLand();
    const view = makeView(located);
    const titleText = `Route map: ${located.map((s) => s.city || s.name).join(" to ")}`;
    const svg = svgEl("svg", {
      viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
      class: "route-map-svg",
      role: "img",
      "aria-label": titleText,
    });
    svg.append(svgEl("title", {}, titleText));
    svg.append(svgEl("rect", { class: "route-sea", x: 0, y: 0, width: WIDTH, height: HEIGHT }));
    svg.append(svgEl("path", { class: "route-land", d: landPath(rings, view) }));

    // Route, in sailing order.
    const points = located.map((s) => ({ ...s, x: view.x(s.lon), y: view.y(s.lat) }));
    for (let i = 1; i < points.length; i += 1) {
      const a = points[i - 1];
      const b = points[i];
      if (Math.hypot(b.x - a.x, b.y - a.y) < 1) continue; // same port twice in a row
      svg.append(svgEl("path", { class: "route-line", d: arc(a, b) }));
    }

    // One marker per port; a port visited twice (round trips) lists both stop numbers.
    const byPlace = new Map();
    for (const p of points) {
      const key = `${p.x.toFixed(0)},${p.y.toFixed(0)}`;
      if (!byPlace.has(key)) byPlace.set(key, { ...p, numbers: [] });
      byPlace.get(key).numbers.push(p.stopNo);
    }
    const labels = [];
    for (const place of byPlace.values()) {
      const isStart = place.numbers.includes(points[0].stopNo);
      svg.append(svgEl("circle", {
        class: isStart ? "route-port route-port-start" : "route-port",
        cx: place.x.toFixed(1), cy: place.y.toFixed(1), r: isStart ? 7 : 5.5,
      }));
      const onRight = place.x < WIDTH * 0.72;
      const label = svgEl("text", {
        class: "route-label",
        x: (place.x + (onRight ? 11 : -11)).toFixed(1),
        y: (place.y + 4).toFixed(1),
        "text-anchor": onRight ? "start" : "end",
      });
      label.append(svgEl("tspan", { class: "route-label-number" }, `${place.numbers.join(" · ")}  `));
      label.append(document.createTextNode(place.city || place.name));
      svg.append(label);
      labels.push(label);
    }

    container.append(svg);
    spreadLabels(labels);
    const credit = document.createElement("p");
    credit.className = "route-map-credit";
    const missing = stops.length - located.length;
    credit.textContent =
      (missing ? `${missing} stop${missing === 1 ? "" : "s"} not shown. ` : "") +
      "Coastlines: Natural Earth · Ports © OpenStreetMap contributors";
    container.append(credit);
  };
})();
