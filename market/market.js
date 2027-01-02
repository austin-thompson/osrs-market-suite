const byId = id => document.getElementById(id);
const search = byId("search");
const watch = byId("watch");
const all = byId("all");
const alertsTab = byId("alerts-tab");
const watchCount = byId("watch-count");
const alertsTabCount = byId("alerts-tab-count");
const chipRecent = byId("chip-recent");
const chipRoi = byId("chip-roi");
const chipVol = byId("chip-vol");
const viewActivity = byId("view-activity");
const viewMargins = byId("view-margins");
const refresh = byId("refresh");
const rows = byId("rows");
const error = byId("error");
const modeLabel = byId("mode");
const attribution = byId("attribution");
const detailSprite = byId("detail-sprite");
const detailPin = byId("detail-pin");
const detailTradeBtn = byId("detail-trade-btn");
const detailPortfolio = byId("detail-portfolio");
const popoutBtn = byId("popout-btn");
const ctxOverview = byId("ctx-overview");
const ctxAlerts = byId("ctx-alerts");
const ctxEvents = byId("ctx-events");
const tabOverview = byId("tab-overview");
const tabAlerts = byId("tab-alerts");
const tabEvents = byId("tab-events");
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
const fetchUpdatesBtn = byId("fetch-updates-btn");
const updatesStatus = byId("updates-status");
const OFFICIAL_EVENT_HOSTS = new Set([
  "oldschool.runescape.com",
  "secure.runescape.com",
  "oldschool.runescape.wiki",
]);
const SVG_NS = "http://www.w3.org/2000/svg";
const SORT_COLUMNS = {
  name: {label: "Item", text: true, value: item => item.name},
  low: {label: "Buy", value: item => item.low.gp},
  high: {label: "Sell", value: item => item.high.gp},
  volume: {label: "24h Vol", value: item => item.daily ? item.daily.volume : null},
  change: {label: "vs 24h", value: item => item.daily ? item.daily.change_pct : null},
  margin: {label: "Margin", value: item => item.metrics ? item.metrics.margin : null},
  roi: {label: "ROI", value: item => item.metrics ? item.metrics.roi_pct : null},
};
const gp = side => side.gp === null ? "Unavailable" : side.gp.toLocaleString("en-US") + " GP";
const gpShort = value => value === null || value === undefined ? "—" : value.toLocaleString("en-US");
const gpSigned = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + value.toLocaleString("en-US");
function gpCompact(value) {
  if (value === null || value === undefined) return "—";
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1e9) return sign + (abs / 1e9).toFixed(2) + "b";
  if (abs >= 1e6) return sign + (abs / 1e6).toFixed(abs >= 1e7 ? 1 : 2) + "m";
  if (abs >= 1e4) return sign + (abs / 1e3).toFixed(abs >= 1e5 ? 0 : 1) + "k";
  return value.toLocaleString("en-US");
}
const gpSignedCompact = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + gpCompact(value);
const pctShort = value => value === null || value === undefined ? "—" : (value > 0 ? "+" : "") + value.toFixed(1) + "%";
const signClass = value => value === null || value === undefined ? "" : value > 0 ? "pos" : value < 0 ? "neg" : "";
function formatAgeShort(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return seconds + "s";
  if (seconds < 3600) return Math.floor(seconds / 60) + "m";
  return Math.floor(seconds / 3600) + "h";
}
function itemFreshness(item) {
  const hOk = item.high && item.high.status === "Recent";
  const lOk = item.low && item.low.status === "Recent";
  if (hOk && lOk) {
    const worst = Math.max(item.high.seconds || 0, item.low.seconds || 0);
    return {cls: "ok", text: formatAgeShort(worst)};
  }
  const missing = !item.high || item.high.status === "Unavailable" || !item.low || item.low.status === "Unavailable";
  if (missing) return {cls: "bad", text: "Partial"};
  const stale = item.high.status === "Stale" || item.low.status === "Stale";
  return {cls: "warn", text: stale ? "Stale" : "Unknown"};
}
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
let scopeMode = "all"; // "all" | "watch" | "alerts"
let scopeSetByUser = false;
let tableView = "margins"; // "margins" | "activity"
let ctxTab = "overview"; // "overview" | "alerts" | "events"
let popoutMode = false, initialItemId = null;
let mode = "offline", lastError = null, dailyCollected = null, dailyError = null, catalogueNow = null, hasLoaded = false;
let sortKey = null, sortDir = 0; // 0 = none, 1 = asc, -1 = desc
let interval = "1h", chartRange = "all", historyToken = 0, loadedHistoryKey = "";
let lastHistory = null, lastItemEvents = [], lastItemTrades = [];
let page = 1, pageSize = Number(perPageSelect.value) || 25;
let filters = {minVolume: null, minMargin: null, minRoi: null, maxCapital: null, recentOnly: false};
let lastVisitBaseline = null;
let visitInitialized = false;

