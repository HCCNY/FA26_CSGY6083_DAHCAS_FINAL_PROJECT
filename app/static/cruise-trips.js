const form = document.querySelector("#trip-form");
const shipSelect = document.querySelector("#ship-name");
const tripList = document.querySelector("#trip-list");
const tripCount = document.querySelector("#trip-count");
const tripMessage = document.querySelector("#trip-message");
const listMessage = document.querySelector("#trip-list-message");
const portStops = document.querySelector("#port-stops");
const addStopButton = document.querySelector("#add-stop");
const roomPrices = document.querySelector("#room-prices");
const PRICE_PATTERN = /^\d{1,6}(\.\d{1,2})?$/;
const submitButton = form.querySelector('button[type="submit"]');

let ships = [];
let ports = [];
let submitting = false;
let currentPage = 1;
let focusTripId = null; // set by /admin/cruise-trips?book=ID so that trip is on screen

const tripSort = document.querySelector("#trip-sort");
const filterShip = document.querySelector("#filter-ship");
const filterStart = document.querySelector("#filter-start");
const filterEnd = document.querySelector("#filter-end");
const clearTripFilters = document.querySelector("#clear-trip-filters");
const tripPager = document.querySelector("#trip-pager");
const tripPrev = document.querySelector("#trip-prev");
const tripNext = document.querySelector("#trip-next");
const tripPageLabel = document.querySelector("#trip-page-label");
const tripFilterControls = [tripSort, filterShip, filterStart, filterEnd];

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`;
    throw new Error(detail);
  }
  return data;
}

// Today as "YYYY-MM-DD" in local time, to compare with START_DATE.
function todayIso() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function formatDate(date) {
  return new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });
}

function formatDateTime(dateTime) {
  return new Date(dateTime).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
}

function addPortStop() {
  const row = document.createElement("div");
  row.className = "port-stop-row";

  const portLabel = document.createElement("label");
  portLabel.textContent = "Port";
  const portSelect = document.createElement("select");
  portSelect.className = "stop-port";
  portSelect.required = true;
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Select a port";
  portSelect.append(placeholder);
  for (const port of ports) {
    const option = document.createElement("option");
    option.value = port.PORT_ID;
    option.textContent = port.PORT_NAME;
    portSelect.append(option);
  }
  portLabel.append(portSelect);

  const arrivalLabel = document.createElement("label");
  arrivalLabel.textContent = "Arrival";
  const arrivalInput = document.createElement("input");
  arrivalInput.className = "stop-arrival";
  arrivalInput.type = "datetime-local";
  arrivalInput.required = true;
  arrivalLabel.append(arrivalInput);

  const departureLabel = document.createElement("label");
  departureLabel.textContent = "Departure";
  const departureInput = document.createElement("input");
  departureInput.className = "stop-departure";
  departureInput.type = "datetime-local";
  departureInput.required = true;
  departureLabel.append(departureInput);

  const removeButton = document.createElement("button");
  removeButton.className = "button button-remove-stop";
  removeButton.type = "button";
  removeButton.textContent = "Remove stop";
  removeButton.addEventListener("click", () => row.remove());

  row.append(portLabel, arrivalLabel, departureLabel, removeButton);
  portStops.append(row);
}

// Room prices: one nightly price per kind of room on the chosen ship.
function showRoomPricesMessage(text) {
  const message = document.createElement("p");
  message.className = "room-prices-empty";
  message.textContent = text;
  roomPrices.replaceChildren(message);
}

async function loadRoomTypes(shipId) {
  if (!shipId) {
    showRoomPricesMessage("Select a ship to set its room prices.");
    return;
  }
  showRoomPricesMessage("Loading the ship's rooms...");
  try {
    const data = await requestJson(`/ship_room_types/${encodeURIComponent(shipId)}`);
    if (shipSelect.value !== String(shipId)) return; // the ship changed meanwhile
    if (data.room_types.length === 0) {
      showRoomPricesMessage("This ship has no staterooms yet, so nothing can be booked on it.");
      return;
    }
    roomPrices.replaceChildren();
    for (const type of data.room_types) {
      const row = document.createElement("label");
      row.className = "room-price-row";
      const text = document.createElement("span");
      text.className = "room-price-name";
      const name = document.createElement("strong");
      name.textContent = type.SR_TYPE_NAME;
      const meta = document.createElement("span");
      meta.textContent =
        `${type.ROOMS} room${type.ROOMS === 1 ? "" : "s"} · ${type.NO_BEDS} bed${type.NO_BEDS === 1 ? "" : "s"}` +
        ` · ${type.SIZE} sq ft${type.BALCONY ? " · balcony" : ""}`;
      text.append(name, meta);
      const field = document.createElement("span");
      field.className = "room-price-field";
      field.append("$");
      const input = document.createElement("input");
      input.className = "room-price-input";
      input.inputMode = "decimal";
      input.placeholder = "per night";
      input.required = true;
      input.dataset.typeId = type.SR_TYPE_ID;
      input.dataset.typeName = type.SR_TYPE_NAME;
      input.setAttribute("aria-label", `${type.SR_TYPE_NAME} price per night`);
      field.append(input);
      row.append(text, field);
      roomPrices.append(row);
    }
  } catch (error) {
    showRoomPricesMessage(`Couldn't load the ship's rooms: ${error.message}`);
  }
}

shipSelect.addEventListener("change", () => loadRoomTypes(shipSelect.value));

function normalizeDateTime(value) {
  return value.length === 16 ? `${value}:00` : value;
}

async function verifyPortStops(tripId, expectedStops) {
  const data = await requestJson("/current_port_stops");
  const actualStops = data.port_stops.filter((stop) => stop.TRIP_ID === tripId);
  const matches = actualStops.length === expectedStops.length && expectedStops.every((expected) =>
    actualStops.some((actual) =>
      actual.STOP_NO === expected.stop_no &&
      actual.PORT_ID === expected.port_id &&
      normalizeDateTime(actual.PSTART_DATE) === normalizeDateTime(expected.pstart_date) &&
      normalizeDateTime(actual.PEND_DATE) === normalizeDateTime(expected.pend_date)
    )
  );
  return matches;
}

async function loadTrips(page = currentPage) {
  listMessage.textContent = "Loading scheduled trips...";
  const params = new URLSearchParams({ sort: tripSort.value, page });
  if (filterShip.value) params.set("ship_id", filterShip.value);
  if (filterStart.value) params.set("start_from", filterStart.value);
  if (filterEnd.value) params.set("end_to", filterEnd.value);
  if (focusTripId) params.set("trip_id", focusTripId);
  try {
    const data = await requestJson(`/api/admin/trips?${params}`);
    renderTrips(data);
    listMessage.textContent = "";
  } catch (error) {
    tripList.replaceChildren();
    tripCount.textContent = "";
    tripPager.hidden = true;
    listMessage.textContent = `Couldn't load scheduled trips: ${error.message}. Refresh the page to retry.`;
  }
}

