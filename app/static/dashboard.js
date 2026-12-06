const list = document.querySelector("#trip-list");
const empty = document.querySelector("#empty-trips");
const message = document.querySelector("#trip-message");

const formatDate = (date) =>
  new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });

function render(trips) {
  list.replaceChildren();
  empty.hidden = trips.length > 0;
  for (const trip of trips) {
    const item = document.createElement("article");
    item.className = "trip-item";

    const details = document.createElement("div");
    details.className = "trip-details";
    const title = document.createElement("h3");
    title.textContent = trip.ship_name;
    const dates = document.createElement("p");
    dates.textContent =
      `${formatDate(trip.start_date)} – ${formatDate(trip.end_date)} · ${trip.nights} nights · ` +
      `Booking ${trip.booking_id}`;
    const owed = Number(trip.balance);
    const status = document.createElement("p");
    status.textContent = owed > 0
      ? `Balance due: ${owed.toLocaleString(undefined, { style: "currency", currency: "USD" })}`
      : "Paid in full";
    details.append(title, dates, status);

    const actions = document.createElement("div");
    actions.className = "trip-actions";
    const link = document.createElement("a");
    link.className = "button button-primary";
    link.href = "/my-bookings";
    link.textContent = owed > 0 ? "View & pay" : "View booking";
    actions.append(link);

    item.append(details, actions);
    list.append(item);
  }
}

async function load() {
  try {
    const response = await fetch("/api/my-trips");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render((await response.json()).trips);
  } catch (error) {
    message.textContent = `Couldn't load your trips: ${error.message}`;
  }
}

load();