const ITEM_SPRITE_SHAPES = {
  4151: [["path", {d: "M5 19c2-2 3-5 5-6s4-1 5-3 1-4 4-5", stroke: "#c84b4b", "stroke-width": 2.4, "stroke-linecap": "round", fill: "none"}]],
  11840: [["path", {d: "M7 5h5v9l5 2v3H6v-4l1-10Z", fill: "#a83232", stroke: "#d4ac62", "stroke-width": 1.3}]],
  560: [["circle", {cx: 12, cy: 12, r: 8, fill: "#4f5659", stroke: "#9aa4a8", "stroke-width": 1.3}], ["circle", {cx: 12, cy: 11, r: 3.4, fill: "#e8e5dc"}]],
  385: [["path", {d: "M4 13c3-4 8-5 13-2l3-2-1 4 1 3-3-1c-4 2-9 2-13-2Z", fill: "#6f8799", stroke: "#c7d6e0", "stroke-width": 1.2}]],
  11802: [["path", {d: "M18 4L8 14M6 16l2-2M12 10l3 3", stroke: "#d9e0e3", "stroke-width": 2, "stroke-linecap": "round", fill: "none"}], ["path", {d: "M15 4h5v5", stroke: "#d4ac62", "stroke-width": 1.5, fill: "none"}]],
  1515: [["rect", {x: 4, y: 9, width: 16, height: 6, rx: 3, fill: "#6b4b2a", stroke: "#b58958", "stroke-width": 1.3}]],
  554: [["circle", {cx: 12, cy: 12, r: 8, fill: "#5a3d2e", stroke: "#d9a45b", "stroke-width": 1.3}], ["path", {d: "M12 7c2 2.5 3 4 3 6a3 3 0 1 1-6 0c0-2 1-3.5 3-6Z", fill: "#e17c73"}]],
  12926: [["path", {d: "M5 17L19 7", stroke: "#3aa889", "stroke-width": 3, "stroke-linecap": "round", fill: "none"}], ["path", {d: "M10 13.5l1.5 1.5M14 10.5l1.5 1.5", stroke: "#d4ac62", "stroke-width": 1.4, fill: "none"}]],
  13190: [["rect", {x: 4, y: 6, width: 16, height: 12, rx: 2, fill: "#2c4f44", stroke: "#d4ac62", "stroke-width": 1.4}], ["circle", {cx: 12, cy: 12, r: 3, fill: "#d4ac62"}]],
};

