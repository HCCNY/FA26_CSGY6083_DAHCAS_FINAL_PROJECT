// Book a cruise page: loads upcoming trips from GET /available_trips and shows
// each as a voyage card: a route map of its port stops, the dates, the route,
// the itinerary, the starting price, and a way to book.
//
//   * Signed-in customers: "Book this voyage" opens the booking panel
//     (trip-booking.js) for their own travel group.
//   * Admins: "Book for a group" opens the same panel with a group picker.
//   * Visitors: "Sign in to book".
// Each map is drawn by route-map.js when its card scrolls into view. Text is set with textContent, never innerHTML.

const tripList = document.querySelector("#trip-list");
const tripCount = document.querySelector("#trip-count");
const tripMessage = document.querySelector("#trip-message");

// Who is looking: null (not signed in), or the user from GET /auth/me.
let viewer = null;

// "2027-01-10" (or "2027-01-10T00:00:00") -> "Jan 10, 2027"
function formatDate(date) {
  return new Date(`${String(date).slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

// "2027-01-10T11:00:00" -> "Jan 10, 11:00 AM"
function formatDateTime(dateTime) {
  return new Date(dateTime).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function money(amount) {
  return "$" + Number(amount).toLocaleString("en-US", {
    minimumFractionDigits: 0, maximumFractionDigits: 2,
  });
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// "Miami → San Juan → Charlotte Amalie → Miami"
function routeSummary(stops) {
  return stops.map((stop) => stop.CITY).join(" → ");
}

function bookingAction(trip) {
  const wrap = el("div", "voyage-action");
  if (trip.FROM_PRICE === null || trip.FROM_PRICE === undefined) {
    wrap.append(el("p", "voyage-price-note", "Pricing coming soon"));
    return wrap;
  }

  const price = el("p", "voyage-price");
  price.append(el("span", "voyage-price-label", "From"),
    el("strong", "", money(trip.FROM_PRICE)),
    el("span", "voyage-price-label", "per night"));
  wrap.append(price);

  if (viewer === null) {
    const signIn = el("a", "button button-outline-dark", "Sign in to book");
    signIn.href = "/login";
    wrap.append(signIn);
  } else if (viewer.role === "ADMIN") {
    const book = el("button", "button button-primary", "Book for a group");
    book.type = "button";
    book.addEventListener("click", () => window.openTripBooking(trip, trip.SHIP_NAME, { mode: "admin" }));
    wrap.append(book);
  } else {
    const book = el("button", "button button-primary", "Book this voyage");
    book.type = "button";
    book.addEventListener("click", () => window.openTripBooking(trip, trip.SHIP_NAME, { mode: "customer" }));
    wrap.append(book);
  }
  return wrap;
}

// Build one voyage card.
function renderTrip(trip) {
  const item = el("article", "voyage");
  item.id = `trip-${trip.TRIP_ID}`;

  const map = el("div", "voyage-map");
  map.append(el("p", "route-map-empty", trip.PORT_STOPS.length ? "Charting the route…" : "No port stops yet."));

  const details = el("div", "voyage-details");
  const nights = `${trip.NIGHTS} ${trip.NIGHTS === 1 ? "night" : "nights"}`;
  details.append(
    el("p", "voyage-dates", `${formatDate(trip.START_DATE)} – ${formatDate(trip.END_DATE)} · ${nights}`),
    el("h3", "voyage-ship", trip.SHIP_NAME),
  );

  if (trip.PORT_STOPS.length > 0) {
    details.append(el("p", "voyage-route", routeSummary(trip.PORT_STOPS)));
    const itinerary = el("details", "voyage-itinerary");
    itinerary.append(el("summary", "", `Itinerary · ${trip.PORT_STOPS.length} stops`));
    const list = el("ol", "trip-itinerary");
    for (const stop of trip.PORT_STOPS) {
      list.append(el("li", "",
        `${stop.PORT_NAME} (${stop.CITY}): ` +
        `${formatDateTime(stop.PSTART_DATE)} – ${formatDateTime(stop.PEND_DATE)}`));
    }
    itinerary.append(list);
    details.append(itinerary);
  }

  details.append(bookingAction(trip));
  item.append(map, details);
  return item;
}

// --- Route maps, drawn only when a card comes into view ------------------------
// Each card's map waits until the card is about to scroll into view; only then
// are its ports' locations fetched (GET /port_locations) and the map drawn by
// route-map.js. Locations already fetched are remembered, so a home port shared
// by many trips is asked for once.

const portLocations = new Map(); // PORT_ID -> {lat, lon} or null

async function locatePorts(portIds) {
  const missing = [...new Set(portIds)].filter((id) => !portLocations.has(id));
  if (missing.length > 0) {
    try {
      const query = missing.map((id) => `port_id=${encodeURIComponent(id)}`).join("&");
      const response = await fetch(`/port_locations?${query}`);
      const found = response.ok ? (await response.json()).locations : {};
      for (const id of missing) portLocations.set(id, found[String(id)] ?? null);
    } catch (error) {
      // leave them unknown; the map says the ports couldn't be located
    }
  }
}

async function drawTripMap(container, trip) {
  await locatePorts(trip.PORT_STOPS.map((stop) => stop.PORT_ID));
  const stops = trip.PORT_STOPS.map((stop) => {
    const where = portLocations.get(stop.PORT_ID);
    return {
      stopNo: stop.STOP_NO, name: stop.PORT_NAME, city: stop.CITY,
      lat: where ? where.lat : NaN, lon: where ? where.lon : NaN,
    };
  });
  window.drawRouteMap(container, stops);
}

const mapTrips = new WeakMap(); // map container -> its trip
const mapObserver = "IntersectionObserver" in window
  ? new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      mapObserver.unobserve(entry.target);
      drawTripMap(entry.target, mapTrips.get(entry.target));
    }
  }, { rootMargin: "400px 0px" }) // start a little before the card is on screen
  : null;

function watchMap(container, trip) {
  if (trip.PORT_STOPS.length === 0 || typeof window.drawRouteMap !== "function") return;
  if (mapObserver) {
    mapTrips.set(container, trip);
    mapObserver.observe(container);
  } else {
    drawTripMap(container, trip); // very old browsers: draw straight away
  }
}

function renderTrips(trips) {
  tripList.replaceChildren();
  tripCount.textContent = `${trips.length} ${trips.length === 1 ? "voyage" : "voyages"}`;
  tripMessage.textContent =
    trips.length === 0 ? "There are no upcoming voyages right now. Check back soon." : "";
  for (const trip of trips) {
    const card = renderTrip(trip);
    tripList.append(card);
    watchMap(card.querySelector(".voyage-map"), trip);
  }
}

// Who is looking? Not signed in (401) means a visitor.
async function loadViewer() {
  try {
    const response = await fetch("/auth/me");
    viewer = response.ok ? await response.json() : null;
  } catch (error) {
    viewer = null;
  }
  // Signed in: the header's account button goes to their bookings instead.
  const accountLink = document.querySelector("#account-link");
  if (viewer && accountLink) {
    accountLink.textContent = viewer.role === "ADMIN" ? "All bookings" : "My bookings";
    accountLink.href = "/my-bookings";
  }
}

async function loadTrips() {
  await loadViewer();
  try {
    const response = await fetch("/available_trips");
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    renderTrips(data.trips);
  } catch (error) {
    // Also what you see if the page was opened as a file instead of through
    // the server: the trip list only loads from http://127.0.0.1:8000.
    tripCount.textContent = "";
    tripMessage.textContent =
      "Couldn't load trips. Make sure the API is running (uvicorn main:app --reload) " +
      "and open this page at http://127.0.0.1:8000/book-cruise.";
  }
}

loadTrips();
