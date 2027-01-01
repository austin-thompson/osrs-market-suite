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
const chartHover = byId("chart-hover");
const historyMeta = byId("history-meta");
const historyError = byId("history-error");
const rangeStart = byId("range-start");
const rangeEnd = byId("range-end");
const visitBar = byId("visit-bar");
const visitMovers = byId("visit-movers");
const markCheckedBtn = byId("mark-checked");
const filtersSummary = byId("filters-summary");
const filterMinVol = byId("filter-min-vol");
const filterMinMargin = byId("filter-min-margin");
const filterMinRoi = byId("filter-min-roi");
const filterMaxCapital = byId("filter-max-capital");
const filterRecentOnly = byId("filter-recent-only");
const filterClear = byId("filter-clear");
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
const PREFS_KEY = "osrs-market-prefs-v1";
const VISIT_KEY = "osrs-market-visit-v1";
const VALID_PAGE_SIZES = new Set([10, 25, 50, 100, 250]);
const VALID_INTERVALS = new Set(["5m", "1h", "6h", "24h"]);
const CHART_RANGES = {all: null, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400};
const DEFAULT_HOVER_HINT = "Hover chart to inspect bucket prices, volume, and events.";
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
let scopeSetByUser = false;
let tableView = "activity"; // "activity" | "margins"
let mode = "offline", lastError = null, dailyCollected = null, dailyError = null, catalogueNow = null, hasLoaded = false;
let sortKey = null, sortDir = 0; // 0 = none, 1 = asc, -1 = desc
let interval = "1h", chartRange = "all", historyToken = 0, loadedHistoryKey = "";
let lastHistory = null, lastItemEvents = [];
let page = 1, pageSize = Number(perPageSelect.value) || 10;
let filters = {minVolume: null, minMargin: null, minRoi: null, maxCapital: null, recentOnly: false};
let lastVisitBaseline = null;
let visitInitialized = false;