function buildSpriteSvg(item) {
  const svg = svgEl("svg", {viewBox: "0 0 24 24", "aria-hidden": "true"});
  const shapes = ITEM_SPRITE_SHAPES[item.id];
  if (shapes) {
    for (const [tag, attrs] of shapes) svg.append(svgEl(tag, attrs));
    return svg;
  }
  const letters = String(item.name || "?").trim().split(/\s+/).slice(0, 2).map(w => w[0] || "").join("").toUpperCase() || "?";
  svg.append(svgEl("rect", {x: 2, y: 2, width: 20, height: 20, rx: 4, fill: "#222624", stroke: "#3d423f", "stroke-width": 1.2}));
  svg.append(svgEl("text", {x: 12, y: 15.5, "text-anchor": "middle", fill: "#d4ac62", "font-size": 9.5, "font-weight": 700}, letters));
  return svg;
}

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
  if (saved.scopeMode === "all" || saved.scopeMode === "watch" || saved.scopeMode === "alerts") {
    scopeMode = saved.scopeMode;
    onlyPinned = scopeMode === "watch";
    scopeSetByUser = true;
  } else if (typeof saved.onlyPinned === "boolean") {
    onlyPinned = saved.onlyPinned;
    scopeMode = onlyPinned ? "watch" : "all";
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
  if (scopeSetByUser) {
    payload.onlyPinned = onlyPinned;
    payload.scopeMode = scopeMode;
  }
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
  onlyPinned = scopeMode === "watch";
  watch.setAttribute("aria-pressed", scopeMode === "watch");
  all.setAttribute("aria-pressed", scopeMode === "all");
  if (alertsTab) alertsTab.setAttribute("aria-pressed", scopeMode === "alerts");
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
  if (chipRecent) chipRecent.setAttribute("aria-pressed", Boolean(filters.recentOnly));
  if (chipRoi) chipRoi.setAttribute("aria-pressed", filters.minRoi !== null && filters.minRoi >= 1);
  if (chipVol) chipVol.setAttribute("aria-pressed", filters.minVolume !== null && filters.minVolume >= 1000);
  if (filtersSummary) {
    const active = countActiveFilters(filters);
    filtersSummary.textContent = active > 0 ? "Filters (" + active + " active)" : "Filters";
  }
}

