const byId = id => document.getElementById(id);
const search = byId("search");
const watch = byId("watch");
const all = byId("all");
const viewActivity = byId("view-activity");
const viewMargins = byId("view-margins");
const refresh = byId("refresh");
const rows = byId("rows");
const error = byId("error");
const modeLabel = byId("mode");
const attribution = byId("attribution");
const chartSvg = byId("chart");
const historyMeta = byId("history-meta");
const historyError = byId("history-error");
const rangeStart = byId("range-start");
const rangeEnd = byId("range-end");
const pager = byId("pager");
const perPageSelect = byId("per-page");
const prevPage = byId("prev-page");
const nextPage = byId("next-page");
const pageInfo = byId("page-info");
const alertForm = byId("alert-form");
const alertSide = byId("alert-side");
const alertDir = byId("alert-dir");
const alertGp = byId("alert-gp");
const alertList = byId("alert-list");
const eventList = byId("event-list");
const eventForm = byId("event-form");
const eventTitle = byId("event-title");
const eventUrl = byId("event-url");
const eventStage = byId("event-stage");
const eventDate = byId("event-date");
const eventDetails = byId("event-details");
const OFFICIAL_EVENT_HOSTS = new Set([
  "oldschool.runescape.com",
  "secure.runescape.com",
  "oldschool.runescape.wiki",
]);
const SVG_NS = "http://www.w3.org/2000/svg";
const SORT_COLUMNS = {
  name: {label: "Item", text: true, value: item => item.name},
  high: {label: "High · GP", value: item => item.high.gp},
  low: {label: "Low · GP", value: item => item.low.gp},
  volume: {label: "24h Vol", value: item => item.daily ? item.daily.volume : null},
  change: {label: "vs 24h Avg", value: item => item.daily ? item.daily.change_pct : null},
  margin: {label: "Margin · GP", value: item => item.metrics ? item.metrics.margin : null},
  roi: {label: "ROI %", value: item => item.metrics ? item.metrics.roi_pct : null},
};
const gp = side => side.gp === null ? "Unavailable" : side.gp.toLocaleString("en-US") + " GP";
const gpShort = value => value === null || value === undefined ? "—" : value.toLocaleString("en-US");
const gpSigned = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + value.toLocaleString("en-US");
const pctShort = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + value.toFixed(1) + "%";
const signClass = value => value === null || value === undefined ? "" : value > 0 ? "pos" : value < 0 ? "neg" : "";
const DAILY_STALE_AFTER = 3600;
const clearActionError = () => {
  if (!error.textContent.startsWith("Refresh failed:") && !error.textContent.startsWith("24h metrics refresh failed:")) {
    error.textContent = "";
  }
};
const utc = seconds => new Date(seconds * 1000).toISOString().replace("T", " ").replace(".000Z", " UTC");
const utcShort = seconds => new Date(seconds * 1000).toISOString().slice(5, 16).replace("T", " ") + " UTC";

function formatAge(seconds) {
  if (seconds < 60) return seconds + "s";
  if (seconds < 3600) return Math.floor(seconds / 60) + "m " + seconds % 60 + "s";
  const hours = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  return hours + "h " + mins + "m";
}

let items = [], pins = [], alerts = [], alertsUnavailable = false, selectedId = null, onlyPinned = false, saving = false, refreshing = false;
let tableView = "activity"; // "activity" | "margins"
let mode = "offline", lastError = null, dailyCollected = null, dailyError = null, catalogueNow = null, hasLoaded = false;
let sortKey = null, sortDir = 0; // 0 = none, 1 = asc, -1 = desc
let interval = "1h", historyToken = 0, loadedHistoryKey = "";
let page = 1, pageSize = Number(perPageSelect.value) || 10;

