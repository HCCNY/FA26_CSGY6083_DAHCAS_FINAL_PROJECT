// Book a cruise page: loads upcoming trips from GET /available_trips and shows
// each as a voyage card: a route map of its port stops, the dates, the route,
// the itinerary, the starting price, and a way to book.
//
//   * Signed-in customers: "Book this voyage" opens the booking panel
//     (trip-booking.js) for their own travel group.
//   * Admins: "Book for a group" opens the same panel with a group picker.
//   * Visitors: "Sign in to book".
// Two sideways-scrolling rows:
//   * "Sailing from near you" (signed-in customers): voyages whose first port is
//     closest to their home city, from GET /available_trips/near_me.
//   * "All upcoming voyages": soonest departure first, with a marker where each
//     month starts and month buttons above to jump along it.
// Each map is drawn by route-map.js when its card scrolls into view. Text is set with textContent, never innerHTML.

const tripList = document.querySelector("#trip-list");
const tripCount = document.querySelector("#trip-count");
const tripMessage = document.querySelector("#trip-message");
const toolbar = document.querySelector("#voyage-toolbar");
const monthNav = document.querySelector("#voyage-months");
const nearSection = document.querySelector("#near-section");
const nearList = document.querySelector("#near-list");
const nearNote = document.querySelector("#near-note");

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

// "2027-01-10" -> a local Date at midnight
function dayOf(date) {
  return new Date(`${String(date).slice(0, 10)}T00:00:00`);
}

// "2027-01" -> "January 2027" (long) or "Jan 2027"
function monthName(key, style = "short") {
  return dayOf(`${key}-01`).toLocaleDateString(undefined, { month: style, year: "numeric" });
}

// How soon a voyage leaves, counted in whole days from today.
function departsIn(startDate) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((dayOf(startDate) - today) / 86400000);
  if (days <= 0) return "Departs today";
  if (days === 1) return "Departs tomorrow";
  if (days < 60) return `Departs in ${days} days`;
  return `Departs in ${Math.round(days / 30.4)} months`;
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
// badge: {text, highlight} shown above the dates.
function renderTrip(trip, badge, id) {
  const item = el("article", "voyage");
  if (id) item.id = id;
  item.dataset.month = String(trip.START_DATE).slice(0, 7);

  const map = el("div", "voyage-map");
  map.append(el("p", "route-map-empty", trip.PORT_STOPS.length ? "Charting the route…" : "No port stops yet."));

  const details = el("div", "voyage-details");
  const nights = `${trip.NIGHTS} ${trip.NIGHTS === 1 ? "night" : "nights"}`;
  details.append(
    el("p", badge.highlight ? "voyage-soon voyage-soon-next" : "voyage-soon", badge.text),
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

// One observer per row, since each row scrolls on its own.
const mapTrips = new WeakMap(); // map container -> its trip
const mapObservers = new Map(); // row -> its observer

function watchMap(container, trip, row) {
  if (trip.PORT_STOPS.length === 0 || typeof window.drawRouteMap !== "function") return;
  if (!("IntersectionObserver" in window)) {
    drawTripMap(container, trip); // very old browsers: draw straight away
    return;
  }
  if (!mapObservers.has(row)) {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        observer.unobserve(entry.target);
        drawTripMap(entry.target, mapTrips.get(entry.target));
      }
    }, { root: row, rootMargin: "0px 900px" }); // start a little before the card slides in
    mapObservers.set(row, observer);
  }
  mapTrips.set(container, trip);
  mapObservers.get(row).observe(container);
}

// --- Rows: arrows that page sideways and grey out at either end ----------------

function makeRail(row, prev, next, onUpdate = () => {}) {
  const update = () => {
    prev.disabled = row.scrollLeft <= 4;
    next.disabled = row.scrollLeft + row.clientWidth >= row.scrollWidth - 4;
    // Nothing to scroll to: no arrows at all.
    prev.parentElement.classList.toggle("is-idle", prev.disabled && next.disabled);
    onUpdate();
  };
  const step = (direction) => {
    const card = row.querySelector(".voyage");
    const width = card ? card.getBoundingClientRect().width + 18 : 400;
    const perView = Math.max(1, Math.floor(row.clientWidth / width));
    row.scrollBy({ left: direction * perView * width, behavior: "smooth" });
  };
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  let frame = 0;
  row.addEventListener("scroll", () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(update);
  }, { passive: true });
  window.addEventListener("resize", update);
  return update;
}

// --- "All upcoming voyages": month markers and month buttons -------------------

const monthButtons = new Map(); // "2027-01" -> its button
const monthMarkers = new Map(); // "2027-01" -> its marker on the row

function scrollRailTo(node) {
  tripList.scrollTo({ left: node.offsetLeft - tripList.offsetLeft, behavior: "smooth" });
}