function applyCtxTab() {
  if (tabOverview) tabOverview.setAttribute("aria-selected", ctxTab === "overview");
  if (tabAlerts) tabAlerts.setAttribute("aria-selected", ctxTab === "alerts");
  if (tabEvents) tabEvents.setAttribute("aria-selected", ctxTab === "events");
  if (ctxOverview) ctxOverview.hidden = ctxTab !== "overview";
  if (ctxAlerts) ctxAlerts.hidden = ctxTab !== "alerts";
  if (ctxEvents) ctxEvents.hidden = ctxTab !== "events";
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
  if (tabEvents) {
    tabEvents.textContent = events.length ? "Game Updates (" + events.length + ")" : "Game Updates";
  }
  if (!events.length) {
    eventList.append(element("small", "No game updates linked to this item."));
    return;
  }
  for (const ev of events) {
    const inRange = minTs !== null && maxTs !== null && ev.published_at >= minTs && ev.published_at <= maxTs;
    const row = element("div", "", inRange ? "event-row in-range" : "event-row");
    const info = element("span", "");
    info.append(element("span", ev.stage, "badge stage"));
    if (ev.source_label) info.append(element("span", ev.source_label, "badge source"));
    if (inRange) info.append(element("span", "in chart", "badge in-chart"));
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
    if (ev.summary) {
      info.append(element("span", ev.summary, "event-summary"));
    }
    const actions = element("span", "", "actions");
    const unlink = element("button", "Hide");
    unlink.type = "button";
    unlink.title = "Hide from this item; won't be re-imported";
    unlink.onclick = async () => {
      try {
        await request("/events/" + ev.id + "/items/" + selectedId, "DELETE");
        loadedHistoryKey = "";
        await loadHistory(selectedId);
      } catch {
        error.textContent = "Could not hide update.";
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
        error.textContent = "Could not delete update.";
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

  const plotW = 468, priceTop = 16, priceH = 126, volTop = 162, volH = 44;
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
      chartSvg.append(svgEl("path", {d: "M0 " + y + "H" + plotW, stroke: "#272a28"}));
      chartSvg.append(svgEl("text", {x: plotW + 8, y: y + 4, fill: "#8b918c", "font-size": 10.5}, gpCompact(v)));
    }
    for (const [field, color] of [["avg_high", "#69c69b"], ["avg_low", "#d4ac62"]]) {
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
    chartSvg.append(svgEl("text", {x: plotW / 2, y: 80, "text-anchor": "middle", fill: "#999f99", "font-size": 13},
      "No average prices in range"));
  }

  chartSvg.append(svgEl("text", {x: 0, y: volTop - 6, fill: "#8b918c", "font-size": 10.5},
    "Volume (max " + gpCompact(maxVol) + ")"));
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
        rx: 1,
        fill: "#3b4d54",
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
      stroke: "#d4ac62", "stroke-width": 1.2, "stroke-dasharray": "3 3",
    }));
    group.append(svgEl("circle", {cx: x, cy: priceTop - 4, r: 3.5, fill: "#d4ac62"}));
    group.append(svgEl("text", {
      x, y: priceTop - 9, "text-anchor": "middle", fill: "#d4ac62", "font-size": 9,
    }, ev.stage.slice(0, 1).toUpperCase()));
    chartSvg.append(group);
  }
  for (const tx of lastItemTrades) {
    if (tx.occurred_at < minTs || tx.occurred_at > maxTs) continue;
    const x = xForTs(tx.occurred_at);
    const isBuy = tx.side === "buy";
    const color = isBuy ? "#69c69b" : "#e57373";
    const cy = isBuy ? priceTop + priceH - 6 : priceTop + 8;
    const pts = isBuy
      ? `${x.toFixed(1)},${cy - 5} ${(x + 4.5).toFixed(1)},${cy + 4} ${(x - 4.5).toFixed(1)},${cy + 4}`
      : `${x.toFixed(1)},${cy + 5} ${(x + 4.5).toFixed(1)},${cy - 4} ${(x - 4.5).toFixed(1)},${cy - 4}`;
    const group = svgEl("g");
    const priceLabel = tx.unit_price_gp !== null ? gpCompact(tx.unit_price_gp) : "Unknown";
    group.append(svgEl("title", `${tx.side.toUpperCase()} ${tx.quantity} @ ${priceLabel} (${tx.category}) · ${utcShort(tx.occurred_at)}`));
    group.append(svgEl("polygon", {points: pts, fill: color, stroke: "#141716", "stroke-width": 0.8}));
    chartSvg.append(group);
  }

  const crosshair = svgEl("line", {
    x1: 0, y1: priceTop, x2: 0, y2: volTop + volH,
    stroke: "#e8e5dc", "stroke-width": 1, "stroke-dasharray": "2 2",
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
    const svgX = ((ev.clientX - rect.left) / rect.width) * 540;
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
  if (updatesStatus && prevId !== selectedId) updatesStatus.textContent = "";
  byId("detail").hidden = !item;
  if (!item) {
    ++historyToken;
    loadedHistoryKey = "";
    lastHistory = null;
    lastItemEvents = [];
    lastItemTrades = [];
    if (detailPortfolio) { detailPortfolio.hidden = true; detailPortfolio.replaceChildren(); }
    return;
  }
  for (const row of rows.children) {
    const active = row.dataset.id === String(item.id);
    row.classList.toggle("selected", active);
    row.querySelector(".pick").setAttribute("aria-current", active);
  }
  byId("number").textContent = "ITEM #" + item.id +
    (item.buy_limit !== null && item.buy_limit !== undefined ? " · 4h limit " + item.buy_limit.toLocaleString("en-US") : "");
  byId("name").textContent = item.name;
  if (popoutMode) {
    document.title = item.name + " · OSRS Market";
  }
  if (detailSprite) {
    detailSprite.replaceChildren(buildSpriteSvg(item));
  }
  if (detailPin) {
    const isPinned = pins.includes(item.id);
    detailPin.textContent = isPinned ? "★ Watching" : "☆ Watch";
    detailPin.disabled = watch.disabled;
    detailPin.onclick = () => toggle(item, detailPin);
  }
  if (detailTradeBtn) {
    detailTradeBtn.onclick = () => {
      if (globalThis.osrsPortfolio && globalThis.osrsPortfolio.openQuickTrade) {
        globalThis.osrsPortfolio.openQuickTrade(item);
      }
    };
  }
  if (detailPortfolio) {
    detailPortfolio.hidden = true;
    detailPortfolio.replaceChildren();
    lastItemTrades = [];
    const targetId = item.id;
    fetch("/portfolio/items/" + targetId).then(r => (r && r.ok ? r.json() : null)).then(ctx => {
      if (!ctx || selectedId !== targetId) return;
      lastItemTrades = Array.isArray(ctx.transactions) ? ctx.transactions : [];
      const openPos = (ctx.positions || []).filter(p => p.status === "open");
      if (openPos.length > 0) {
        const box = element("div", "", "margin-bar");
        const totalQty = openPos.reduce((acc, p) => acc + p.open_qty, 0);
        const totalPnl = openPos.reduce((acc, p) => acc + (p.valuation?.instant?.unrealized_pnl_gp || 0), 0);
        const left = element("div", "");
        left.append(element("small", "My Portfolio position"));
        left.append(element("div", `${totalQty.toLocaleString("en-US")} held · Instant P&L ${gpSigned(totalPnl)}`, "big " + signClass(totalPnl)));
        const right = element("div", openPos.map(p => `${p.category}: ${p.open_qty}`).join(" · "), "meta");
        box.append(left, right);
        detailPortfolio.replaceChildren(box);
        detailPortfolio.hidden = false;
      }
      if (lastHistory) renderChart(lastHistory, lastItemEvents);
    }).catch(() => {});
  }
  if (popoutBtn) {
    popoutBtn.onclick = () => {
      if (globalThis.open) {
        globalThis.open("/?item=" + item.id + "&popout=1", "osrs-market-" + item.id, "width=720,height=680,resizable=yes");
      }
    };
  }
  const quotes = byId("quotes");
  quotes.replaceChildren();

  const quoteGrid = element("div", "", "quote-grid");
  for (const [key, title] of [["low", "Buy (Low)"], ["high", "Sell (High)"]]) {
    const side = item[key];
    const qbox = element("div", "", "qbox");
    const lbl = element("div", "", "lbl");
    lbl.append(element("span", title));
    const age = side.seconds;
    lbl.append(element("span", side.status + (age === null ? "" : " · " + formatAgeShort(age)), side.status));
    qbox.append(lbl, element("div", gp(side), "val"));
    if (side.gp !== null && age !== null) {
      qbox.append(element("small", utc(side.traded)));
    }
    quoteGrid.append(qbox);
  }
  quotes.append(quoteGrid);

  const metrics = item.metrics;
  if (metrics) {
    const marginBar = element("div", "", "margin-bar");
    const left = element("div", "");
    left.append(element("small", "Post-tax net margin"));
    const marginText = metrics.margin === null ? "Unavailable" : gpSigned(metrics.margin) + " GP" +
      (metrics.roi_pct !== null ? " (" + pctShort(metrics.roi_pct) + ")" : "");
    left.append(element("div", marginText, "big " + signClass(metrics.margin)));
    const right = element("div", "", "meta");
    const metaLines = [];
    if (metrics.tax !== null) {
      const taxNote = metrics.tax_exempt ? "Exempt" : metrics.tax_capped ? "5M cap" : "2%";
      metaLines.push("Tax " + gpCompact(metrics.tax) + " (" + taxNote + ")");
    }
    if (metrics.max_profit !== null) metaLines.push("Max/limit " + gpSignedCompact(metrics.max_profit));
    right.textContent = metaLines.join(" · ");
    marginBar.append(left, right);
    quotes.append(marginBar);
    if (metrics.margin !== null && (item.high.status !== "Recent" || item.low.status !== "Recent")) {
      quotes.append(element("small", "Margin uses non-recent quote(s) — check side freshness.", "warn-note Stale"));
    }
  }

  const daily = item.daily;
  const overview = ctxOverview || quotes;
  if (ctxOverview) ctxOverview.replaceChildren();
  const addKv = (parent, label, value, cls = "") => {
    const kv = element("div", "", "kv");
    kv.append(element("span", label), element("b", value, cls));
    parent.append(kv);
  };
  if (daily) {
    const volText = daily.volume === null ? "Unavailable" : daily.volume.toLocaleString("en-US");
    addKv(overview, "24h Volume", volText);
    if (daily.volume !== null) {
      addKv(overview, "24h High / Low Vol", gpShort(daily.high_volume) + " / " + gpShort(daily.low_volume));
    }
    addKv(overview, "vs 24h Avg", pctShort(daily.change_pct), signClass(daily.change_pct));
    const basisLabels = {mid: "Latest mid vs 24h avg", high: "High side only", low: "Low side only"};
    const avgSummary = "High " + gpShort(daily.avg_high) + " · Low " + gpShort(daily.avg_low);
    addKv(overview, daily.basis ? basisLabels[daily.basis] : "24h Avg Prices", avgSummary);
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
          "warn-note Stale",
        ));
      }
    }
  }
  if (item.low.gp !== null && item.buy_limit !== null && item.buy_limit !== undefined) {
    addKv(overview, "Full-limit capital", gpCompact(item.low.gp * item.buy_limit) + " GP");
  }
  if (lastVisitBaseline) {
    const delta = computeVisitDelta(item, lastVisitBaseline.items[String(item.id)]);
    if (delta) {
      const primary = delta.priceDeltaGp !== null ?
        gpSigned(delta.priceDeltaGp) + " GP (" + pctShort(delta.priceDeltaPct) + ")" :
        "Vol " + pctShort(delta.volumeDeltaPct);
      const visitNote = element("small", "Since last check " + primary, signClass(delta.priceDeltaGp ?? delta.volumeDeltaPct));
      quotes.append(visitNote);
      addKv(overview, "Since last check", primary, signClass(delta.priceDeltaGp ?? delta.volumeDeltaPct));
      if (delta.priceDeltaGp !== null && delta.volumeDeltaPct !== null) {
        addKv(overview, "24h volume change", pctShort(delta.volumeDeltaPct), signClass(delta.volumeDeltaPct));
      }
    }
  }
  applyCtxTab();
  if (forceHistory || prevId !== item.id || loadedHistoryKey !== item.id + ":" + interval) {
    loadHistory(item.id, forceHistory);
  }
  renderItemAlerts();
}

