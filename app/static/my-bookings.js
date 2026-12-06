// "Change this trip" on /my-bookings: pick another room and tick packages for each
// traveler. The server checks everything and its message is shown in the form.
// All text is set with textContent, never innerHTML.

const csrfToken = document.querySelector("main[data-csrf]")?.dataset.csrf ?? "";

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

const dollars = (amount) =>
  Number(amount).toLocaleString(undefined, { style: "currency", currency: "USD" });

async function toggleEditor(container, button) {
  const existing = container.querySelector(".booking-editor");
  if (existing) {
    existing.remove();
    button.setAttribute("aria-expanded", "false");
    return;
  }
  button.setAttribute("aria-expanded", "true");
  const bookingId = container.dataset.bookingId;

  const form = document.createElement("form");
  form.className = "booking-editor";
  const status = document.createElement("p");
  status.className = "trip-message";
  status.setAttribute("role", "status");
  status.textContent = "Loading your options...";
  form.append(status);
  container.append(form);

  let options;
  try {
    options = await requestJson(`/api/my-bookings/${bookingId}/edit-options`);
  } catch (error) {
    status.textContent = `Couldn't load your options: ${error.message}`;
    return;
  }
  form.replaceChildren();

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
      (room.is_current ? " (your current room)" : "");
    roomSelect.append(option);
  }
  roomLabel.append(roomSelect);
  const roomNote = document.createElement("p");
  roomNote.className = "trip-date-hint";
  roomNote.textContent =
    "Another room of the same kind keeps your price. A different kind uses this trip's " +
    "current price for it. Your total changes to match; nothing is charged until you pay, and if you have already paid more than the new total, the difference is refunded.";
  form.append(roomLabel, roomNote);

  const chosen = new Set(options.selected.map((x) => `${x.customer_id}:${x.package_id}`));
  const boxes = [];
  const heading = document.createElement("p");
  heading.className = "booking-label";
  heading.textContent = "Packages for each traveler";
  form.append(heading);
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
    form.append(group);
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
  cancel.addEventListener("click", () => toggleEditor(container, button));
  buttons.append(save, cancel);
  form.append(buttons, status);
  status.textContent = "";

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = "Saving...";
    try {
      const result = await requestJson(`/api/my-bookings/${bookingId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({
          stateroom_id: Number(roomSelect.value),
          packages: boxes
            .filter((x) => x.box.checked)
            .map((x) => ({ customer_id: x.customer_id, package_id: x.package_id })),
        }),
      });
      const owes = Number(result.balance);
      const refunded = Number(result.refunded);
      const message =
        `Booking ${bookingId} updated. New total: ${dollars(result.total_due)}. ` +
        (refunded > 0
          ? `A refund of ${dollars(refunded)} was issued to your original payment method. `
          : "") +
        `Paid so far: ${dollars(result.total_paid)}. ` +
        (owes > 0 ? `Balance: ${dollars(owes)}.` : "Paid in full.");
      window.location.assign(`/my-bookings?updated=${encodeURIComponent(message)}`);
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    }
  });
}

for (const container of document.querySelectorAll(".booking-change")) {
  const button = container.querySelector(".change-trip");
  button.addEventListener("click", () => toggleEditor(container, button));
}
