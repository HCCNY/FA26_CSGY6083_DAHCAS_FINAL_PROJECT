const form = document.querySelector("#search-form");
const nameInput = document.querySelector("#search-name");
const list = document.querySelector("#customer-list");
const count = document.querySelector("#customer-count");
const message = document.querySelector("#customer-message");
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

const dollars = (amount) =>
  Number(amount).toLocaleString(undefined, { style: "currency", currency: "USD" });

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Spell out exactly what deleting this customer will do, before the admin agrees.
function confirmText(c) {
  const who = `${c.first_name} ${c.last_name}`;
  const lines = [`Delete ${who}?`, ""];
  lines.push(c.username ? `Their login "${c.username}" will be removed.` : "They have no login.");
  if (c.group_size === 1) {
    lines.push(
      c.group_bookings > 0
        ? `${who} is the only person in their travel group, so the group's ` +
          `${plural(c.group_bookings, "booking")} will be cancelled and its payments deleted ` +
          `(${dollars(c.group_paid)} paid, to refund separately).`
        : `${who} is the only person in their travel group, and the group has no bookings.`
    );
  } else {
    lines.push(
      `${who}'s travel group also includes ${c.other_travelers.join(", ")}, so the ` +
        `group's ${plural(c.group_bookings, "booking")} will stay. Only ${who}'s own ` +
        "package purchases are removed."
    );
  }
  return lines.join("\n");
}

const FIELDS = [
  ["first_name", "First name", "text"],
  ["last_name", "Last name", "text"],
  ["dob", "Date of birth", "date"],
  ["email", "Email", "email"],
  ["phone", "Phone", "tel"],
  ["street", "Street address", "text"],
  ["city", "City", "text"],
  ["state", "State (2 letters, optional)", "text"],
  ["zipcode", "Zip code (5 digits, optional)", "text"],
  ["country", "Country", "text"],
  ["nationality", "Nationality", "text"],
  ["gender", "Gender", "select"],
];

// "Edit" panel inside a customer card. The server checks every value (same rules as
// registration) and its message is shown here.
function toggleEditor(c, details, button) {
  const existing = details.querySelector(".customer-editor");
  if (existing) {
    existing.remove();
    button.setAttribute("aria-expanded", "false");
    return;
  }
  button.setAttribute("aria-expanded", "true");

  const form = document.createElement("form");
  form.className = "customer-editor";
  const inputs = {};
  const grid = document.createElement("div");
  grid.className = "customer-editor-grid";
  for (const [key, labelText, type] of FIELDS) {
    const label = document.createElement("label");
    label.className = "booking-label";
    label.textContent = labelText;
    let input;
    if (type === "select") {
      input = document.createElement("select");
      for (const [value, text] of [["", "Not given"], ["F", "F"], ["M", "M"], ["X", "X"]]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = text;
        input.append(option);
      }
    } else {
      input = document.createElement("input");
      input.type = type;
    }
    input.className = "booking-input";
    input.value = c[key] ?? "";
    input.required = !["state", "zipcode", "gender"].includes(key);
    label.append(input);
    grid.append(label);
    inputs[key] = input;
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
  cancel.addEventListener("click", () => toggleEditor(c, details, button));
  buttons.append(save, cancel);
  const status = document.createElement("p");
  status.className = "trip-message";
  status.setAttribute("role", "status");
  form.append(grid, buttons, status);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = "Saving...";
    const body = {};
    for (const [key] of FIELDS) body[key] = inputs[key].value;
    try {
      const result = await requestJson(`/api/admin/customers/${c.customer_id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      await search(currentPage);
      message.textContent = `${result.first_name} ${result.last_name}'s details were updated.`;
    } catch (error) {
      status.textContent = error.message;
      save.disabled = false;
    }
  });
  details.append(form);
  inputs.first_name.focus();
}

function render(data, searched) {
  list.replaceChildren();
  count.textContent = `${data.total} ${data.total === 1 ? "customer" : "customers"}`;
  currentPage = data.page;
  pager.hidden = data.pages <= 1;
  pageLabel.textContent = `Page ${data.page} of ${data.pages}`;
  prevPage.disabled = data.page <= 1;
  nextPage.disabled = data.page >= data.pages;

  if (data.customers.length === 0) {
    message.textContent = searched
      ? `No customers found for "${searched}".`
      : "There are no customers yet.";
    return;
  }
  message.textContent = "";

  for (const c of data.customers) {
    const item = document.createElement("article");
    item.className = "trip-item";

    const details = document.createElement("div");
    details.className = "trip-details";
    const title = document.createElement("h3");
    title.textContent = `${c.first_name} ${c.last_name}`;
    const contact = document.createElement("p");
    contact.textContent = `${c.email} · ${c.phone}`;
    const login = document.createElement("p");
    login.textContent = c.username ? `Login: ${c.username}` : "No login";
    const group = document.createElement("p");
    group.textContent =
      `Travel group ${c.group_id}: ${plural(c.group_size, "traveler")}, ` +
      plural(c.group_bookings, "booking");
    details.append(title, contact, login, group);

    const actions = document.createElement("div");
    actions.className = "trip-actions";
    const edit = document.createElement("button");
    edit.className = "button button-secondary";
    edit.type = "button";
    edit.textContent = "Edit customer";
    edit.setAttribute("aria-label", `Edit customer ${c.first_name} ${c.last_name}`);
    edit.setAttribute("aria-expanded", "false");
    edit.addEventListener("click", () => toggleEditor(c, details, edit));
    actions.append(edit);
    const remove = document.createElement("button");
    remove.className = "button button-danger";
    remove.type = "button";
    remove.textContent = "Delete customer";
    remove.setAttribute("aria-label", `Delete customer ${c.first_name} ${c.last_name}`);
    remove.addEventListener("click", async () => {
      if (!window.confirm(confirmText(c))) return;
      remove.disabled = true;
      try {
        const result = await requestJson(`/api/admin/customers/${c.customer_id}`, {
          method: "DELETE",
        });
        await search(currentPage);
        const parts = [`${c.first_name} ${c.last_name} deleted.`];
        if (result.bookings_cancelled > 0) {
          parts.push(`${plural(result.bookings_cancelled, "booking")} cancelled.`);
        }
        if (Number(result.refund_due) > 0) {
          parts.push(`Refund due: ${dollars(result.refund_due)}.`);
        }
        message.textContent = parts.join(" ");
      } catch (error) {
        message.textContent = `Couldn't delete customer: ${error.message}`;
        remove.disabled = false;
      }
    });
    actions.append(remove);

    item.append(details, actions);
    list.append(item);
  }
}

async function search(page = 1) {
  const name = nameInput.value.trim();
  const params = new URLSearchParams({ name, page });
  try {
    render(await requestJson(`/api/admin/customers?${params}`), name);
  } catch (error) {
    list.replaceChildren();
    count.textContent = "";
    pager.hidden = true;
    message.textContent = `Couldn't load customers: ${error.message}`;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  search(1);
});
prevPage.addEventListener("click", () => search(currentPage - 1));
nextPage.addEventListener("click", () => search(currentPage + 1));

search(1);
