const portForm = document.querySelector("#port-form");
const fields = {
  port_name: document.querySelector("#port-name"),
  street: document.querySelector("#port-street"),
  city: document.querySelector("#port-city"),
  state: document.querySelector("#port-state"),
  zipcode: document.querySelector("#port-zip"),
  country: document.querySelector("#port-country"),
  nearest_airport: document.querySelector("#port-airport"),
  parking_capacity: document.querySelector("#port-parking"),
};
const formMessage = document.querySelector("#form-message");
const list = document.querySelector("#port-list");
const count = document.querySelector("#port-count");
const message = document.querySelector("#port-message");
const portSort = document.querySelector("#port-sort");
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
    // Validation errors come back as a list; show which field was wrong.
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join(". ")
      : data.detail;
    throw new Error(typeof detail === "string" ? detail : `HTTP ${response.status}`);
  }
  return data;
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function render(data) {
  list.replaceChildren();
  count.textContent = plural(data.total, "port");
  currentPage = data.page;
  pager.hidden = data.pages <= 1;
  pageLabel.textContent = `Page ${data.page} of ${data.pages}`;
  prevPage.disabled = data.page <= 1;
  nextPage.disabled = data.page >= data.pages;
  message.textContent = data.ports.length === 0 ? "There are no ports yet." : "";

  for (const p of data.ports) {
    const item = document.createElement("article");
    item.className = "trip-item";

    const details = document.createElement("div");
    details.className = "trip-details";
    const title = document.createElement("h3");
    title.textContent = p.port_name;
    const place = document.createElement("p");
    const region = [p.city, p.state].filter(Boolean).join(", ");
    place.textContent = `${p.street}, ${region}${p.zipcode ? " " + p.zipcode : ""}, ${p.country}`;
    const extra = document.createElement("p");
    extra.textContent =
      `Nearest airport: ${p.nearest_airport} · ` +
      (p.parking_capacity === null ? "Parking not listed" : `${p.parking_capacity} parking spaces`) +
      ` · Used by ${plural(p.stops, "trip stop")}`;
    details.append(title, place, extra);

    const actions = document.createElement("div");
    actions.className = "trip-actions";
    const remove = document.createElement("button");
    remove.className = "button button-danger";
    remove.type = "button";
    remove.textContent = "Delete port";
    remove.setAttribute("aria-label", `Delete port ${p.port_name}`);
    if (p.stops > 0) {
      remove.disabled = true;
      remove.title = "Remove this port from its trip stops first";
    }
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Delete ${p.port_name}?`)) return;
      remove.disabled = true;
      try {
        await requestJson(`/delete_port/${p.port_id}`, { method: "DELETE" });
        await load();
        message.textContent = `${p.port_name} deleted.`;
      } catch (error) {
        message.textContent = `Couldn't delete port: ${error.message}`;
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
    const params = new URLSearchParams({ sort: portSort.value, page });
    render(await requestJson(`/api/admin/ports?${params}`));
  } catch (error) {
    list.replaceChildren();
    count.textContent = "";
    pager.hidden = true;
    message.textContent = `Couldn't load ports: ${error.message}`;
  }
}

portForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = portForm.querySelector("button[type=submit]");
  button.disabled = true;
  formMessage.textContent = "Adding...";
  const body = {};
  for (const [key, input] of Object.entries(fields)) {
    const value = input.value.trim();
    if (key === "parking_capacity") body[key] = value === "" ? null : Number(value);
    else if (key === "state" || key === "zipcode") body[key] = value === "" ? null : value;
    else body[key] = value;
  }
  try {
    await requestJson("/create_port", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    portForm.reset();
    await load();
    formMessage.textContent = `${body.port_name} added. You can now use it as a trip stop.`;
  } catch (error) {
    formMessage.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

portSort.addEventListener("change", () => load(1));
prevPage.addEventListener("click", () => load(currentPage - 1));
nextPage.addEventListener("click", () => load(currentPage + 1));

load(1);
