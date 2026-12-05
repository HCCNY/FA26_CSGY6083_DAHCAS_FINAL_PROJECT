const form = document.querySelector("#search-form");
const nameInput = document.querySelector("#search-name");
const list = document.querySelector("#booking-list");
const count = document.querySelector("#booking-count");
const message = document.querySelector("#booking-message");
const statusFilter = document.querySelector("#status-filter");
const paymentFilter = document.querySelector("#payment-filter");
const startFrom = document.querySelector("#start-from");
const startTo = document.querySelector("#start-to");
const bookedWithin = document.querySelector("#booked-within");
const sortSelect = document.querySelector("#sort");
const clearFilters = document.querySelector("#clear-filters");
const filterControls = [statusFilter, paymentFilter, startFrom, startTo, bookedWithin, sortSelect];
const pager = document.querySelector("#pager");
const prevPage = document.querySelector("#prev-page");
const nextPage = document.querySelector("#next-page");
const pageLabel = document.querySelector("#page-label");

let currentPage = 1;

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

function render(data, searched) {
  const bookings = data.bookings;
  list.replaceChildren();
  count.textContent = `${data.total} ${data.total === 1 ? "booking" : "bookings"}`;
  currentPage = data.page;
  pager.hidden = data.pages <= 1;
  pageLabel.textContent = `Page ${data.page} of ${data.pages}`;
  prevPage.disabled = data.page <= 1;
  nextPage.disabled = data.page >= data.pages;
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
        await search(currentPage);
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

async function search(page = 1) {
  const name = nameInput.value.trim();
  const params = new URLSearchParams({
    name,
    status: statusFilter.value,
    payment: paymentFilter.value,
    booked_within: bookedWithin.value,
    sort: sortSelect.value,
    page,
  });
  if (startFrom.value) params.set("start_from", startFrom.value);
  if (startTo.value) params.set("start_to", startTo.value);
  try {
    const data = await requestJson(`/api/admin/bookings?${params}`);
    render(data, name);
  } catch (error) {
    list.replaceChildren();
    count.textContent = "";
    pager.hidden = true;
    message.textContent = `Couldn't load bookings: ${error.message}`;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  search(1);
});
for (const control of filterControls) {
  control.addEventListener("change", () => search(1));
}
clearFilters.addEventListener("click", () => {
  nameInput.value = "";
  for (const control of filterControls) control.value = control.options?.[0]?.value ?? "";
  search(1);
});
prevPage.addEventListener("click", () => search(currentPage - 1));
nextPage.addEventListener("click", () => search(currentPage + 1));

search(1);