function renderTrips(data) {
  const trips = data.trips;
  tripList.replaceChildren();
  tripCount.textContent = `${data.total} ${data.total === 1 ? "trip" : "trips"}`;
  currentPage = data.page;
  tripPager.hidden = data.pages <= 1;
  tripPageLabel.textContent = `Page ${data.page} of ${data.pages}`;
  tripPrev.disabled = data.page <= 1;
  tripNext.disabled = data.page >= data.pages;
  if (trips.length === 0) {
    const emptyState = document.createElement("p");
    emptyState.className = "empty-state-message";
    const filtered = tripFilterControls.some((c) => c.value !== (c.options?.[0]?.value ?? "")) || focusTripId;
    emptyState.textContent = filtered
      ? "No trips match these filters."
      : "There are no scheduled trips yet.";
    tripList.append(emptyState);
    return;
  }

  const shipNames = new Map(ships.map((ship) => [ship.SHIP_ID, ship.SHIP_NAME]));
  const portNames = new Map(ports.map((port) => [port.PORT_ID, port.PORT_NAME]));
  for (const trip of trips) {
    const name = shipNames.get(trip.SHIP_ID) ?? `Ship ${trip.SHIP_ID}`;
    const item = document.createElement("article");
    item.className = "trip-item";
    const details = document.createElement("div");
    details.className = "trip-details";
    const shipName = document.createElement("h3");
    shipName.textContent = name;
    const dates = document.createElement("p");
    const nights = Math.round(
      (new Date(`${trip.END_DATE}T00:00:00`) - new Date(`${trip.START_DATE}T00:00:00`)) / 86400000);
    dates.textContent =
      `${formatDate(trip.START_DATE)} – ${formatDate(trip.END_DATE)} · ${nights} nights · Trip ${trip.TRIP_ID}`;
    const itinerary = document.createElement("ol");
    itinerary.className = "trip-itinerary";
    for (const stop of trip.stops) {
      const stopItem = document.createElement("li");
      const portName = portNames.get(stop.PORT_ID) ?? `Port ${stop.PORT_ID}`;
      stopItem.textContent =
        `${portName}: ${formatDateTime(stop.PSTART_DATE)} – ${formatDateTime(stop.PEND_DATE)}`;
      itinerary.append(stopItem);
    }
    const removeButton = document.createElement("button");
    removeButton.className = "button button-danger";
    removeButton.type = "button";
    removeButton.textContent = "Remove trip";
    removeButton.setAttribute("aria-label", `Remove ${name} trip ${trip.TRIP_ID}`);
    removeButton.addEventListener("click", async () => {
      if (!window.confirm(`Permanently remove trip ${trip.TRIP_ID} and its port stops?`)) {
        return;
      }
      removeButton.disabled = true;
      try {
        await requestJson(`/delete_trip/${trip.TRIP_ID}`, { method: "DELETE" });
        tripMessage.textContent = `Trip ${trip.TRIP_ID} removed.`;
        await loadTrips();
      } catch (error) {
        tripMessage.textContent = `Couldn't remove trip: ${error.message}`;
        removeButton.disabled = false;
      }
    });
    details.append(shipName, dates, itinerary);

    // Booking (trip-booking.js): only for trips that haven't sailed yet.
    const actions = document.createElement("div");
    actions.className = "trip-actions";
    if (trip.START_DATE >= todayIso()) {
      const bookButton = document.createElement("button");
      bookButton.className = "button button-primary";
      bookButton.type = "button";
      bookButton.textContent = "Book for a group";
      bookButton.setAttribute("aria-label", `Book ${name} trip ${trip.TRIP_ID} for a group`);
      bookButton.addEventListener("click", () => window.openTripBooking(trip, name));
      actions.append(bookButton);
    } else {
      const sailed = document.createElement("span");
      sailed.className = "trip-status";
      sailed.textContent = "Sailed";
      actions.append(sailed);
    }
    actions.append(removeButton);
    item.id = `trip-${trip.TRIP_ID}`;
    item.append(details, actions);
    tripList.append(item);
  }
}

