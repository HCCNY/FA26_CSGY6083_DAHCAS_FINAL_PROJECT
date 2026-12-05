const form = document.querySelector("#search-form");
const nameInput = document.querySelector("#search-name");
const list = document.querySelector("#booking-list");
const count = document.querySelector("#booking-count");
const message = document.querySelector("#booking-message");

async function requestJson(url, options) {
  const response = await fetch(url, options);
  let data = {};
  try {
    data = await response.json();
  } catch (_) {
    /* non-JSON error body */
  }
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`);
  }
  return data;
}

const formatDate = (date) =>
  new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });

const dollars = (amount) =>
  Number(amount).toLocaleString(undefined, { style: "currency", currency: "USD" });

function render(bookings, searched) {
  list.replaceChildren();
  count.textContent = `${bookings.length} ${bookings.length === 1 ? "booking" : "bookings"}`;
  if (bookings.length === 0) {
    message.textContent = searched
      ? `No bookings found for "${searched}".`
      : "There are no bookings yet.";
    return;
  }
  message.textContent = "";

  for (const b of bookings) {
    const item = document.createElement("article");
    item.className = "trip-item";

    const details = document.createElement("div");
    details.className = "trip-details";
    const title = document.createElement("h3");
    title.textContent = `Booking ${b.booking_id} · ${b.ship_name}`;
    const dates = document.createElement("p");
    dates.textContent =
      `${formatDate(b.start_date)} – ${formatDate(b.end_date)} · ${b.nights} nights · ` +
      `${b.room_type} (stateroom ${b.stateroom_id})`;
    const who = document.createElement("p");
    who.textContent = `Travelers: ${b.travelers.join(", ")}`;
    const money = document.createElement("p");
    money.textContent =
      `Total ${dollars(b.total_due)} · Paid ${dollars(b.total_paid)} · ` +
      `Balance ${dollars(b.balance)}`;
    details.append(title, dates, who, money);

    const actions = document.createElement("div");
    actions.className = "trip-actions";
    const cancel = document.createElement("button");
    cancel.className = "button button-danger";
    cancel.type = "button";
    cancel.textContent = "Cancel booking";
    cancel.setAttribute("aria-label", `Cancel booking ${b.booking_id}`);
    cancel.addEventListener("click", async () => {
      const paid = Number(b.total_paid) > 0
        ? `\n\nThe customer has paid ${dollars(b.total_paid)}. Those payments are deleted ` +
          "with the booking, so refund them separately."
        : "";
      if (!window.confirm(`Cancel booking ${b.booking_id} for ${b.travelers.join(", ")}?${paid}`)) {
        return;
      }
      cancel.disabled = true;
      try {
        const result = await requestJson(`/api/admin/bookings/${b.booking_id}`, {
          method: "DELETE",
        });
        await search();
        message.textContent =
          `Booking ${result.booking_id} cancelled.` +
          (Number(result.refund_due) > 0 ? ` Refund due: ${dollars(result.refund_due)}.` : "");
      } catch (error) {
        message.textContent = `Couldn't cancel booking: ${error.message}`;
        cancel.disabled = false;
      }
    });
    actions.append(cancel);

    item.append(details, actions);
    list.append(item);
  }
}

async function search() {
  const name = nameInput.value.trim();
  try {
    const data = await requestJson(`/api/admin/bookings?name=${encodeURIComponent(name)}`);
    render(data.bookings, name);
  } catch (error) {
    list.replaceChildren();
    count.textContent = "";
    message.textContent = `Couldn't load bookings: ${error.message}`;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  search();
});

search();
