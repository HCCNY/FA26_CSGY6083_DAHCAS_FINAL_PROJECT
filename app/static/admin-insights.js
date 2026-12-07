const SVG_NS = "http://www.w3.org/2000/svg";
const monthFilter = document.querySelector("#month-filter");
const yearFilter = document.querySelector("#year-filter");
const shipYearFilter = document.querySelector("#ship-year-filter");
const message = document.querySelector("#insights-message");
const shipBox = document.querySelector("#chart-ship");
const revenueBox = document.querySelector("#chart-revenue");
const monthBox = document.querySelector("#chart-month");

// Bar colors: light at the start of the bar, deeper at the end.
const GOLD = ["#ecd49e", "#b8975a"];
const SEA = ["#9ccbff", "#4a86d6"];
const GREEN = ["#9aeacb", "#3aa883"];

let gradientCount = 0;

async function requestJson(url) {
  const response = await fetch(url);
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
  Number(amount).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// "January", for a month of the year given as "01" to "12".
function monthOfYearName(mm) {
  return new Date(2000, Number(mm) - 1, 1).toLocaleString(undefined, { month: "long" });
}

function monthName(key, long) {
  const [year, month] = key.split("-").map(Number);
  return new Date(year, month - 1, 1).toLocaleString(undefined, {
    month: long ? "long" : "short",
    year: long ? "numeric" : "2-digit",
  });
}

function svgEl(name, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = text;
  return node;
}

function makeSvg(box, width, height, label) {
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": label,
    class: "chart-svg",
  });
  box.replaceChildren(svg);
  return svg;
}

// A color gradient the bars can use. `horizontal` runs left to right, else top to bottom.
function addGradient(svg, [from, to], horizontal) {
  gradientCount += 1;
  const id = `chart-gradient-${gradientCount}`;
  const gradient = svgEl("linearGradient", {
    id,
    x1: 0,
    y1: 0,
    x2: horizontal ? 1 : 0,
    y2: horizontal ? 0 : 1,
  });
  gradient.append(svgEl("stop", { offset: "0%", "stop-color": from }));
  gradient.append(svgEl("stop", { offset: "100%", "stop-color": to }));
  const defs = svgEl("defs");
  defs.append(gradient);
  svg.append(defs);
  return `url(#${id})`;
}

function empty(box, text) {
  const p = document.createElement("p");
  p.className = "chart-empty";
  p.textContent = text;
  box.replaceChildren(p);
}

// One horizontal bar per row: the label on the left, the value after the bar.
function drawHorizontalBars(box, rows, { colors, formatValue, describe, emptyText }) {
  if (rows.length === 0) return empty(box, emptyText);
  const rowHeight = 34;
  const labelWidth = 132;
  const valueRoom = 70;
  const width = 560;
  const top = 6;
  const height = top + rows.length * rowHeight + 6;
  const max = Math.max(...rows.map((r) => r.value)) || 1;
  const barMax = width - labelWidth - 14 - valueRoom;
  const svg = makeSvg(box, width, height, describe(rows));
  const fill = addGradient(svg, colors, true);

  svg.append(svgEl("line", { x1: labelWidth + 6, y1: top, x2: labelWidth + 6, y2: height - 6, class: "chart-axis" }));
  rows.forEach((row, i) => {
    const y = top + i * rowHeight;
    const barWidth = Math.max(4, (row.value / max) * barMax);
    const group = svgEl("g");
    group.append(svgEl("title", {}, `${row.label}: ${formatValue(row.value)}`));
    group.append(svgEl("text", { x: labelWidth, y: y + 21, "text-anchor": "end", class: "chart-label" }, row.label));
    group.append(
      svgEl("rect", {
        x: labelWidth + 6,
        y: y + 7,
        width: barWidth,
        height: 20,
        rx: 10,
        fill,
        class: "chart-bar chart-bar-h",
      })
    );
    group.append(svgEl("text", { x: labelWidth + 6 + barWidth + 10, y: y + 21, class: "chart-value" }, formatValue(row.value)));
    svg.append(group);
  });
}

