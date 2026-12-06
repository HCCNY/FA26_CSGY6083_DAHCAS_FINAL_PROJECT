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