async function request(path, method = "GET", body = null) {
  const opts = {method, cache: "no-store"};
  if (body !== null) {
    opts.headers = {"Content-Type": "application/json"};
    opts.body = JSON.stringify(body);
  }
  const response = await fetch(path, opts);
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

function element(tag, text, className = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function svgEl(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text !== null) node.textContent = text;
  return node;
}

function compareItems(a, b) {
  const col = sortKey ? SORT_COLUMNS[sortKey] : null;
  if (!col || !sortDir) return 0;
  const va = col.value(a);
  const vb = col.value(b);
  const aMissing = va === null || va === undefined;
  const bMissing = vb === null || vb === undefined;
  if (aMissing && bMissing) return a.id - b.id;
  if (aMissing) return 1;
  if (bMissing) return -1;
  const cmp = col.text ?
    va.localeCompare(vb, "en-US", {sensitivity: "base"}) :
    va - vb;
  return cmp !== 0 ? sortDir * cmp : a.id - b.id;
}

function updateSortButtons() {
  for (const [key, col] of Object.entries(SORT_COLUMNS)) {
    const button = byId("sort-" + key);
    if (!button) continue;
    const active = sortKey === key && sortDir !== 0;
    const arrow = !active ? "↕" : sortDir > 0 ? "↑" : "↓";
    button.textContent = col.label + " " + arrow;
    button.parentElement.setAttribute(
      "aria-sort",
      !active ? "none" : sortDir > 0 ? "ascending" : "descending"
    );
  }
}

function updateStatus(data) {
  mode = data.mode || "offline";
  lastError = data.last_error || null;
  dailyCollected = data.daily_collected ?? null;
  dailyError = data.daily_error || null;
  catalogueNow = data.now ?? null;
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
  } else if (dailyError) {
    const dailyAge = dailyCollected === null ? null : Math.max(0, data.now - dailyCollected);
    error.textContent = "24h metrics refresh failed: " + dailyError +
      (dailyAge === null ? "" : " Showing cached 24h data (" + formatAge(dailyAge) + " old).");
  } else if (
    error.textContent.startsWith("Refresh failed:") ||
    error.textContent.startsWith("24h metrics refresh failed:")
  ) {
    error.textContent = "";
  }
}

