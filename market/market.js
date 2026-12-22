const byId = id => document.getElementById(id);
const search = byId("search");
const watch = byId("watch");
const all = byId("all");
const rows = byId("rows");
const error = byId("error");
const gp = side => side.gp === null ? "Unavailable" : side.gp.toLocaleString("en-US") + " GP";
const utc = seconds => new Date(seconds * 1000).toISOString().replace("T", " ").replace(".000Z", " UTC");

let items = [], pins = [], selected, onlyPinned = false, saving = false;

async function request(path, method = "GET") {
  const response = await fetch(path, {method, cache: "no-store"});
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

function element(tag, text, className = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function select(item) {
  selected = item;
  byId("detail").hidden = !item;
  if (!item) return;
  for (const row of rows.children) {
    const active = row.dataset.id === String(item.id);
    row.classList.toggle("selected", active);
    row.querySelector(".pick").setAttribute("aria-current", active);
  }
  byId("number").textContent = "ITEM " + item.id;
  byId("name").textContent = item.name;
  const quotes = byId("quotes");
  quotes.replaceChildren();
  for (const key of ["high", "low"]) {
    const side = item[key];
    const line = element("div", key === "high" ? "High" : "Low", "line");
    line.append(element("b", gp(side)));
    quotes.append(line);
    if (side.gp === null) continue;
    const age = side.seconds;
    const elapsed = age < 60 ? age + "s" : Math.floor(age / 60) + "m " + age % 60 + "s";
    quotes.append(element("span", side.status + (age === null ? "" : " · " + elapsed + " ago"), side.status));
    if (age !== null) quotes.append(element("small", utc(side.traded)));
  }
}

async function toggle(item, star) {
  if (saving) return;
  saving = true;
  try {
    pins = await request("/pins/" + item.id, pins.includes(item.id) ? "DELETE" : "PUT");
    error.textContent = "";
    const focused = document.activeElement;
    const index = [...rows.children].indexOf(focused.parentElement);
    const id = focused.parentElement?.dataset.id;
    const target = focused === star || focused.classList.contains("star") ? ".star" : ".pick";
    render();
    if (index >= 0) {
      const row = rows.querySelector('[data-id="' + id + '"]') ||
        rows.children[Math.min(index, rows.children.length - 1)];
      (row?.querySelector(target) || watch).focus();
    }
  } catch {
    error.textContent = "Could not confirm the watchlist change. Check storage and reload.";
  } finally {
    saving = false;
  }
}

function render() {
  const query = search.value.trim().toLowerCase();
  const matches = items.filter(item => (!onlyPinned || pins.includes(item.id)) &&
    (String(item.id) === query || item.name.toLowerCase().includes(query)));
  rows.replaceChildren();
  for (const item of matches) {
    const row = element("div", "", "row");
    row.dataset.id = item.id;
    const pinned = pins.includes(item.id);
    const star = element("button", pinned ? "★" : "☆", "star");
    star.setAttribute("aria-label", "Pin " + item.name);
    star.setAttribute("aria-pressed", pinned);
    star.disabled = watch.disabled;
    star.onclick = () => toggle(item, star);
    const pick = element("button", item.name, "pick");
    pick.append(element("small", "#" + item.id));
    pick.onclick = () => select(item);
    const price = element("b", gp(item.high));
    price.append(element("small", "High"));
    row.append(star, pick, price);
    rows.append(row);
  }
  byId("count").textContent = matches.length + (matches.length === 1 ? " item" : " items");
  byId("empty").hidden = !!matches.length;
  byId("empty").textContent = onlyPinned && !pins.length ?
    "No pins yet. Star an item in All items." : "No results. Try another name or item ID.";
  select(matches.includes(selected) ? selected : matches[0]);
}

async function start() {
  const data = await request("/catalogue");
  items = data.items;
  byId("clock").textContent = "Simulation time " + utc(data.now) + " · Last collection " +
    utc(data.collected) + " · Stale after " + data.threshold / 60 + " minutes";
  try {
    pins = await request("/pins");
  } catch {
    error.textContent = "Watchlist unavailable. Check local storage permissions and reload.";
    watch.disabled = true;
  }
  search.oninput = render;
  for (const button of [all, watch]) {
    button.onclick = () => {
      onlyPinned = button === watch;
      watch.setAttribute("aria-pressed", onlyPinned);
      all.setAttribute("aria-pressed", !onlyPinned);
      render();
    };
  }
  render();
}
start().catch(() => { byId("count").textContent = "Catalogue unavailable. Reload to retry."; });
