const byId = id => document.getElementById(id);
const search = byId("search");
const watch = byId("watch");
const all = byId("all");
const refresh = byId("refresh");
const rows = byId("rows");
const error = byId("error");
const modeLabel = byId("mode");
const attribution = byId("attribution");
const MAX_ROWS = 100;
const gp = side => side.gp === null ? "Unavailable" : side.gp.toLocaleString("en-US") + " GP";
const utc = seconds => new Date(seconds * 1000).toISOString().replace("T", " ").replace(".000Z", " UTC");

function formatAge(seconds) {
  if (seconds < 60) return seconds + "s";
  if (seconds < 3600) return Math.floor(seconds / 60) + "m " + seconds % 60 + "s";
  const hours = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  return hours + "h " + mins + "m";
}

let items = [], pins = [], selectedId = null, onlyPinned = false, saving = false, refreshing = false;
let mode = "offline", lastError = null, hasLoaded = false;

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

function updateStatus(data) {
  mode = data.mode || "offline";
  lastError = data.last_error || null;
  if (mode === "offline") {
    modeLabel.textContent = "Offline · Simulated prices";
    refresh.hidden = true;
    byId("clock").textContent = "Simulation time " + utc(data.now) + " · Last collection " +
      utc(data.collected) + " · Stale after " + data.threshold / 60 + " minutes";
    attribution.replaceChildren();
    return;
  }
  refresh.hidden = false;
  if (data.collected === null) {
    modeLabel.textContent = lastError ? "Offline · No cached prices" : "Live · Waiting for first sync";
    byId("clock").textContent = "No successful sync yet · Stale after " + data.threshold / 60 + " minutes";
  } else {
    const syncAge = Math.max(0, data.now - data.collected);
    modeLabel.textContent = lastError ? "Cached · Refresh failed" : "Live · OSRS Wiki";
    byId("clock").textContent = "Last successful sync " + utc(data.collected) + " (" +
      formatAge(syncAge) + " ago) · Stale after " + data.threshold / 60 + " minutes";
  }
  const link = element("a", "OSRS Wiki Real-time Prices");
  link.href = "https://prices.runescape.wiki/";
  link.target = "_blank";
  link.rel = "noreferrer noopener";
  attribution.replaceChildren("Prices from ", link, " · Fan-made tool, not affiliated with Jagex Ltd.");
  if (lastError) {
    error.textContent = "Refresh failed: " + lastError + (data.collected === null ? "" : " Showing cached prices.");
  } else if (error.textContent.startsWith("Refresh failed:")) {
    error.textContent = "";
  }
}

function select(item) {
  selectedId = item ? item.id : null;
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
    quotes.append(element("span", side.status + (age === null ? "" : " · " + formatAge(age) + " ago"), side.status));
    if (age !== null) quotes.append(element("small", utc(side.traded)));
  }
}

async function toggle(item, star) {
  if (saving) return;
  saving = true;
  try {
    pins = await request("/pins/" + item.id, pins.includes(item.id) ? "DELETE" : "PUT");
    if (!error.textContent.startsWith("Refresh failed:")) error.textContent = "";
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
    (!query || String(item.id) === query || item.name.toLowerCase().includes(query)));
  if (query && /^\d+$/.test(query)) {
    matches.sort((a, b) => (String(a.id) === query ? -1 : String(b.id) === query ? 1 : 0));
  }
  const visible = matches.slice(0, MAX_ROWS);
  rows.replaceChildren();
  for (const item of visible) {
    const row = element("div", "", "row");
    row.dataset.id = item.id;
    const pinned = pins.includes(item.id);
    const star = element("button", pinned ? "★" : "☆", "star");
    star.setAttribute("aria-label", (pinned ? "Unpin " : "Pin ") + item.name);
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
  const suffix = matches.length > visible.length ?
    " (showing " + visible.length + " — filter to narrow)" : "";
  byId("count").textContent = matches.length.toLocaleString("en-US") +
    (matches.length === 1 ? " item" : " items") + suffix;
  byId("empty").hidden = !!matches.length;
  if (!matches.length) {
    if (mode === "live" && !items.length) {
      byId("empty").textContent = lastError ?
        "No cached prices yet. Check your connection and click Refresh." :
        "Loading live prices from OSRS Wiki. Click Refresh to retry.";
    } else if (onlyPinned && !pins.length) {
      byId("empty").textContent = "No pins yet. Star an item in All items.";
    } else {
      byId("empty").textContent = "No results. Try another name or item ID.";
    }
  }
  const current = visible.find(item => item.id === selectedId) || visible[0] || null;
  select(current);
}

async function loadCatalogue() {
  const data = await request("/catalogue");
  items = data.items;
  updateStatus(data);
  render();
  hasLoaded = true;
}

async function triggerRefresh() {
  if (refreshing || mode === "offline") return;
  refreshing = true;
  refresh.disabled = true;
  refresh.textContent = "Refreshing…";
  try {
    await request("/refresh", "POST");
    await loadCatalogue();
  } catch {
    error.textContent = "Refresh failed: could not contact the local Market server.";
  } finally {
    refreshing = false;
    refresh.disabled = false;
    refresh.textContent = "Refresh";
  }
}

async function start() {
  await loadCatalogue();
  try {
    pins = await request("/pins");
  } catch {
    error.textContent = "Watchlist unavailable. Check local storage permissions and reload.";
    watch.disabled = true;
  }
  search.oninput = render;
  refresh.onclick = triggerRefresh;
  for (const button of [all, watch]) {
    button.onclick = () => {
      onlyPinned = button === watch;
      watch.setAttribute("aria-pressed", onlyPinned);
      all.setAttribute("aria-pressed", !onlyPinned);
      render();
    };
  }
  render();
  if (mode === "live") {
    setInterval(() => {
      if (!refreshing && hasLoaded) loadCatalogue().catch(() => {});
    }, 30000);
  }
}
start().catch(() => { byId("count").textContent = "Catalogue unavailable. Reload to retry."; });