function isSafeOfficialUrl(raw) {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" && OFFICIAL_EVENT_HOSTS.has(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

function renderItemEvents(events) {
  eventList.replaceChildren();
  if (!events.length) {
    eventList.append(element("small", "No official events linked to this item."));
    return;
  }
  for (const ev of events) {
    const row = element("div", "", "event-row");
    const info = element("span", "");
    info.append(element("span", ev.stage, "badge"));
    info.append(" ");
    if (isSafeOfficialUrl(ev.source_url)) {
      const link = element("a", ev.title);
      link.href = ev.source_url;
      link.target = "_blank";
      link.rel = "noreferrer noopener";
      info.append(link);
    } else {
      info.append(element("span", ev.title));
    }
    info.append(element("small", utcShort(ev.published_at)));
    const actions = element("span", "", "actions");
    const unlink = element("button", "Unlink");
    unlink.type = "button";
    unlink.onclick = async () => {
      try {
        await request("/events/" + ev.id + "/items/" + selectedId, "DELETE");
        loadedHistoryKey = "";
        await loadHistory(selectedId);
      } catch {
        error.textContent = "Could not unlink event.";
      }
    };
    const del = element("button", "Delete");
    del.type = "button";
    del.onclick = async () => {
      try {
        await request("/events/" + ev.id, "DELETE");
        loadedHistoryKey = "";
        await loadHistory(selectedId);
      } catch {
        error.textContent = "Could not delete event.";
      }
    };
    actions.append(unlink, del);
    row.append(info, actions);
    eventList.append(row);
  }
}

function renderChart(history, events = []) {
  chartSvg.replaceChildren();
  rangeStart.textContent = "";
  rangeEnd.textContent = "";
  historyError.hidden = !history.error;
  historyError.textContent = history.error ? "History refresh failed: " + history.error : "";

  const buckets = history.buckets || [];
  if (!buckets.length) {
    chartSvg.append(svgEl("text", {x: 240, y: 110, "text-anchor": "middle", fill: "#a6b8bf", "font-size": 14},
      "No historical buckets available for this interval."));
    historyMeta.textContent = "0 buckets";
    return;
  }

  const prices = [];
  let maxVol = 0;
  for (const b of buckets) {
    if (b.avg_high !== null) prices.push(b.avg_high);
    if (b.avg_low !== null) prices.push(b.avg_low);
    const vol = (b.high_volume || 0) + (b.low_volume || 0);
    if (vol > maxVol) maxVol = vol;
  }

  const plotW = 390, priceTop = 14, priceH = 122, volTop = 158, volH = 52;
  const minTs = buckets[0].timestamp;
  const maxTs = buckets[buckets.length - 1].timestamp;
  const tsSpan = maxTs - minTs;
  const xForTs = ts => tsSpan <= 0 ? plotW / 2 : (plotW * (ts - minTs)) / tsSpan;
  const xFor = idx => xForTs(buckets[idx].timestamp);

  if (prices.length) {
    const minP = Math.min(...prices);
    const maxP = Math.max(...prices);
    const span = maxP - minP || 1;
    const yFor = val => priceTop + priceH - ((val - minP) / span) * priceH;
    const ticks = [...new Set([maxP, Math.round((maxP + minP) / 2), minP])];
    for (const v of ticks) {
      const y = yFor(v);
      chartSvg.append(svgEl("path", {d: "M0 " + y + "H" + plotW, stroke: "#2b3a41"}));
      chartSvg.append(svgEl("text", {x: plotW + 8, y: y + 4, fill: "#a6b8bf", "font-size": 11}, gpShort(v)));
    }
    for (const [field, color] of [["avg_high", "#89dbc1"], ["avg_low", "#ffcf78"]]) {
      let d = "";
      let open = false;
      buckets.forEach((b, i) => {
        if (b[field] === null) { open = false; return; }
        d += (open ? "L" : "M") + xFor(i).toFixed(1) + " " + yFor(b[field]).toFixed(1);
        open = true;
      });
      if (d) chartSvg.append(svgEl("path", {d, fill: "none", stroke: color, "stroke-width": 2}));
    }
  } else {
    chartSvg.append(svgEl("text", {x: plotW / 2, y: 80, "text-anchor": "middle", fill: "#a6b8bf", "font-size": 13},
      "No average prices in range"));
  }

  chartSvg.append(svgEl("text", {x: 0, y: volTop - 6, fill: "#a6b8bf", "font-size": 11},
    "Volume (max " + gpShort(maxVol) + ")"));
  const barW = Math.max(1.5, Math.min(10, plotW / Math.max(buckets.length, 1) - 1));
  if (maxVol > 0) {
    buckets.forEach((b, i) => {
      const vol = (b.high_volume || 0) + (b.low_volume || 0);
      if (vol <= 0) return;
      const h = Math.max(2, (vol / maxVol) * volH);
      chartSvg.append(svgEl("rect", {
        x: Math.max(0, xFor(i) - barW / 2).toFixed(1),
        y: (volTop + volH - h).toFixed(1),
        width: barW.toFixed(1),
        height: h.toFixed(1),
        fill: "#527b9c",
      }));
    });
  }

  rangeStart.textContent = utcShort(buckets[0].timestamp);
  rangeEnd.textContent = utcShort(buckets[buckets.length - 1].timestamp);
  for (const ev of events) {
    if (ev.published_at < minTs || ev.published_at > maxTs) continue;
    const x = xForTs(ev.published_at).toFixed(1);
    const group = svgEl("g");
    group.append(svgEl("title", ev.stage + " · " + ev.title + " · " + utcShort(ev.published_at)));
    group.append(svgEl("line", {
      x1: x, y1: priceTop, x2: x, y2: volTop + volH,
      stroke: "#ffcf78", "stroke-width": 1.2, "stroke-dasharray": "3 3",
    }));
    group.append(svgEl("circle", {cx: x, cy: priceTop - 4, r: 3.5, fill: "#ffcf78"}));
    chartSvg.append(group);
  }
  const parts = [
    buckets.length + (buckets.length === 1 ? " bucket" : " buckets"),
    "High vol " + gpShort(history.total_high_volume),
    "Low vol " + gpShort(history.total_low_volume),
  ];
  if (history.collected !== null) parts.push("Cached " + utcShort(history.collected));
  historyMeta.textContent = parts.join(" · ");
}

async function loadHistory(itemId, force = false) {
  const requestedInterval = interval;
  const key = itemId + ":" + requestedInterval;
  if (!force && loadedHistoryKey === key) {
    ++historyToken;
    return;
  }
  const token = ++historyToken;
  if (!loadedHistoryKey.startsWith(itemId + ":")) eventList.replaceChildren();
  historyMeta.textContent = "Loading " + requestedInterval + " history…";
  historyError.hidden = true;
  try {
    const query = "?interval=" + encodeURIComponent(requestedInterval) + (force ? "&refresh=1" : "");
    const [history, evData] = await Promise.all([
      request("/items/" + itemId + "/history" + query),
      request("/items/" + itemId + "/events").catch(() => ({events: []})),
    ]);
    if (token !== historyToken || selectedId !== itemId || interval !== requestedInterval) return;
    loadedHistoryKey = key;
    const itemEvents = evData.events || [];
    renderChart(history, itemEvents);
    renderItemEvents(itemEvents);
  } catch {
    if (token !== historyToken || selectedId !== itemId || interval !== requestedInterval) return;
    chartSvg.replaceChildren();
    eventList.replaceChildren();
    historyMeta.textContent = "";
    historyError.hidden = false;
    historyError.textContent = "Could not load history for this item.";
  }
}

function select(item, forceHistory = false) {
  const prevId = selectedId;
  selectedId = item ? item.id : null;
  byId("detail").hidden = !item;
  if (!item) {
    ++historyToken;
    loadedHistoryKey = "";
    return;
  }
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
  const daily = item.daily;
  if (daily) {
    const volLine = element("div", "24h Volume", "line");
    volLine.append(element("b", daily.volume === null ? "Unavailable" : daily.volume.toLocaleString("en-US")));
    quotes.append(volLine);
    if (daily.volume !== null) {
      quotes.append(element("small", "High " + gpShort(daily.high_volume) + " · Low " + gpShort(daily.low_volume)));
    }
    const moveLine = element("div", "vs 24h Avg", "line");
    moveLine.append(element("b", pctShort(daily.change_pct), signClass(daily.change_pct)));
    quotes.append(moveLine);
    const basisLabels = {mid: "Latest mid vs 24h avg", high: "High side only", low: "Low side only"};
    const avgSummary = "24h avg high " + gpShort(daily.avg_high) + " · low " + gpShort(daily.avg_low);
    quotes.append(element("small", daily.basis ? basisLabels[daily.basis] + " · " + avgSummary : avgSummary));
    if (
      mode === "live" &&
      dailyCollected !== null &&
      catalogueNow !== null &&
      (daily.volume !== null || daily.avg_high !== null || daily.avg_low !== null)
    ) {
      const dailyAge = Math.max(0, catalogueNow - dailyCollected);
      if (dailyError || dailyAge > DAILY_STALE_AFTER) {
        quotes.append(element(
          "small",
          "Cached 24h data · " + formatAge(dailyAge) + " old" + (dailyError ? " (refresh failed)" : ""),
          "Stale",
        ));
      }
    }
  }
  const metrics = item.metrics;
  if (metrics) {
    const marginLine = element("div", "Post-tax margin", "line");
    marginLine.append(element("b", metrics.margin === null ? "Unavailable" : gpSigned(metrics.margin) + " GP", signClass(metrics.margin)));
    quotes.append(marginLine);
    const details = [];
    if (metrics.roi_pct !== null) details.push("ROI " + pctShort(metrics.roi_pct));
    if (metrics.tax !== null) {
      const taxNote = metrics.tax_exempt ? "Exempt" : metrics.tax_capped ? "Capped 5M" : "2%";
      details.push("Tax " + gpShort(metrics.tax) + " GP (" + taxNote + ")");
    }
    details.push("4h limit " + (item.buy_limit === null || item.buy_limit === undefined ? "Unavailable" : gpShort(item.buy_limit)));
    if (metrics.max_profit !== null) details.push("Max/limit " + gpSigned(metrics.max_profit) + " GP");
    quotes.append(element("small", details.join(" · ")));
    if (metrics.margin !== null && (item.high.status !== "Recent" || item.low.status !== "Recent")) {
      quotes.append(element("small", "Margin uses non-recent quote(s) — check side freshness.", "Stale"));
    }
  }
  if (forceHistory || prevId !== item.id || loadedHistoryKey !== item.id + ":" + interval) {
    loadHistory(item.id, forceHistory);
  }
  renderItemAlerts();
}

function renderItemAlerts() {
  alertList.replaceChildren();
  if (selectedId === null) return;
  if (alertsUnavailable) {
    alertList.append(element("small", "Alerts temporarily unavailable. Trigger badges paused until next sync.", "Stale"));
    return;
  }
  const itemAlerts = alerts.filter(a => a.item_id === selectedId);
  if (!itemAlerts.length) {
    alertList.append(element("small", "No alerts set for this item."));
    return;
  }
  for (const a of itemAlerts) {
    const row = element("div", "", "alert-row");
    const sym = a.direction === "above" ? "≥" : "≤";
    const sideLabel = a.side === "high" ? "High" : "Low";
    const statusText = a.status === "Paused" && a.reason ? "Paused · " + a.reason : a.status;
    const info = element("span", sideLabel + " " + sym + " " + gpShort(a.threshold_gp) + " GP · ");
    info.append(element("span", statusText, a.status));
    const del = element("button", "Remove");
    del.type = "button";
    del.onclick = async () => {
      try {
        await request("/alerts/" + a.id, "DELETE");
        await loadAlerts();
      } catch {
        error.textContent = "Could not remove alert.";
      }
    };
    row.append(info, del);
    alertList.append(row);
  }
}

async function fetchAlertsState() {
  try {
    const data = await request("/alerts");
    alerts = data.alerts || [];
    alertsUnavailable = false;
  } catch {
    alerts = [];
    alertsUnavailable = true;
  }
}

async function loadAlerts() {
  await fetchAlertsState();
  render();
}

async function toggle(item, star) {
  if (saving) return;
  saving = true;
  try {
    pins = await request("/pins/" + item.id, pins.includes(item.id) ? "DELETE" : "PUT");
    clearActionError();
    const focused = document.activeElement;
    const focusedRow = focused.closest("tr");
    const index = [...rows.children].indexOf(focusedRow);
    const id = focusedRow?.dataset.id;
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
  if (sortKey && sortDir) {
    matches.sort(compareItems);
  } else if (query && /^\d+$/.test(query)) {
    matches.sort((a, b) => (String(a.id) === query ? -1 : String(b.id) === query ? 1 : 0));
  }
  updateSortButtons();
  const totalPages = Math.max(1, Math.ceil(matches.length / pageSize));
  if (page > totalPages) page = totalPages;
  if (page < 1) page = 1;
  const startIdx = (page - 1) * pageSize;
  const visible = matches.slice(startIdx, startIdx + pageSize);
  rows.replaceChildren();
  for (const item of visible) {
    const row = element("tr", "");
    row.dataset.id = item.id;
    const pinned = pins.includes(item.id);
    const pinCell = element("td", "");
    const star = element("button", pinned ? "★" : "☆", "star");
    star.setAttribute("aria-label", (pinned ? "Unpin " : "Pin ") + item.name);
    star.setAttribute("aria-pressed", pinned);
    star.disabled = watch.disabled;
    star.onclick = () => toggle(item, star);
    pinCell.append(star);

    const nameCell = element("td", "");
    const pick = element("button", item.name, "pick");
    if (alerts.some(a => a.item_id === item.id && a.triggered)) {
      pick.append(element("span", "Alert", "badge"));
    }
    pick.append(element("small", "#" + item.id));
    pick.onclick = () => select(item);
    nameCell.append(pick);

    const highCell = element("td", gpShort(item.high.gp));
    const lowCell = element("td", gpShort(item.low.gp));
    if (tableView === "margins") {
      const m = item.metrics ? item.metrics.margin : null;
      const r = item.metrics ? item.metrics.roi_pct : null;
      row.append(pinCell, nameCell, highCell, lowCell, element("td", gpSigned(m), signClass(m)), element("td", pctShort(r), signClass(r)));
    } else {
      const volCell = element("td", gpShort(item.daily ? item.daily.volume : null));
      const chg = item.daily ? item.daily.change_pct : null;
      const chgCell = element("td", pctShort(chg), signClass(chg));
      row.append(pinCell, nameCell, highCell, lowCell, volCell, chgCell);
    }
    rows.append(row);
  }
  const suffix = matches.length > visible.length ?
    " (showing " + (startIdx + 1).toLocaleString("en-US") + "–" +
    (startIdx + visible.length).toLocaleString("en-US") + ")" : "";
  const triggered = alerts.filter(a => a.triggered).length;
  const alertNote = alertsUnavailable ?
    " · Alerts unavailable" :
    triggered > 0 ? " · " + triggered + (triggered === 1 ? " alert triggered" : " alerts triggered") : "";
  byId("count").textContent = matches.length.toLocaleString("en-US") +
    (matches.length === 1 ? " item" : " items") + suffix + alertNote;
  pager.hidden = !matches.length;
  pageInfo.textContent = "Page " + page.toLocaleString("en-US") + " of " + totalPages.toLocaleString("en-US");
  prevPage.disabled = page <= 1;
  nextPage.disabled = page >= totalPages;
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
  await fetchAlertsState();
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
    if (selectedId !== null) await loadHistory(selectedId, true);
  } catch {
    error.textContent = "Refresh failed: could not contact the local Market server.";
  } finally {
    refreshing = false;
    refresh.disabled = false;
    refresh.textContent = "Refresh";
  }
}

async function start() {
  try {
    pins = await request("/pins");
  } catch {
    error.textContent = "Watchlist unavailable. Check local storage permissions and reload.";
    watch.disabled = true;
  }
  await loadCatalogue();
  search.oninput = () => { page = 1; render(); };
  refresh.onclick = triggerRefresh;
  alertForm.onsubmit = async ev => {
    ev.preventDefault();
    if (selectedId === null) return;
    const threshold = Number(alertGp.value);
    if (!Number.isInteger(threshold) || threshold <= 0) {
      error.textContent = "Alert threshold must be a positive whole GP amount.";
      return;
    }
    try {
      await request("/alerts", "POST", {
        item_id: selectedId,
        side: alertSide.value,
        direction: alertDir.value,
        threshold_gp: threshold,
      });
      alertGp.value = "";
      clearActionError();
      await loadAlerts();
    } catch {
      error.textContent = "Could not save alert. Check storage and try again.";
    }
  };
  eventForm.onsubmit = async ev => {
    ev.preventDefault();
    if (selectedId === null) return;
    const parsedMs = Date.parse(eventDate.value + "Z");
    if (!Number.isFinite(parsedMs)) {
      error.textContent = "Enter a valid UTC event date and time.";
      return;
    }
    try {
      await request("/events", "POST", {
        title: eventTitle.value.trim(),
        source_url: eventUrl.value.trim(),
        stage: eventStage.value,
        published_at: Math.floor(parsedMs / 1000),
        item_ids: [selectedId],
      });
      eventTitle.value = "";
      eventUrl.value = "";
      eventDate.value = "";
      eventDetails.open = false;
      clearActionError();
      loadedHistoryKey = "";
      await loadHistory(selectedId);
    } catch {
      error.textContent = "Could not save event. Use an https:// official OSRS URL.";
    }
  };
  perPageSelect.onchange = () => {
    pageSize = Number(perPageSelect.value) || 10;
    page = 1;
    render();
  };
  prevPage.onclick = () => { if (page > 1) { page -= 1; render(); } };
  nextPage.onclick = () => { page += 1; render(); };
  for (const button of [all, watch]) {
    button.onclick = () => {
      onlyPinned = button === watch;
      page = 1;
      watch.setAttribute("aria-pressed", onlyPinned);
      all.setAttribute("aria-pressed", !onlyPinned);
      render();
    };
  }
  for (const button of [viewActivity, viewMargins]) {
    button.onclick = () => {
      tableView = button === viewMargins ? "margins" : "activity";
      viewActivity.setAttribute("aria-pressed", tableView === "activity");
      viewMargins.setAttribute("aria-pressed", tableView === "margins");
      for (const th of document.querySelectorAll(".col-activity")) th.hidden = tableView !== "activity";
      for (const th of document.querySelectorAll(".col-margins")) th.hidden = tableView !== "margins";
      if (tableView === "activity" && (sortKey === "margin" || sortKey === "roi")) { sortKey = null; sortDir = 0; }
      if (tableView === "margins" && (sortKey === "volume" || sortKey === "change")) { sortKey = null; sortDir = 0; }
      page = 1;
      render();
    };
  }
  for (const key of Object.keys(SORT_COLUMNS)) {
    const button = byId("sort-" + key);
    if (!button) continue;
    button.onclick = () => {
      if (sortKey !== key) { sortKey = key; sortDir = 1; }
      else if (sortDir === 1) sortDir = -1;
      else { sortKey = null; sortDir = 0; }
      page = 1;
      render();
    };
  }
  for (const button of document.querySelectorAll("[data-interval]")) {
    button.onclick = () => {
      interval = button.dataset.interval;
      for (const b of document.querySelectorAll("[data-interval]")) {
        b.setAttribute("aria-pressed", b === button);
      }
      if (selectedId !== null) loadHistory(selectedId);
    };
  }
  if (mode === "live") {
    setInterval(() => {
      if (!refreshing && hasLoaded) loadCatalogue().catch(() => {});
    }, 30000);
  }
}
start().catch(() => { byId("count").textContent = "Catalogue unavailable. Reload to retry."; });