function renderItemAlerts() {
  alertList.replaceChildren();
  if (selectedId === null) return;
  if (alertsUnavailable) {
    if (tabAlerts) tabAlerts.textContent = "Alerts";
    alertList.append(element("small", "Alerts temporarily unavailable. Trigger badges paused until next sync.", "Stale"));
    return;
  }
  const itemAlerts = alerts.filter(a => a.item_id === selectedId);
  if (tabAlerts) tabAlerts.textContent = itemAlerts.length ? "Alerts (" + itemAlerts.length + ")" : "Alerts";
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
    const focusedRow = focused?.closest ? focused.closest("tr") : null;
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
  const alertedItemIds = new Set(alerts.map(a => a.item_id));
  const effectiveScope = onlyPinned ? "watch" : scopeMode;
  const matches = items.filter(item => {
    if (effectiveScope === "watch" && !pins.includes(item.id)) return false;
    if (effectiveScope === "alerts" && !alertedItemIds.has(item.id)) return false;
    if (query && String(item.id) !== query && !item.name.toLowerCase().includes(query)) return false;
    return matchesFilters(item, filters);
  });
  if (sortKey && sortDir) {
    matches.sort(compareItems);
  } else if (query && /^\d+$/.test(query)) {
    matches.sort((a, b) => (String(a.id) === query ? -1 : String(b.id) === query ? 1 : 0));
  }
  updateSortButtons();
  if (watchCount) watchCount.textContent = String(pins.length);
  const triggered = alerts.filter(a => a.triggered).length;
  if (alertsTabCount) alertsTabCount.textContent = alertsUnavailable ? "!" : String(triggered);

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
    const pick = element("button", "", "pick");
    const spriteWrap = element("span", "", "sprite");
    spriteWrap.append(buildSpriteSvg(item));
    const textWrap = element("span", "", "item-text");
    const titleLine = element("span", item.name, "item-name");
    if (alerts.some(a => a.item_id === item.id && a.triggered)) {
      titleLine.append(element("span", "Alert", "badge"));
    }
    const subParts = ["#" + item.id];
    if (item.buy_limit !== null && item.buy_limit !== undefined) subParts.push("Limit " + gpCompact(item.buy_limit));
    const subLine = element("span", subParts.join(" · "), "item-sub");
    textWrap.append(titleLine, subLine);
    pick.append(spriteWrap, textWrap);
    pick.onclick = () => select(item);
    nameCell.append(pick);

    const lowCell = element("td", gpCompact(item.low.gp));
    const highCell = element("td", gpCompact(item.high.gp));
    const fresh = itemFreshness(item);
    const freshCell = element("td", "", "hide-xs");
    const freshTag = element("span", "", "fresh " + fresh.cls);
    freshTag.append(element("i", ""), fresh.text);
    freshCell.append(freshTag);

    if (tableView === "margins") {
      const m = item.metrics ? item.metrics.margin : null;
      const r = item.metrics ? item.metrics.roi_pct : null;
      row.append(
        pinCell,
        nameCell,
        lowCell,
        highCell,
        element("td", gpSignedCompact(m), signClass(m)),
        element("td", pctShort(r), signClass(r)),
        freshCell,
      );
    } else {
      const volCell = element("td", gpCompact(item.daily ? item.daily.volume : null));
      const chg = item.daily ? item.daily.change_pct : null;
      const chgCell = element("td", pctShort(chg), signClass(chg));
      row.append(pinCell, nameCell, lowCell, highCell, volCell, chgCell, freshCell);
    }
    rows.append(row);
  }
  const suffix = matches.length > visible.length ?
    " (showing " + (startIdx + 1).toLocaleString("en-US") + "–" +
    (startIdx + visible.length).toLocaleString("en-US") + ")" : "";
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
    } else if (effectiveScope === "watch" && !pins.length) {
      byId("empty").textContent = "No pins yet. Star an item in Opportunities.";
    } else if (effectiveScope === "alerts" && !alertedItemIds.size) {
      byId("empty").textContent = "No price alerts yet. Select an item and add an alert in its Alerts tab.";
    } else if (activeFilters > 0) {
      byId("empty").textContent = "No items match the current filters. Clear filters to see more.";
    } else {
      byId("empty").textContent = "No results. Try another name or item ID.";
    }
  }
  let current = null;
  if (initialItemId !== null) {
    current = items.find(item => item.id === initialItemId) || null;
    if (current) initialItemId = null;
  }
  if (!current) {
    current = popoutMode ?
      (items.find(item => item.id === selectedId) || items[0] || null) :
      (visible.find(item => item.id === selectedId) || visible[0] || null);
  }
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
  const params = new URLSearchParams(globalThis.location?.search || "");
  popoutMode = params.get("popout") === "1";
  const paramItem = parseOptionalNumber(params.get("item"));
  if (paramItem !== null && paramItem > 0) initialItemId = Math.floor(paramItem);
  if (popoutMode && document.body?.classList) {
    document.body.classList.add("popout-mode");
  }
  try {
    pins = await request("/pins");
  } catch {
    error.textContent = "Watchlist unavailable. Check local storage permissions and reload.";
    watch.disabled = true;
  }
  if (!scopeSetByUser && !watch.disabled && pins.length > 0 && !popoutMode) {
    scopeMode = "watch";
    onlyPinned = true;
  }
  if (watch.disabled || popoutMode) {
    scopeMode = "all";
    onlyPinned = false;
  }
  applyPreferencesToControls();
  applyCtxTab();
  await loadCatalogue();
  search.oninput = () => { page = 1; render(); };
  refresh.onclick = triggerRefresh;
  if (markCheckedBtn) markCheckedBtn.onclick = markChecked;
  const commitFilterUpdate = () => {
    applyFilterControls();
    savePreferences();
    page = 1;
    render();
  };
  const onFilterChange = () => {
    filters = {
      minVolume: parseOptionalNumber(filterMinVol?.value),
      minMargin: parseOptionalNumber(filterMinMargin?.value),
      minRoi: parseOptionalNumber(filterMinRoi?.value),
      maxCapital: parseOptionalNumber(filterMaxCapital?.value),
      recentOnly: Boolean(filterRecentOnly?.checked),
    };
    commitFilterUpdate();
  };
  for (const input of [filterMinVol, filterMinMargin, filterMinRoi, filterMaxCapital]) {
    if (input) input.oninput = onFilterChange;
  }
  if (filterRecentOnly) filterRecentOnly.onchange = onFilterChange;
  if (chipRecent) {
    chipRecent.onclick = () => {
      filters.recentOnly = !filters.recentOnly;
      commitFilterUpdate();
    };
  }
  if (chipRoi) {
    chipRoi.onclick = () => {
      filters.minRoi = filters.minRoi !== null && filters.minRoi >= 1 ? null : 1;
      commitFilterUpdate();
    };
  }
  if (chipVol) {
    chipVol.onclick = () => {
      filters.minVolume = filters.minVolume !== null && filters.minVolume >= 1000 ? null : 1000;
      commitFilterUpdate();
    };
  }
  if (filterClear) {
    filterClear.onclick = () => {
      filters = {minVolume: null, minMargin: null, minRoi: null, maxCapital: null, recentOnly: false};
      commitFilterUpdate();
    };
  }
  for (const [btn, tabName] of [[tabOverview, "overview"], [tabAlerts, "alerts"], [tabEvents, "events"]]) {
    if (btn) {
      btn.onclick = () => {
        ctxTab = tabName;
        applyCtxTab();
      };
    }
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
  if (fetchUpdatesBtn) {
    fetchUpdatesBtn.onclick = async () => {
      if (selectedId === null) return;
      const targetId = selectedId;
      fetchUpdatesBtn.disabled = true;
      if (updatesStatus) updatesStatus.textContent = "Fetching game updates…";
      try {
        const res = await request("/items/" + targetId + "/updates/fetch", "POST");
        if (selectedId !== targetId) return;
        if (!res.ok) {
          if (updatesStatus) updatesStatus.textContent = res.error || "Could not fetch game updates.";
        } else if (res.cached) {
          if (updatesStatus) {
            updatesStatus.textContent = "Up to date (cached · " + (res.source || "OSRS Wiki") + ")";
          }
        } else if (res.imported > 0) {
          if (updatesStatus) {
            updatesStatus.textContent =
              "Imported " + res.imported + " update" + (res.imported === 1 ? "" : "s") +
              " (" + (res.source || "OSRS Wiki") + ")";
          }
        } else {
          if (updatesStatus) {
            updatesStatus.textContent = "No new updates found (" + (res.source || "OSRS Wiki") + ")";
          }
        }
        loadedHistoryKey = "";
        await loadHistory(targetId);
      } catch {
        if (selectedId === targetId && updatesStatus) {
          updatesStatus.textContent = "Could not fetch game updates.";
        }
      } finally {
        fetchUpdatesBtn.disabled = false;
      }
    };
  }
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
  for (const [button, nextScope] of [[all, "all"], [watch, "watch"], [alertsTab, "alerts"]]) {
    if (!button) continue;
    button.onclick = () => {
      scopeMode = nextScope;
      onlyPinned = scopeMode === "watch";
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