function storageGet(key) {
  try {
    const raw = globalThis.localStorage?.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function storageSet(key, value) {
  try {
    globalThis.localStorage?.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore quota or privacy-mode storage errors.
  }
}

function parseOptionalNumber(raw) {
  const text = String(raw ?? "").trim();
  if (!text) return null;
  const num = Number(text);
  return Number.isFinite(num) ? num : null;
}

function loadPreferences() {
  const saved = storageGet(PREFS_KEY);
  if (!saved || typeof saved !== "object") return;
  if (typeof saved.onlyPinned === "boolean") {
    onlyPinned = saved.onlyPinned;
    scopeSetByUser = true;
  }
  if (saved.tableView === "activity" || saved.tableView === "margins") {
    tableView = saved.tableView;
  }
  if (saved.sortKey && Object.prototype.hasOwnProperty.call(SORT_COLUMNS, saved.sortKey)) {
    sortKey = saved.sortKey;
    sortDir = saved.sortDir === 1 || saved.sortDir === -1 ? saved.sortDir : 0;
    if (
      !sortDir ||
      (tableView === "activity" && (sortKey === "margin" || sortKey === "roi")) ||
      (tableView === "margins" && (sortKey === "volume" || sortKey === "change"))
    ) {
      sortKey = null;
      sortDir = 0;
    }
  }
  if (VALID_PAGE_SIZES.has(Number(saved.pageSize))) {
    pageSize = Number(saved.pageSize);
  }
  if (VALID_INTERVALS.has(saved.interval)) {
    interval = saved.interval;
  }
  if (saved.chartRange && Object.prototype.hasOwnProperty.call(CHART_RANGES, saved.chartRange)) {
    chartRange = saved.chartRange;
  }
  if (saved.filters && typeof saved.filters === "object") {
    filters = {
      minVolume: parseOptionalNumber(saved.filters.minVolume),
      minMargin: parseOptionalNumber(saved.filters.minMargin),
      minRoi: parseOptionalNumber(saved.filters.minRoi),
      maxCapital: parseOptionalNumber(saved.filters.maxCapital),
      recentOnly: Boolean(saved.filters.recentOnly),
    };
  }
}

function savePreferences() {
  const payload = {
    tableView,
    sortKey,
    sortDir,
    pageSize,
    interval,
    chartRange,
    filters,
  };
  if (scopeSetByUser) payload.onlyPinned = onlyPinned;
  storageSet(PREFS_KEY, payload);
}

function countActiveFilters(f = filters) {
  let n = 0;
  if (f.minVolume !== null) n += 1;
  if (f.minMargin !== null) n += 1;
  if (f.minRoi !== null) n += 1;
  if (f.maxCapital !== null) n += 1;
  if (f.recentOnly) n += 1;
  return n;
}

function matchesFilters(item, f = filters) {
  if (f.minVolume !== null) {
    const vol = item.daily ? item.daily.volume : null;
    if (vol === null || vol === undefined || vol < f.minVolume) return false;
  }
  if (f.minMargin !== null) {
    const margin = item.metrics ? item.metrics.margin : null;
    if (margin === null || margin === undefined || margin < f.minMargin) return false;
  }
  if (f.minRoi !== null) {
    const roi = item.metrics ? item.metrics.roi_pct : null;
    if (roi === null || roi === undefined || roi < f.minRoi) return false;
  }
  if (f.maxCapital !== null) {
    const buyGp = item.low ? item.low.gp : null;
    if (buyGp === null || buyGp === undefined || buyGp > f.maxCapital) return false;
  }
  if (f.recentOnly) {
    if (!item.high || item.high.status !== "Recent" || !item.low || item.low.status !== "Recent") {
      return false;
    }
  }
  return true;
}

function applyScopeControls() {
  watch.setAttribute("aria-pressed", onlyPinned);
  all.setAttribute("aria-pressed", !onlyPinned);
}

function applyViewControls() {
  viewActivity.setAttribute("aria-pressed", tableView === "activity");
  viewMargins.setAttribute("aria-pressed", tableView === "margins");
  for (const th of document.querySelectorAll(".col-activity")) th.hidden = tableView !== "activity";
  for (const th of document.querySelectorAll(".col-margins")) th.hidden = tableView !== "margins";
}

function applyFilterControls() {
  if (filterMinVol) filterMinVol.value = filters.minVolume === null ? "" : String(filters.minVolume);
  if (filterMinMargin) filterMinMargin.value = filters.minMargin === null ? "" : String(filters.minMargin);
  if (filterMinRoi) filterMinRoi.value = filters.minRoi === null ? "" : String(filters.minRoi);
  if (filterMaxCapital) filterMaxCapital.value = filters.maxCapital === null ? "" : String(filters.maxCapital);
  if (filterRecentOnly) filterRecentOnly.checked = Boolean(filters.recentOnly);
  if (filtersSummary) {
    const active = countActiveFilters(filters);
    filtersSummary.textContent = active > 0 ? "Filters (" + active + " active)" : "Filters";
  }
}

function applyPreferencesToControls() {
  applyScopeControls();
  applyViewControls();
  applyFilterControls();
  if (perPageSelect) perPageSelect.value = String(pageSize);
  for (const b of document.querySelectorAll("[data-interval]")) {
    b.setAttribute("aria-pressed", b.dataset.interval === interval);
  }
  for (const b of document.querySelectorAll("[data-range]")) {
    b.setAttribute("aria-pressed", b.dataset.range === chartRange);
  }
}

function buildVisitSnapshot(allItems, nowTs) {
  const snapItems = {};
  for (const item of allItems) {
    snapItems[String(item.id)] = {
      high: item.high ? item.high.gp : null,
      low: item.low ? item.low.gp : null,
      volume: item.daily ? item.daily.volume : null,
    };
  }
  return {savedAt: nowTs, items: snapItems};
}

function computeVisitDelta(item, prev) {
  if (!prev || typeof prev !== "object") return null;
  const highRecent = item.high && item.high.status === "Recent" && item.high.gp !== null;
  const lowRecent = item.low && item.low.status === "Recent" && item.low.gp !== null;
  let curPrice = null;
  let prevPrice = null;
  if (highRecent && lowRecent && prev.high !== null && prev.low !== null) {
    curPrice = (item.high.gp + item.low.gp) / 2;
    prevPrice = (prev.high + prev.low) / 2;
  } else if (highRecent && prev.high !== null) {
    curPrice = item.high.gp;
    prevPrice = prev.high;
  } else if (lowRecent && prev.low !== null) {
    curPrice = item.low.gp;
    prevPrice = prev.low;
  }
  let priceDeltaGp = null;
  let priceDeltaPct = null;
  if (curPrice !== null && prevPrice !== null && prevPrice > 0) {
    priceDeltaGp = Math.round(curPrice - prevPrice);
    priceDeltaPct = ((curPrice - prevPrice) / prevPrice) * 100;
  }
  const curVol = item.daily ? item.daily.volume : null;
  const volumeDeltaPct =
    curVol !== null && prev.volume !== null && prev.volume > 0 ?
      ((curVol - prev.volume) / prev.volume) * 100 :
      null;
  if (priceDeltaGp === null && volumeDeltaPct === null) return null;
  return {priceDeltaGp, priceDeltaPct, volumeDeltaPct};
}

function initVisitBaseline(allItems, nowTs) {
  if (visitInitialized || !allItems.length) return;
  visitInitialized = true;
  const saved = storageGet(VISIT_KEY);
  if (saved && typeof saved.savedAt === "number" && saved.items && typeof saved.items === "object") {
    lastVisitBaseline = saved;
  } else {
    storageSet(VISIT_KEY, buildVisitSnapshot(allItems, nowTs));
  }
}

function persistCurrentVisit() {
  if (!items.length) return;
  const nowTs = catalogueNow || Math.floor(Date.now() / 1000);
  storageSet(VISIT_KEY, buildVisitSnapshot(items, nowTs));
}

function markChecked() {
  persistCurrentVisit();
  lastVisitBaseline = null;
  render();
}

function renderVisitBar() {
  if (!visitBar || !visitMovers) return;
  if (!lastVisitBaseline || !items.length) {
    visitBar.hidden = true;
    visitMovers.replaceChildren();
    return;
  }
  const scoped = pins.length > 0 ? items.filter(i => pins.includes(i.id)) : items;
  const movers = [];
  for (const item of scoped) {
    const delta = computeVisitDelta(item, lastVisitBaseline.items[String(item.id)]);
    if (!delta) continue;
    const absPrice = Math.abs(delta.priceDeltaPct ?? 0);
    const absVol = Math.abs(delta.volumeDeltaPct ?? 0);
    if (absPrice >= 1.0 || absVol >= 20) {
      movers.push({item, delta, absPrice, absVol});
    }
  }
  if (!movers.length) {
    visitBar.hidden = true;
    visitMovers.replaceChildren();
    return;
  }
  movers.sort((a, b) => (b.absPrice - a.absPrice) || (b.absVol - a.absVol));
  const top = movers.slice(0, 4);
  const nowTs = catalogueNow || Math.floor(Date.now() / 1000);
  const age = Math.max(0, nowTs - lastVisitBaseline.savedAt);
  visitMovers.replaceChildren();
  visitMovers.append(element("span", "Since last check (" + formatAge(age) + " ago):"));
  for (const {item, delta} of top) {
    const label = delta.priceDeltaPct !== null ?
      item.name + " " + pctShort(delta.priceDeltaPct) :
      item.name + " vol " + pctShort(delta.volumeDeltaPct);
    const cls = "mover-chip " + signClass(delta.priceDeltaPct ?? delta.volumeDeltaPct);
    const chip = element("button", label, cls.trim());
    chip.type = "button";
    chip.onclick = () => select(item);
    visitMovers.append(chip);
  }
  visitBar.hidden = false;
}

function filterBucketsByRange(buckets, rangeKey = chartRange) {
  const span = CHART_RANGES[rangeKey];
  if (!buckets.length || !span) return buckets;
  const maxTs = buckets[buckets.length - 1].timestamp;
  const cutoff = maxTs - span;
  const filtered = buckets.filter(b => b.timestamp >= cutoff);
  return filtered.length ? filtered : buckets.slice(-1);
}

function nearestBucketIndex(buckets, minTs, maxTs, ratio) {
  if (!buckets.length) return -1;
  const clamped = Math.max(0, Math.min(1, ratio));
  const targetTs = minTs + clamped * (maxTs - minTs);
  let bestIdx = 0;
  let bestDist = Math.abs(buckets[0].timestamp - targetTs);
  for (let i = 1; i < buckets.length; i += 1) {
    const dist = Math.abs(buckets[i].timestamp - targetTs);
    if (dist < bestDist) {
      bestDist = dist;
      bestIdx = i;
    }
  }
  return bestIdx;
}

function formatBucketHover(bucket, nearbyEvents = []) {
  const parts = [
    utcShort(bucket.timestamp),
    "High " + gpShort(bucket.avg_high),
    "Low " + gpShort(bucket.avg_low),
    "Vol " + gpShort((bucket.high_volume || 0) + (bucket.low_volume || 0)),
  ];
  if (nearbyEvents.length) {
    parts.push("Event: " + nearbyEvents.map(e => "[" + e.stage + "] " + e.title).join(", "));
  }
  return parts.join(" · ");
}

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

function renderItemEvents(events, minTs = null, maxTs = null) {
  eventList.replaceChildren();
  if (!events.length) {
    eventList.append(element("small", "No official events linked to this item."));
    return;
  }
  for (const ev of events) {
    const inRange = minTs !== null && maxTs !== null && ev.published_at >= minTs && ev.published_at <= maxTs;
    const row = element("div", "", inRange ? "event-row in-range" : "event-row");
    const info = element("span", "");
    info.append(element("span", ev.stage, "badge"));
    if (inRange) info.append(element("span", "in chart", "badge"));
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
  chartSvg.onmousemove = null;
  chartSvg.onmouseleave = null;
  rangeStart.textContent = "";
  rangeEnd.textContent = "";
  if (chartHover) chartHover.textContent = DEFAULT_HOVER_HINT;
  historyError.hidden = !history.error;
  historyError.textContent = history.error ? "History refresh failed: " + history.error : "";

  const allBuckets = history.buckets || [];
  const buckets = filterBucketsByRange(allBuckets, chartRange);
  if (!buckets.length) {
    chartSvg.append(svgEl("text", {x: 240, y: 110, "text-anchor": "middle", fill: "#a6b8bf", "font-size": 14},
      "No historical buckets available for this interval."));
    historyMeta.textContent = "0 buckets";
    renderItemEvents(events);
    return;
  }

  const prices = [];
  let maxVol = 0;
  let totalHighVol = 0;
  let totalLowVol = 0;
  let hasHighVol = false;
  let hasLowVol = false;
  for (const b of buckets) {
    if (b.avg_high !== null) prices.push(b.avg_high);
    if (b.avg_low !== null) prices.push(b.avg_low);
    if (b.high_volume !== null) { totalHighVol += b.high_volume; hasHighVol = true; }
    if (b.low_volume !== null) { totalLowVol += b.low_volume; hasLowVol = true; }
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

  rangeStart.textContent = utcShort(minTs);
  rangeEnd.textContent = utcShort(maxTs);
  const inRangeEvents = [];
  for (const ev of events) {
    if (ev.published_at < minTs || ev.published_at > maxTs) continue;
    inRangeEvents.push(ev);
    const x = xForTs(ev.published_at).toFixed(1);
    const group = svgEl("g");
    group.append(svgEl("title", ev.stage + " · " + ev.title + " · " + utcShort(ev.published_at)));
    group.append(svgEl("line", {
      x1: x, y1: priceTop, x2: x, y2: volTop + volH,
      stroke: "#ffcf78", "stroke-width": 1.2, "stroke-dasharray": "3 3",
    }));
    group.append(svgEl("circle", {cx: x, cy: priceTop - 4, r: 3.5, fill: "#ffcf78"}));
    group.append(svgEl("text", {
      x, y: priceTop - 9, "text-anchor": "middle", fill: "#ffcf78", "font-size": 9,
    }, ev.stage.slice(0, 1).toUpperCase()));
    chartSvg.append(group);
  }

  const crosshair = svgEl("line", {
    x1: 0, y1: priceTop, x2: 0, y2: volTop + volH,
    stroke: "#eff3ef", "stroke-width": 1, "stroke-dasharray": "2 2",
  });
  crosshair.hidden = true;
  chartSvg.append(crosshair);

  const stepSeconds = buckets.length > 1 ?
    Math.max(1, Math.round(tsSpan / (buckets.length - 1))) :
    3600;
  chartSvg.onmousemove = ev => {
    if (!chartSvg.getBoundingClientRect) return;
    const rect = chartSvg.getBoundingClientRect();
    if (!rect.width) return;
    const svgX = ((ev.clientX - rect.left) / rect.width) * 480;
    const idx = nearestBucketIndex(buckets, minTs, maxTs, svgX / plotW);
    if (idx < 0) return;
    const b = buckets[idx];
    const x = xFor(idx).toFixed(1);
    crosshair.setAttribute("x1", x);
    crosshair.setAttribute("x2", x);
    crosshair.hidden = false;
    const nearby = inRangeEvents.filter(e => Math.abs(e.published_at - b.timestamp) <= stepSeconds);
    if (chartHover) chartHover.textContent = formatBucketHover(b, nearby);
  };
  chartSvg.onmouseleave = () => {
    crosshair.hidden = true;
    if (chartHover) chartHover.textContent = DEFAULT_HOVER_HINT;
  };

  renderItemEvents(events, minTs, maxTs);
  const parts = [
    buckets.length + (buckets.length === 1 ? " bucket" : " buckets"),
    "High vol " + gpShort(hasHighVol ? totalHighVol : null),
    "Low vol " + gpShort(hasLowVol ? totalLowVol : null),
  ];
  if (inRangeEvents.length) {
    parts.push(inRangeEvents.length + (inRangeEvents.length === 1 ? " event in range" : " events in range"));
  }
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
    lastHistory = history;
    lastItemEvents = evData.events || [];
    renderChart(lastHistory, lastItemEvents);
  } catch {
    if (token !== historyToken || selectedId !== itemId || interval !== requestedInterval) return;
    lastHistory = null;
    lastItemEvents = [];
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
    lastHistory = null;
    lastItemEvents = [];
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
  if (lastVisitBaseline) {
    const delta = computeVisitDelta(item, lastVisitBaseline.items[String(item.id)]);
    if (delta) {
      const visitLine = element("div", "Since last check", "line");
      const primary = delta.priceDeltaGp !== null ?
        gpSigned(delta.priceDeltaGp) + " GP (" + pctShort(delta.priceDeltaPct) + ")" :
        "Vol " + pctShort(delta.volumeDeltaPct);
      visitLine.append(element("b", primary, signClass(delta.priceDeltaGp ?? delta.volumeDeltaPct)));
      quotes.append(visitLine);
      if (delta.priceDeltaGp !== null && delta.volumeDeltaPct !== null) {
        quotes.append(element("small", "24h volume " + pctShort(delta.volumeDeltaPct)));
      }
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
  renderVisitBar();
  const query = search.value.trim().toLowerCase();
  const activeFilters = countActiveFilters(filters);
  const matches = items.filter(item => (!onlyPinned || pins.includes(item.id)) &&
    (!query || String(item.id) === query || item.name.toLowerCase().includes(query)) &&
    matchesFilters(item, filters));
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
    } else if (activeFilters > 0) {
      byId("empty").textContent = "No items match the current filters. Clear filters to see more.";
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
  initVisitBaseline(items, data.now ?? Math.floor(Date.now() / 1000));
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
  loadPreferences();
  try {
    pins = await request("/pins");
  } catch {
    error.textContent = "Watchlist unavailable. Check local storage permissions and reload.";
    watch.disabled = true;
  }
  if (!scopeSetByUser && !watch.disabled && pins.length > 0) {
    onlyPinned = true;
  }
  if (watch.disabled) onlyPinned = false;
  applyPreferencesToControls();
  await loadCatalogue();
  search.oninput = () => { page = 1; render(); };
  refresh.onclick = triggerRefresh;
  if (markCheckedBtn) markCheckedBtn.onclick = markChecked;
  const onFilterChange = () => {
    filters = {
      minVolume: parseOptionalNumber(filterMinVol?.value),
      minMargin: parseOptionalNumber(filterMinMargin?.value),
      minRoi: parseOptionalNumber(filterMinRoi?.value),
      maxCapital: parseOptionalNumber(filterMaxCapital?.value),
      recentOnly: Boolean(filterRecentOnly?.checked),
    };
    applyFilterControls();
    savePreferences();
    page = 1;
    render();
  };
  for (const input of [filterMinVol, filterMinMargin, filterMinRoi, filterMaxCapital]) {
    if (input) input.oninput = onFilterChange;
  }
  if (filterRecentOnly) filterRecentOnly.onchange = onFilterChange;
  if (filterClear) {
    filterClear.onclick = () => {
      filters = {minVolume: null, minMargin: null, minRoi: null, maxCapital: null, recentOnly: false};
      applyFilterControls();
      savePreferences();
      page = 1;
      render();
    };
  }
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
    savePreferences();
    render();
  };
  prevPage.onclick = () => { if (page > 1) { page -= 1; render(); } };
  nextPage.onclick = () => { page += 1; render(); };
  for (const button of [all, watch]) {
    button.onclick = () => {
      onlyPinned = button === watch;
      scopeSetByUser = true;
      page = 1;
      applyScopeControls();
      savePreferences();
      render();
    };
  }
  for (const button of [viewActivity, viewMargins]) {
    button.onclick = () => {
      tableView = button === viewMargins ? "margins" : "activity";
      applyViewControls();
      if (tableView === "activity" && (sortKey === "margin" || sortKey === "roi")) { sortKey = null; sortDir = 0; }
      if (tableView === "margins" && (sortKey === "volume" || sortKey === "change")) { sortKey = null; sortDir = 0; }
      page = 1;
      savePreferences();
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
      savePreferences();
      render();
    };
  }
  for (const button of document.querySelectorAll("[data-interval]")) {
    button.onclick = () => {
      interval = button.dataset.interval;
      for (const b of document.querySelectorAll("[data-interval]")) {
        b.setAttribute("aria-pressed", b === button);
      }
      savePreferences();
      if (selectedId !== null) loadHistory(selectedId);
    };
  }
  for (const button of document.querySelectorAll("[data-range]")) {
    button.onclick = () => {
      chartRange = button.dataset.range;
      for (const b of document.querySelectorAll("[data-range]")) {
        b.setAttribute("aria-pressed", b === button);
      }
      savePreferences();
      if (lastHistory) renderChart(lastHistory, lastItemEvents);
    };
  }
  if (globalThis.addEventListener) {
    globalThis.addEventListener("beforeunload", persistCurrentVisit);
  }
  if (document.addEventListener) {
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") persistCurrentVisit();
    });
  }
  if (mode === "live") {
    setInterval(() => {
      if (!refreshing && hasLoaded) loadCatalogue().catch(() => {});
    }, 30000);
  }
}
start().catch(() => { byId("count").textContent = "Catalogue unavailable. Reload to retry."; });