addStopButton.addEventListener("click", addPortStop);

for (const control of tripFilterControls) {
  control.addEventListener("change", () => loadTrips(1));
}
clearTripFilters.addEventListener("click", () => {
  for (const control of tripFilterControls) control.value = control.options?.[0]?.value ?? "";
  focusTripId = null;
  loadTrips(1);
});
tripPrev.addEventListener("click", () => loadTrips(currentPage - 1));
tripNext.addEventListener("click", () => loadTrips(currentPage + 1));

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitting) return;

  const start = document.querySelector("#start-date").value;
  const end = document.querySelector("#end-date").value;
  const stops = [...portStops.querySelectorAll(".port-stop-row")].map((row, index) => ({
    stop_no: index + 1,
    port_id: Number(row.querySelector(".stop-port").value),
    pstart_date: row.querySelector(".stop-arrival").value,
    pend_date: row.querySelector(".stop-departure").value,
  }));
  if (end <= start) {
    tripMessage.textContent = "End date must be after the start date.";
    document.querySelector("#end-date").focus();
    return;
  }
  if (stops.length === 0) {
    tripMessage.textContent = "Add at least one port stop to the itinerary.";
    addStopButton.focus();
    return;
  }
  for (const [index, stop] of stops.entries()) {
    if (
      stop.pend_date <= stop.pstart_date ||
      stop.pstart_date.slice(0, 10) < start ||
      stop.pend_date.slice(0, 10) > end ||
      (index > 0 && stop.pstart_date < stops[index - 1].pend_date)
    ) {
      tripMessage.textContent =
        "Each stop must be within the trip dates and follow the previous stop, with departure after arrival.";
      portStops.querySelectorAll(".stop-arrival")[index].focus();
      return;
    }
  }

  const priceInputs = [...roomPrices.querySelectorAll(".room-price-input")];
  if (priceInputs.length === 0) {
    tripMessage.textContent = "This ship has no rooms to price yet, so the trip couldn't be booked.";
    return;
  }
  const room_prices = [];
  for (const input of priceInputs) {
    const value = input.value.trim().replace(/[$,]/g, "");
    if (!PRICE_PATTERN.test(value) || Number(value) <= 0) {
      tripMessage.textContent =
        `Enter a nightly price for ${input.dataset.typeName}, e.g. 225.00 (more than 0, at most 2 decimals).`;
      input.focus();
      return;
    }
    room_prices.push({ sr_type_id: Number(input.dataset.typeId), price_per_night: value });
  }

  submitting = true;
  submitButton.disabled = true;
  tripMessage.textContent = "Saving trip...";
  const payload = {
    ship_id: Number(shipSelect.value),
    start_date: start,
    end_date: end,
    port_stops: stops,
    room_prices,
  };
  try {
    const result = await requestJson("/create_trip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    form.reset();
    portStops.replaceChildren();
    addPortStop();
    showRoomPricesMessage("Select a ship to set its room prices.");
    try {
      const verified = await verifyPortStops(result.trip_id, stops);
      if (verified) {
        tripMessage.textContent =
          `Trip ${result.trip_id} created with ${stops.length} port ${stops.length === 1 ? "stop" : "stops"}.`;
      } else {
        tripMessage.textContent = `Trip ${result.trip_id} was created, but its saved port stops do not match. Check the server terminal and database; do not resubmit the trip.`;
      }
    } catch (error) {
      tripMessage.textContent = `Trip ${result.trip_id} was created, but its port stops could not be verified: ${error.message}. Check the server terminal and database; do not resubmit the trip.`;
    }
    await loadTrips();
  } catch (error) {
    tripMessage.textContent = `Couldn't confirm trip creation: ${error.message}. Check scheduled trips before retrying.`;
  } finally {
    submitting = false;
    submitButton.disabled = false;
  }
});

