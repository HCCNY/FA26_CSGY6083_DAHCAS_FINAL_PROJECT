const shipForm = document.querySelector("#ship-form");
const nameInput = document.querySelector("#ship-name");
const floorsInput = document.querySelector("#ship-floors");
const roomCounts = document.querySelector("#room-counts");
const formMessage = document.querySelector("#form-message");
const list = document.querySelector("#ship-list");
const count = document.querySelector("#ship-count");
const message = document.querySelector("#ship-message");

const shipSort = document.querySelector("#ship-sort");
const pager = document.querySelector("#pager");
const prevPage = document.querySelector("#prev-page");
const nextPage = document.querySelector("#next-page");
const pageLabel = document.querySelector("#page-label");

let roomInputs = [];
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

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function buildRoomInputs(types) {
  roomCounts.replaceChildren();
  roomInputs = [];
  for (const t of types) {
    const label = document.createElement("label");
    label.className = "booking-label";
    label.textContent = `${t.name} (${t.size} sq ft, ${plural(t.beds, "bed")})`;
    const input = document.createElement("input");
    input.className = "booking-input";
    input.type = "number";
    input.min = "0";
    input.max = "500";
    input.value = "0";
    label.append(input);
    roomCounts.append(label);
    roomInputs.push({ id: t.sr_type_id, input });
  }
}

function render(data) {
  list.replaceChildren();
  count.textContent = plural(data.total, "ship");
  currentPage = data.page;
  pager.hidden = data.pages <= 1;
  pageLabel.textContent = `Page ${data.page} of ${data.pages}`;
  prevPage.disabled = data.page <= 1;
  nextPage.disabled = data.page >= data.pages;
  message.textContent = data.ships.length === 0 ? "There are no ships yet." : "";

  for (const s of data.ships) {
    const item = document.createElement("article");
    item.className = "trip-item";

    const details = document.createElement("div");
    details.className = "trip-details";
    const title = document.createElement("h3");
    title.textContent = s.ship_name;
    const summary = document.createElement("p");
    summary.textContent = `${plural(s.floors, "floor")} · ${plural(s.rooms, "room")} · ${plural(s.trips, "trip")}`;
    const types = document.createElement("p");
    types.textContent = s.room_types.length
      ? s.room_types.map((r) => `${r.count} × ${r.type}`).join(", ")
      : "No rooms yet, so it can't be booked.";
    details.append(title, summary, types);

    const actions = document.createElement("div");
    actions.className = "trip-actions";
    const remove = document.createElement("button");
    remove.className = "button button-danger";
    remove.type = "button";
    remove.textContent = "Delete ship";
    remove.setAttribute("aria-label", `Delete ship ${s.ship_name}`);
    if (s.trips > 0) {
      remove.disabled = true;
      remove.title = "Delete this ship's trips first";
    }
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Delete ${s.ship_name}?\n\nIts ${plural(s.rooms, "room")} are removed too.`)) return;
      remove.disabled = true;
      try {
        await requestJson(`/api/admin/ships/${s.ship_id}`, { method: "DELETE" });
        await load();
        message.textContent = `${s.ship_name} deleted.`;
      } catch (error) {
        message.textContent = `Couldn't delete ship: ${error.message}`;
        remove.disabled = false;
      }
    });
    actions.append(remove);

    item.append(details, actions);
    list.append(item);
  }
}

async function load(page = currentPage) {
  try {
    const params = new URLSearchParams({ sort: shipSort.value, page });
    const data = await requestJson(`/api/admin/ships?${params}`);
    if (roomInputs.length === 0) buildRoomInputs(data.room_types);
    render(data);
  } catch (error) {
    list.replaceChildren();
    count.textContent = "";
    pager.hidden = true;
    message.textContent = `Couldn't load ships: ${error.message}`;
  }
}

shipForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = shipForm.querySelector("button[type=submit]");
  button.disabled = true;
  formMessage.textContent = "Adding...";
  try {
    const result = await requestJson("/api/admin/ships", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ship_name: nameInput.value,
        no_of_floors: Number(floorsInput.value),
        rooms: roomInputs.map((r) => ({ sr_type_id: r.id, count: Number(r.input.value) || 0 })),
      }),
    });
    shipForm.reset();
    await load();
    formMessage.textContent =
      `${result.ship_name} added with ${plural(result.rooms, "room")}. ` +
      "You can now create trips on it.";
  } catch (error) {
    formMessage.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

shipSort.addEventListener("change", () => load(1));
prevPage.addEventListener("click", () => load(currentPage - 1));
nextPage.addEventListener("click", () => load(currentPage + 1));

load(1);
