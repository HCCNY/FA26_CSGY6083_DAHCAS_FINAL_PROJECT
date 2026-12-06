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

const todayIso = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

// "Edit booking" panel: pick another room and tick packages per traveler. The server
// checks everything (free room, same ship, travelers in the group) and explains refusals.
async function toggleEditor(b, details, button) {
  const existing = details.querySelector(".booking-editor");
  if (existing) {
    existing.remove();
    button.setAttribute("aria-expanded", "false");
    return;
  }
  button.setAttribute("aria-expanded", "true");
  const editor = document.createElement("form");
  editor.className = "booking-editor";
  const status = document.createElement("p");
  status.className = "trip-message";
  status.setAttribute("role", "status");
  status.textContent = "Loading options...";
  editor.append(status);
  details.append(editor);

  let options;
  try {
    options = await requestJson(`/api/admin/bookings/${b.booking_id}/edit-options`);
  } catch (error) {
    status.textContent = `Couldn't load options: ${error.message}`;
    return;
  }
  editor.replaceChildren();

  const roomLabel = document.createElement("label");
  roomLabel.className = "booking-label";
  roomLabel.textContent = "Stateroom";
  const roomSelect = document.createElement("select");
  roomSelect.className = "booking-input";
  for (const room of options.rooms) {
    const option = document.createElement("option");
    option.value = room.stateroom_id;
    option.textContent =
      `${room.type_name} · ${room.ship_part} · ${dollars(room.price_per_night)}/night` +
      (room.is_current ? " (current room)" : "");
    roomSelect.append(option);
  }
  roomLabel.append(roomSelect);
  const roomNote = document.createElement("p");
  roomNote.className = "trip-date-hint";
  roomNote.textContent =
    "Another room of the same kind keeps the price the booking was made at. A different " +
    "kind uses this trip's current price for it.";
  editor.append(roomLabel, roomNote);

  const chosen = new Set(options.selected.map((x) => `${x.customer_id}:${x.package_id}`));
  const boxes = [];
  const packagesHeading = document.createElement("p");
  packagesHeading.className = "booking-label";
  packagesHeading.textContent = "Packages for each traveler";
  editor.append(packagesHeading);
  for (const traveler of options.travelers) {
    const group = document.createElement("fieldset");
    group.className = "booking-editor-traveler";
    const legend = document.createElement("legend");
    legend.textContent = `${traveler.first_name} ${traveler.last_name}`;
    group.append(legend);
    for (const pkg of options.packages) {
      const row = document.createElement("label");
      row.className = "booking-editor-package";
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = chosen.has(`${traveler.customer_id}:${pkg.package_id}`);
      const text = document.createElement("span");
      text.textContent =
        `${pkg.name} · ${dollars(pkg.rate)} ${pkg.rate_type === "N" ? "per night" : "per trip"}`;
      row.append(box, text);
      group.append(row);
      boxes.push({ box, customer_id: traveler.customer_id, package_id: pkg.package_id });
    }
    editor.append(group);
  }

  const buttons = document.createElement("div");
  buttons.className = "trip-date-buttons";
  const save = document.createElement("button");
  save.className = "button button-primary";
  save.type = "submit";
  save.textContent = "Save changes";
  const cancel = document.createElement("button");
  cancel.className = "button button-secondary";
  cancel.type = "button";
  cancel.textContent = "Cancel";
  cancel.addEventListener("click", () => toggleEditor(b, details, button));
  buttons.append(save, cancel);
  editor.append(buttons, status);
  status.textContent = "";

  editor.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = "Saving...";
    try {
      const result = await requestJson(`/api/admin/bookings/${b.booking_id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          stateroom_id: Number(roomSelect.value),
          packages: boxes
            .filter((x) => x.box.checked)
            .map((x) => ({ customer_id: x.customer_id, package_id: x.package_id })),
        }),
      });
      await search(currentPage);
      const owes = Number(result.balance);
      const standing = Number(result.refunded) > 0
        ? `The customer had paid more than the new total, so ${dollars(result.refunded)} was refunded.`
        : owes > 0
          ? `The customer still owes ${dollars(owes)}.`
          : "Paid in full: nothing more is owed.";
      message.textContent =
        `Booking ${b.booking_id} updated. New total: ${dollars(result.total_due)}. ` +
        `Paid by the customer: ${dollars(result.total_paid)}. ${standing}`;
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    }
  });
}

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
    if (b.start_date >= todayIso()) {
      const edit = document.createElement("button");
      edit.className = "button button-secondary";
      edit.type = "button";
      edit.textContent = "Edit booking";
      edit.setAttribute("aria-label", `Edit booking ${b.booking_id}`);
      edit.setAttribute("aria-expanded", "false");
      edit.addEventListener("click", () => toggleEditor(b, details, edit));
      actions.append(edit);
    }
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