// /admin/cruise-trips?book=12 opens the booking panel for trip 12
// (the Book a cruise list links admins here).
function openRequestedBooking() {
  const tripId = Number(new URLSearchParams(window.location.search).get("book"));
  const button = tripId ? document.querySelector(`#trip-${tripId} .button-primary`) : null;
  if (button) {
    button.scrollIntoView({ block: "center" });
    button.click();
  }
}

async function initialize() {
  tripMessage.textContent = "Loading ships and ports...";
  try {
    const [shipData, portData] = await Promise.all([
      requestJson("/get_cruises"),
      requestJson("/current_ports"),
    ]);
    ships = shipData.cruises;
    ports = portData.ports;
    for (const ship of ships) {
      const option = document.createElement("option");
      option.value = ship.SHIP_ID;
      option.textContent = ship.SHIP_NAME;
      shipSelect.append(option);
      const filterOption = option.cloneNode(true);
      filterShip.append(filterOption);
    }
    shipSelect.disabled = ships.length === 0;
    addStopButton.disabled = ports.length === 0;
    submitButton.disabled = ships.length === 0 || ports.length === 0;
    if (ports.length > 0) addPortStop();
    tripMessage.textContent = ships.length === 0 || ports.length === 0
      ? "Add at least one ship and one port before creating a trip."
      : "";
    const requested = Number(new URLSearchParams(window.location.search).get("book"));
    if (requested) focusTripId = requested;
    await loadTrips(1);
    openRequestedBooking();
  } catch (error) {
    tripMessage.textContent = `Couldn't load ships or ports: ${error.message}. Refresh the page to retry.`;
    listMessage.textContent = "Scheduled trips could not be loaded.";
  }
}

initialize();