// Light up the months whose voyages are on screen.
function updateMonths() {
  const from = tripList.scrollLeft + 20;
  const to = tripList.scrollLeft + tripList.clientWidth - 20;
  const showing = new Set();
  for (const card of tripList.querySelectorAll(".voyage")) {
    const left = card.offsetLeft - tripList.offsetLeft;
    if (left + card.offsetWidth > from && left < to) showing.add(card.dataset.month);
  }
  for (const [key, button] of monthButtons) {
    button.classList.toggle("is-current", showing.has(key));
    if (showing.has(key)) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  // Keep the first lit month button in sight when the buttons overflow.
  const lit = monthNav.querySelector(".is-current");
  if (lit && monthNav.scrollWidth > monthNav.clientWidth) {
    const left = lit.offsetLeft - monthNav.offsetLeft;
    if (left < monthNav.scrollLeft || left + lit.offsetWidth > monthNav.scrollLeft + monthNav.clientWidth) {
      monthNav.scrollTo({ left: Math.max(0, left - 8), behavior: "smooth" });
    }
  }
}

const updateAllRail = makeRail(tripList, document.querySelector("#voyage-prev"),
  document.querySelector("#voyage-next"), updateMonths);
const updateNearRail = makeRail(nearList, document.querySelector("#near-prev"),
  document.querySelector("#near-next"));

function renderTrips(trips) {
  tripList.replaceChildren();
  monthNav.replaceChildren();
  monthButtons.clear();
  monthMarkers.clear();
  tripCount.textContent = `${trips.length} ${trips.length === 1 ? "voyage" : "voyages"}`;
  tripMessage.textContent =
    trips.length === 0 ? "There are no upcoming voyages right now. Check back soon." : "";
  toolbar.hidden = trips.length === 0;

  // Soonest departure first (the API already sends them this way).
  const sorted = [...trips].sort((a, b) =>
    String(a.START_DATE).localeCompare(String(b.START_DATE)) || a.TRIP_ID - b.TRIP_ID);

  const perMonth = new Map();
  for (const trip of sorted) {
    const key = String(trip.START_DATE).slice(0, 7);
    perMonth.set(key, (perMonth.get(key) || 0) + 1);
  }

  sorted.forEach((trip, index) => {
    const key = String(trip.START_DATE).slice(0, 7);
    if (!monthMarkers.has(key)) {
      const marker = el("div", "voyage-month-marker");
      marker.setAttribute("aria-hidden", "true");
      const [year] = key.split("-");
      marker.append(
        el("span", "voyage-month-name", dayOf(`${key}-01`).toLocaleDateString(undefined, { month: "long" })),
        el("span", "voyage-month-year", year),
        el("span", "voyage-month-count", `${perMonth.get(key)} ${perMonth.get(key) === 1 ? "voyage" : "voyages"}`),
      );
      tripList.append(marker);
      monthMarkers.set(key, marker);

      const button = el("button", "voyage-month-button");
      button.type = "button";
      button.append(el("span", "", monthName(key)), el("span", "voyage-month-button-count", String(perMonth.get(key))));
      button.setAttribute("aria-label", `${monthName(key, "long")}: ${perMonth.get(key)} voyages`);
      button.addEventListener("click", () => scrollRailTo(marker));
      monthNav.append(button);
      monthButtons.set(key, button);
    }
    const badge = index === 0
      ? { text: `Next departure · ${departsIn(trip.START_DATE)}`, highlight: true }
      : { text: departsIn(trip.START_DATE), highlight: false };
    const card = renderTrip(trip, badge, `trip-${trip.TRIP_ID}`);
    tripList.append(card);
    watchMap(card.querySelector(".voyage-map"), trip, tripList);
  });
  tripList.scrollLeft = 0;
  updateAllRail();
}

// --- "Sailing from near you" ---------------------------------------------------

function homeName(home) {
  return home.STATE ? `${home.CITY}, ${home.STATE}` : home.CITY;
}

function miles(n) {
  return `${Number(n).toLocaleString("en-US")} mi`;
}

// Only for signed-in customers; visitors and admins have no home address here.
async function renderNearMe(trips) {
  if (!viewer || viewer.role === "ADMIN") return;
  let data;
  try {
    const response = await fetch("/available_trips/near_me");
    if (!response.ok) return;
    data = await response.json();
  } catch (error) {
    return; // this row is a bonus; the full list below still works
  }
  if (!data.home) return;

  const city = homeName(data.home);
  const heading = document.querySelector("#near-heading");
  nearSection.hidden = false;
  nearList.replaceChildren();

  if (!data.located || data.trips.length === 0) {
    heading.textContent = `Sailing from near ${data.home.CITY}`;
    nearNote.textContent = data.located
      ? `No voyages are leaving near ${city} right now. Explore every departure below.`
      : `We're still placing ${city} on our charts. Explore every departure below.`;
    nearList.hidden = true;
    nearSection.querySelector(".voyage-arrows").hidden = true;
    return;
  }

  heading.textContent = data.nearby
    ? `Sailing from near ${data.home.CITY}`
    : `Closest departures to ${data.home.CITY}`;
  nearNote.textContent = data.nearby
    ? `Voyages leaving within easy reach of ${city}, closest port first.`
    : `Nothing leaves within easy reach of ${city} yet, so here are the nearest ports.`;

  const byId = new Map(trips.map((trip) => [trip.TRIP_ID, trip]));
  for (const near of data.trips) {
    const trip = byId.get(near.TRIP_ID);
    if (!trip) continue;
    const text = near.HOME_CITY
      ? `Departs from your home city · ${near.DEPARTS_FROM}`
      : `Departs ${near.DEPARTS_FROM} · ${miles(near.MILES)} from home`;
    const card = renderTrip(trip, { text, highlight: true });
    nearList.append(card);
    watchMap(card.querySelector(".voyage-map"), trip, nearList);
  }
  nearList.scrollLeft = 0;
  updateNearRail();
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
    renderNearMe(data.trips);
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