// One vertical column per month, with a few dashed gridlines.
function drawColumns(box, rows, { describe, emptyText }) {
  if (rows.length === 0 || rows.every((r) => r.value === 0)) return empty(box, emptyText);
  const width = 1040;
  const height = 320;
  const left = 40;
  const bottom = 46;
  const top = 26;
  const plotWidth = width - left - 12;
  const plotHeight = height - top - bottom;
  const peak = Math.max(...rows.map((r) => r.value));
  const max = Math.max(4, Math.ceil(peak / 2) * 2);
  const svg = makeSvg(box, width, height, describe(rows));
  const fill = addGradient(svg, GOLD, false);

  for (const tick of [0, max / 2, max]) {
    const y = top + plotHeight - (tick / max) * plotHeight;
    svg.append(svgEl("line", { x1: left, y1: y, x2: width - 12, y2: y, class: tick === 0 ? "chart-axis" : "chart-grid" }));
    svg.append(svgEl("text", { x: left - 10, y: y + 4, "text-anchor": "end", class: "chart-tick" }, tick));
  }
  const slot = plotWidth / rows.length;
  const barWidth = Math.min(54, slot * 0.6);
  rows.forEach((row, i) => {
    const x = left + i * slot + (slot - barWidth) / 2;
    const barHeight = (row.value / max) * plotHeight;
    const y = top + plotHeight - barHeight;
    const group = svgEl("g");
    group.append(svgEl("title", {}, `${monthName(row.key, true)}: ${plural(row.value, "booking")}`));
    if (row.value > 0) {
      group.append(svgEl("rect", { x, y, width: barWidth, height: barHeight, rx: 8, fill, class: "chart-bar chart-bar-v" }));
      group.append(svgEl("text", { x: x + barWidth / 2, y: y - 8, "text-anchor": "middle", class: "chart-value" }, row.value));
    }
    group.append(
      svgEl("text", { x: x + barWidth / 2, y: top + plotHeight + 22, "text-anchor": "middle", class: "chart-tick" }, monthName(row.key, false))
    );
    svg.append(group);
  });
}

// Bookings per month: follows the Year filter only.
function renderMonths(data) {
  const months = data.bookings_per_month.map((r) => ({ key: r.month, value: r.bookings }));
  const monthTotal = months.reduce((sum, r) => sum + r.value, 0);
  document.querySelector("#chart-month-summary").textContent = monthTotal
    ? data.year
      ? `${plural(monthTotal, "booking")} in ${data.year}`
      : plural(monthTotal, "booking")
    : "";
  drawColumns(monthBox, months, {
    describe: (rows) => "Bookings per month: " + rows.map((r) => `${monthName(r.key, true)} ${r.value}`).join(", "),
    emptyText: data.year ? `No bookings in ${data.year}.` : "There are no bookings yet.",
  });
}

// The two per-ship charts follow the By ship Year and Month filters only.
function renderShips(data) {
  let scope = "across all time";
  if (data.ship_month && data.ship_year) scope = `in ${monthOfYearName(data.ship_month)} ${data.ship_year}`;
  else if (data.ship_month) scope = `in ${monthOfYearName(data.ship_month)} of every year`;
  else if (data.ship_year) scope = `in ${data.ship_year}`;

  const ships = data.bookings_per_ship.map((r) => ({ label: r.ship, value: r.bookings }));
  const bookingTotal = ships.reduce((sum, r) => sum + r.value, 0);
  const revenue = data.revenue_per_ship.map((r) => ({ label: r.ship, value: Number(r.revenue) }));
  const revenueTotal = revenue.reduce((sum, r) => sum + r.value, 0);

  document.querySelector("#kpi-bookings").textContent = String(bookingTotal);
  document.querySelector("#kpi-revenue").textContent = dollars(revenueTotal);
  document.querySelector("#kpi-ships").textContent = String(ships.length);

  drawHorizontalBars(shipBox, ships, {
    colors: SEA,
    formatValue: (v) => String(v),
    describe: (rows) => `Bookings per ship ${scope}: ` + rows.map((r) => `${r.label} ${r.value}`).join(", "),
    emptyText: `No bookings ${scope}.`,
  });
  drawHorizontalBars(revenueBox, revenue, {
    colors: GREEN,
    formatValue: dollars,
    describe: (rows) => `Revenue per ship ${scope}: ` + rows.map((r) => `${r.label} ${dollars(r.value)}`).join(", "),
    emptyText: `No payments received ${scope}.`,
  });
}

let filtersLoaded = false;

async function load(which = "all") {
  const params = new URLSearchParams();
  if (shipYearFilter.value) params.set("ship_year", shipYearFilter.value);
  if (monthFilter.value) params.set("ship_month", monthFilter.value);
  if (yearFilter.value) params.set("year", yearFilter.value);
  message.textContent = "Loading...";
  try {
    const data = await requestJson(`/api/admin/insights?${params}`);
    if (!filtersLoaded) {
      const addOption = (select, value, text) => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = text;
        select.append(option);
      };
      for (let m = 1; m <= 12; m += 1) {
        const mm = String(m).padStart(2, "0");
        addOption(monthFilter, mm, monthOfYearName(mm));
      }
      for (const year of data.years) {
        addOption(yearFilter, year, year);
        addOption(shipYearFilter, year, year);
      }
      filtersLoaded = true;
    }
    if (which !== "ships") renderMonths(data);
    if (which !== "months") renderShips(data);
    message.textContent = "";
  } catch (error) {
    message.textContent = `Couldn't load the charts: ${error.message}`;
  }
}

monthFilter.addEventListener("change", () => load("ships"));
shipYearFilter.addEventListener("change", () => load("ships"));
yearFilter.addEventListener("change", () => load("months"));
load();
