// Booking panel: book a trip for a travel group.
//
//   window.openTripBooking(trip, shipName, { mode: "customer" | "admin" })
//
// Customer (from Book a cruise): books for their own group.
//   1. pick a free stateroom (each shows the trip's nightly price for its kind)
//   2. tick packages for each traveler in the group (optional)
// Admin (from Manage cruise trips or Book a cruise): first picks the group.
//
// API:  GET  /book_trip/{trip}/options            rooms, packages (+ groups, admins)
//       GET  /book_trip/{trip}/options?group_id=  + that group's travelers (admins)
//       POST /book_trip                           saves ADH_BOOKING + ADH_PACKAGE_BOOKED
// The booking then appears on /my-bookings, where the customer pays.
// All text is set with textContent, never innerHTML.

(() => {
  let dialog;
  let parts = {};
  let state = {};

  // --- small helpers ---------------------------------------------------------

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function toCents(text) {
    return Math.round(Number(text) * 100);
  }

  function money(cents) {
    return "$" + (cents / 100).toLocaleString("en-US", {
      minimumFractionDigits: 2, maximumFractionDigits: 2,
    });
  }

  function formatDate(date) {
    return new Date(`${String(date).slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, {
      year: "numeric", month: "short", day: "numeric",
    });
  }

  async function requestJson(url, options) {
    const response = await fetch(url, options);
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      // not JSON: fall through to the status code
    }
    if (!response.ok) {
      let detail = `HTTP ${response.status}`;
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail) && data.detail[0]?.msg) detail = data.detail[0].msg;
      if (response.status === 401) detail = "Your session has ended. Sign in again.";
      throw new Error(detail);
    }
    return data;
  }

  // --- building the dialog (once) ------------------------------------------------

  function step(title, hint) {
    const section = el("fieldset", "booking-step");
    const legend = el("legend", "booking-step-title");
    const number = el("span", "booking-step-number");
    legend.append(number, el("span", "", title));
    section.append(legend);
    if (hint) section.append(el("p", "booking-step-hint", hint));
    return section;
  }

  function build() {
    dialog = el("dialog", "booking-dialog");
    dialog.setAttribute("aria-labelledby", "booking-title");

    const header = el("header", "booking-header");
    const titles = el("div");
    const eyebrow = el("p", "booking-eyebrow");
    const title = el("h2", "booking-title");
    title.id = "booking-title";
    const subtitle = el("p", "booking-subtitle");
    titles.append(eyebrow, title, subtitle);
    const close = el("button", "booking-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Close");
    close.addEventListener("click", () => dialog.close());
    header.append(titles, close);

    const body = el("div", "booking-body");
    const alert = el("div", "alert alert-error booking-alert");
    alert.setAttribute("role", "alert");
    alert.hidden = true;

    const groupStep = step("Travel group", "The booking belongs to the whole group.");
    const groupLabel = el("label", "booking-label", "Customer's group");
    groupLabel.htmlFor = "booking-group";
    const groupSelect = el("select", "booking-input");
    groupSelect.id = "booking-group";
    groupStep.append(groupLabel, groupSelect);

    const roomStep = step("Stateroom",
      "One stateroom for your group, at this voyage's nightly price for its kind of room.");
    const roomList = el("div", "booking-rooms");
    roomList.setAttribute("role", "radiogroup");
    roomList.setAttribute("aria-label", "Stateroom");
    roomStep.append(roomList);

    const packageStep = step("Packages (optional)",
      "Chosen for each traveler. Per-night packages are charged for every night.");
    const travelers = el("div", "booking-travelers");
    packageStep.append(travelers);

    body.append(alert, groupStep, roomStep, packageStep);

    const footer = el("footer", "booking-footer");
    const summary = el("div", "booking-summary");
    summary.setAttribute("aria-live", "polite");
    const actions = el("div", "booking-actions");
    const cancel = el("button", "button button-outline-dark", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", () => dialog.close());
    const submit = el("button", "button button-primary", "Book");
    submit.type = "button";
    submit.addEventListener("click", submitBooking);
    actions.append(cancel, submit);
    footer.append(summary, actions);

    const success = el("div", "booking-success");
    success.hidden = true;

    dialog.append(header, body, footer, success);
    document.body.append(dialog);

    parts = {
      eyebrow, title, subtitle, body, footer, alert, groupStep, groupSelect,
      roomStep, roomList, packageStep, travelers, summary, submit, success,
    };
    groupSelect.addEventListener("change", () => loadGroup(groupSelect.value));
  }

  // --- filling it in ---------------------------------------------------------------

  function showError(message) {
    parts.alert.textContent = message;
    parts.alert.hidden = !message;
    if (message) parts.alert.scrollIntoView({ block: "nearest" });
  }

  function numberSteps() {
    let n = 0;
    for (const section of [parts.groupStep, parts.roomStep, parts.packageStep]) {
      if (!section.hidden) section.querySelector(".booking-step-number").textContent = String(++n);
    }
  }

  function setStepsEnabled(enabled) {
    for (const section of [parts.roomStep, parts.packageStep]) {
      section.disabled = !enabled;
      section.classList.toggle("is-waiting", !enabled);
    }
  }

  function renderGroups(groups) {
    const select = parts.groupSelect;
    select.replaceChildren(el("option", "", "Choose a group…"));
    select.firstChild.value = "";
    for (const group of groups) {
      const option = el("option", "", `Group ${group.group_id} · ${group.members}`);
      option.value = group.group_id;
      select.append(option);
    }
  }

  function renderRooms(rooms) {
    const list = parts.roomList;
    list.replaceChildren();
    if (rooms.length === 0) {
      list.append(el("p", "booking-empty", "Every stateroom on this voyage is booked."));
      return;
    }
    for (const room of rooms) {
      const card = el("label", "booking-room");
      const radio = el("input");
      radio.type = "radio";
      radio.name = "booking-room";
      radio.value = room.stateroom_id;
      radio.addEventListener("change", () => { state.room = room; refresh(); });
      const text = el("span", "booking-room-text");
      text.append(
        el("strong", "", room.type_name),
        el("span", "booking-room-meta",
          `Room ${room.stateroom_id} · ${room.ship_part} · ${room.beds} bed${room.beds === 1 ? "" : "s"}` +
          ` · ${room.bathrooms} bath · ${room.size} sq ft${room.balconies ? " · balcony" : ""}`),
      );
      const price = el("span", "booking-room-price");
      price.append(el("strong", "", money(toCents(room.price_per_night))), el("span", "", "per night"));
      card.append(radio, text, price);
      list.append(card);
    }
  }

  function renderTravelers(travelers, packages) {
    const box = parts.travelers;
    box.replaceChildren();
    for (const traveler of travelers) {
      const details = el("details", "booking-traveler");
      const summary = el("summary");
      const name = el("span", "booking-traveler-name", `${traveler.first_name} ${traveler.last_name}`);
      const count = el("span", "booking-traveler-count", "No packages");
      summary.append(name, count);
      const grid = el("div", "booking-packages");
      for (const pkg of packages) {
        const option = el("label", "booking-package");
        const checkbox = el("input");
        checkbox.type = "checkbox";
        checkbox.dataset.customer = traveler.customer_id;
        checkbox.dataset.package = pkg.package_id;
        checkbox.dataset.rate = pkg.rate;
        checkbox.dataset.type = pkg.rate_type;
        checkbox.addEventListener("change", () => {
          const n = grid.querySelectorAll("input:checked").length;
          count.textContent = n === 0 ? "No packages" : `${n} package${n === 1 ? "" : "s"}`;
          count.classList.toggle("has-packages", n > 0);
          refresh();
        });
        option.append(
          checkbox,
          el("span", "booking-package-name", pkg.name),
          el("span", "booking-package-price",
            `${money(toCents(pkg.rate))} ${pkg.rate_type === "N" ? "/ night" : "/ trip"}`),
        );
        grid.append(option);
      }
      details.append(summary, grid);
      box.append(details);
    }
    if (travelers.length > 0) box.firstChild.open = true;
  }

  // The running total and the Book button. Runs after every change.
  function refresh() {
    const nights = state.nights ?? 0;
    const roomCents = state.room ? toCents(state.room.price_per_night) * nights : 0;
    let packageCents = 0;
    let packageCount = 0;
    for (const box of parts.travelers.querySelectorAll("input:checked")) {
      const rate = toCents(box.dataset.rate);
      packageCents += box.dataset.type === "N" ? rate * nights : rate;
      packageCount += 1;
    }

    parts.summary.replaceChildren();
    const lines = el("div", "booking-summary-lines");
    lines.append(
      el("span", "", state.room
        ? `Stateroom ${money(toCents(state.room.price_per_night))} × ${nights} nights = ${money(roomCents)}`
        : `Stateroom: choose one (${nights} nights)`),
      el("span", "", `Packages (${packageCount}) ${money(packageCents)}`),
    );
    const total = el("div", "booking-total");
    total.append(el("span", "", "Total due"), el("strong", "", state.room ? money(roomCents + packageCents) : "—"));
    parts.summary.append(lines, total);

    const missing = state.mode === "admin" && !state.groupId ? "Choose a group"
      : !state.room ? "Choose a stateroom" : "";
    parts.submit.disabled = Boolean(missing) || state.saving;
    parts.submit.textContent = state.saving ? "Booking…"
      : missing || (state.mode === "admin" ? "Book for this group" : "Book this voyage");
  }

  // --- talking to the API ------------------------------------------------------------

  function optionsUrl(groupId) {
    const query = groupId ? `?group_id=${encodeURIComponent(groupId)}` : "";
    return `/book_trip/${encodeURIComponent(state.trip.TRIP_ID)}/options${query}`;
  }

  function showOptions(options) {
    state.nights = options.nights;
    renderRooms(options.rooms);
    renderTravelers(options.travelers, options.packages);
    setStepsEnabled(true);
  }

  async function loadGroup(groupId) {
    showError("");
    state.groupId = groupId ? Number(groupId) : null;
    state.room = null;
    if (!state.groupId) {
      setStepsEnabled(false);
      parts.travelers.replaceChildren();
      refresh();
      return;
    }
    parts.groupSelect.disabled = true;
    try {
      showOptions(await requestJson(optionsUrl(state.groupId)));
    } catch (error) {
      showError(`Couldn't load this group: ${error.message}`);
      setStepsEnabled(false);
    } finally {
      parts.groupSelect.disabled = false;
      refresh();
    }
  }

  // After someone else took the chosen room: show the current free rooms.
  async function reloadRooms() {
    try {
      const options = await requestJson(optionsUrl(state.mode === "admin" ? state.groupId : null));
      state.room = null;
      renderRooms(options.rooms);
    } catch (error) {
      // keep the current list; the error message still explains
    }
  }

  async function submitBooking() {
    refresh();
    if (parts.submit.disabled) return;
    state.saving = true;
    refresh();
    showError("");

    const packages = [...parts.travelers.querySelectorAll("input:checked")].map((box) => ({
      customer_id: Number(box.dataset.customer),
      package_id: Number(box.dataset.package),
    }));
    const body = { trip_id: state.trip.TRIP_ID, stateroom_id: Number(state.room.stateroom_id), packages };
    if (state.mode === "admin") body.group_id = state.groupId;
    try {
      const result = await requestJson("/book_trip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      showSuccess(result, packages.length);
    } catch (error) {
      if (/booked/i.test(error.message)) await reloadRooms();
      showError(`Couldn't book: ${error.message}`);
    } finally {
      state.saving = false;
      refresh();
    }
  }

  function showSuccess(result, packageCount) {
    const box = parts.success;
    box.replaceChildren();
    const icon = el("div", "booking-success-icon", "✓");
    icon.setAttribute("aria-hidden", "true");
    const heading = el("h3", "", state.mode === "admin"
      ? `Booking ${result.booking_id} confirmed`
      : `You're going to sea. Booking ${result.booking_id} is confirmed.`);
    const who = state.mode === "admin"
      ? parts.groupSelect.selectedOptions[0]?.textContent ?? `Group ${state.groupId}`
      : "For your travel group";
    const line = el("p", "booking-step-hint",
      `${who} · ${state.room.type_name}, room ${state.room.stateroom_id}` +
      (packageCount ? ` · ${packageCount} package${packageCount === 1 ? "" : "s"}` : ""));

    const table = el("dl", "booking-receipt");
    for (const [label, value] of [
      ["Stateroom", result.stateroom_charge],
      ["Packages", result.package_charge],
      ["Total due", result.total_due],
    ]) {
      table.append(el("dt", "", label), el("dd", "", money(toCents(value))));
    }
    const next = el("p", "booking-step-hint", state.mode === "admin"
      ? "No payment was taken. The customer sees this booking on My Bookings and pays there."
      : "No payment has been taken. Pay all or part of it whenever you like on My Bookings.");

    const actions = el("div", "booking-actions");
    if (state.mode === "admin") {
      const another = el("button", "button button-outline-dark", "Book another room");
      another.type = "button";
      another.addEventListener("click", () => {
        box.hidden = true;
        parts.body.hidden = false;
        parts.footer.hidden = false;
        loadGroup(state.groupId);
      });
      actions.append(another);
    }
    const view = el("a", "button button-light-dark",
      state.mode === "admin" ? "View all bookings" : "Go to My Bookings");
    view.href = "/my-bookings";
    const done = el("button", "button button-primary", "Done");
    done.type = "button";
    done.addEventListener("click", () => dialog.close());
    actions.append(view, done);

    box.append(icon, heading, line, table, next, actions);
    parts.body.hidden = true;
    parts.footer.hidden = true;
    box.hidden = false;
    done.focus();
  }

  // --- entry point -------------------------------------------------------------------

  window.openTripBooking = async (trip, shipName, { mode = "admin" } = {}) => {
    if (!dialog) build();
    const nights = Math.round(
      (new Date(`${String(trip.END_DATE).slice(0, 10)}T00:00:00`) -
       new Date(`${String(trip.START_DATE).slice(0, 10)}T00:00:00`)) / 86400000);
    state = { trip, mode, groupId: null, room: null, nights, saving: false };

    parts.eyebrow.textContent = mode === "admin" ? "Book for a group" : "Book this voyage";
    parts.title.textContent = shipName;
    parts.subtitle.textContent =
      `${formatDate(trip.START_DATE)} – ${formatDate(trip.END_DATE)} · ${nights} nights · Trip ${trip.TRIP_ID}`;
    parts.success.hidden = true;
    parts.body.hidden = false;
    parts.footer.hidden = false;
    parts.groupStep.hidden = mode !== "admin";
    numberSteps();
    parts.roomList.replaceChildren(el("p", "booking-empty",
      mode === "admin" ? "Choose a group first." : "Loading staterooms…"));
    parts.travelers.replaceChildren();
    setStepsEnabled(false);
    showError("");
    refresh();
    dialog.showModal();

    try {
      if (mode === "admin") {
        parts.groupSelect.replaceChildren(el("option", "", "Loading groups…"));
        parts.groupSelect.focus();
        const options = await requestJson(optionsUrl(null));
        state.nights = options.nights;
        renderGroups(options.groups);
      } else {
        const options = await requestJson(optionsUrl(null));
        showOptions(options);
        parts.roomList.querySelector("input")?.focus();
      }
    } catch (error) {
      showError(`Couldn't load booking options: ${error.message}`);
    }
    refresh();
  };
})();
