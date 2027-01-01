import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";
import vm from "node:vm";

const marketDir = path.dirname(fileURLToPath(import.meta.url));
const marketJsSource = fs.readFileSync(path.join(marketDir, "market.js"), "utf8");
const marketJsBody = marketJsSource.replace(/\nstart\(\)\.catch[\s\S]*$/, "\n");

function makeNode(tag = "div") {
  const attrs = new Map();
  const classes = new Set();
  const node = {
    tagName: tag.toUpperCase(),
    textContent: "",
    value: "",
    hidden: false,
    disabled: false,
    open: false,
    dataset: {},
    children: [],
    parentElement: null,
    classList: {
      toggle(name, force) {
        if (force === undefined) {
          if (classes.has(name)) classes.delete(name);
          else classes.add(name);
        } else if (force) {
          classes.add(name);
        } else {
          classes.delete(name);
        }
      },
      contains(name) {
        return classes.has(name);
      },
    },
    get className() {
      return [...classes].join(" ");
    },
    set className(val) {
      classes.clear();
      for (const part of String(val || "").split(/\s+/).filter(Boolean)) classes.add(part);
    },
    setAttribute(name, val) {
      attrs.set(name, String(val));
    },
    getAttribute(name) {
      return attrs.has(name) ? attrs.get(name) : null;
    },
    append(...items) {
      for (const item of items) {
        if (item && typeof item === "object") {
          item.parentElement = node;
          node.children.push(item);
        } else if (item !== null && item !== undefined) {
          node.children.push(String(item));
        }
      }
    },
    replaceChildren(...items) {
      node.children = [];
      node.append(...items);
    },
    querySelector(selector) {
      if (selector.startsWith(".")) {
        const cls = selector.slice(1);
        return findNode(node, n => n.classList?.contains(cls));
      }
      return null;
    },
    focus() {},
  };
  return node;
}

function findNode(root, predicate) {
  for (const child of root.children || []) {
    if (!child || typeof child !== "object") continue;
    if (predicate(child)) return child;
    const nested = findNode(child, predicate);
    if (nested) return nested;
  }
  return null;
}

function collectText(node) {
  const parts = [];
  if (node.textContent) parts.push(node.textContent);
  for (const child of node.children || []) {
    if (typeof child === "string") parts.push(child);
    else if (child && typeof child === "object") parts.push(collectText(child));
  }
  return parts.join(" ");
}

function createHarness(fetchImpl) {
  const elements = new Map();
  const getEl = id => {
    if (!elements.has(id)) {
      const node = makeNode(id === "per-page" ? "select" : "div");
      if (id === "per-page") node.value = "10";
      if (id.startsWith("sort-")) {
        const parent = makeNode("th");
        parent.append(node);
      }
      elements.set(id, node);
    }
    return elements.get(id);
  };

  const ctx = {
    console,
    URL,
    Date,
    Math,
    Number,
    String,
    Set,
    Array,
    Object,
    Promise,
    Error,
    encodeURIComponent,
    setInterval: () => 0,
    fetch: fetchImpl,
    document: {
      getElementById: getEl,
      createElement: tag => makeNode(tag),
      createElementNS: (_ns, tag) => makeNode(tag),
      querySelectorAll: () => [],
      activeElement: makeNode("body"),
    },
  };
  vm.runInNewContext(marketJsBody, ctx);
  ctx.__eval = expr => vm.runInContext(expr, ctx);
  ctx.__getEl = getEl;
  return ctx;
}

function sampleItem(overrides = {}) {
  return {
    id: 4151,
    name: "Abyssal whip",
    buy_limit: 70,
    high: {gp: 1500000, traded: 1800000000, seconds: 60, status: "Recent"},
    low: {gp: 1450000, traded: 1800000000, seconds: 60, status: "Recent"},
    daily: {
      volume: 800,
      high_volume: 420,
      low_volume: 380,
      avg_high: 1490000,
      avg_low: 1440000,
      change_pct: 0.68,
      basis: "mid",
    },
    metrics: {
      tax: 30000,
      tax_exempt: false,
      tax_capped: false,
      margin: 20000,
      roi_pct: 1.38,
      max_profit: 1400000,
    },
    ...overrides,
  };
}

test("rapid chart interval switching ignores stale responses", async () => {
  const pending = new Map();
  const h = createHarness(async reqPath => {
    if (reqPath.includes("/history?interval=5m")) {
      return new Promise(resolve => {
        pending.set("5m", () => resolve({ok: true, json: async () => ({
          interval: "5m", collected: 1800000000, error: null,
          total_high_volume: 10, total_low_volume: 5,
          buckets: [{timestamp: 1800000000, avg_high: 1500000, avg_low: 1450000, high_volume: 10, low_volume: 5}],
        })}));
      });
    }
    if (reqPath.includes("/history?interval=6h")) {
      return {ok: true, json: async () => ({
        interval: "6h", collected: 1800000000, error: null,
        total_high_volume: 100, total_low_volume: 50,
        buckets: [{timestamp: 1800000000, avg_high: 1510000, avg_low: 1460000, high_volume: 100, low_volume: 50}],
      })};
    }
    if (reqPath.includes("/events")) {
      return {ok: true, json: async () => ({events: []})};
    }
    throw new Error("Unexpected request: " + reqPath);
  });

  const renderedIntervals = [];
  h.__eval(`
    const _origRenderChart = renderChart;
    renderChart = (history, events) => {
      globalThis.__renderedIntervals.push(history.interval);
      return _origRenderChart(history, events);
    };
  `);
  h.__renderedIntervals = renderedIntervals;

  // Scenario A: already on 1h -> click 5m (slow) -> click back to 1h -> 5m resolves late
  h.__eval(`selectedId = 4151; interval = "1h"; loadedHistoryKey = "4151:1h";`);
  h.__eval(`interval = "5m";`);
  const slow5m = h.__eval(`loadHistory(4151)`);
  h.__eval(`interval = "1h";`);
  await h.__eval(`loadHistory(4151)`);
  pending.get("5m")();
  await slow5m;
  assert.equal(h.__eval("loadedHistoryKey"), "4151:1h");
  assert.deepEqual(renderedIntervals, []);

  // Scenario B: on 1h -> click 5m (slow) -> click 6h (fast) -> 5m resolves late
  h.__eval(`interval = "5m";`);
  const slow5mAgain = h.__eval(`loadHistory(4151)`);
  h.__eval(`interval = "6h";`);
  await h.__eval(`loadHistory(4151)`);
  pending.get("5m")();
  await slow5mAgain;
  assert.equal(h.__eval("loadedHistoryKey"), "4151:6h");
  assert.deepEqual(renderedIntervals, ["6h"]);
});

test("alert polling failure suppresses outdated triggers and recovers on next sync", async () => {
  let failAlerts = false;
  const h = createHarness(async reqPath => {
    if (reqPath === "/catalogue") {
      return {ok: true, json: async () => ({
        mode: "live", source: "OSRS Wiki", collected: 1800000000, daily_collected: 1800000000,
        daily_error: null, last_error: null, now: 1800000060, threshold: 900,
        items: [sampleItem()],
      })};
    }
    if (reqPath === "/alerts") {
      if (failAlerts) return {ok: false, status: 503};
      return {ok: true, json: async () => ({
        alerts: [{id: 1, item_id: 4151, side: "high", direction: "above", threshold_gp: 1400000, triggered: true, status: "Triggered", reason: null}],
        triggered_count: 1,
      })};
    }
    if (reqPath.includes("/history")) {
      return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, total_high_volume: 10, total_low_volume: 5, buckets: []})};
    }
    if (reqPath.includes("/events")) {
      return {ok: true, json: async () => ({events: []})};
    }
    throw new Error("Unexpected request: " + reqPath);
  });

  await h.__eval("loadCatalogue()");
  assert.match(h.__getEl("count").textContent, /1 alert triggered/);
  assert.match(collectText(h.__getEl("rows")), /Alert/);

  // Alerts endpoint fails: stale trigger must be cleared and marked unavailable
  failAlerts = true;
  await h.__eval("loadCatalogue()");
  assert.equal(h.__eval("alerts.length"), 0);
  assert.equal(h.__eval("alertsUnavailable"), true);
  assert.match(h.__getEl("count").textContent, /Alerts unavailable/);
  assert.doesNotMatch(collectText(h.__getEl("rows")), /Alert/);
  assert.match(collectText(h.__getEl("alert-list")), /Alerts temporarily unavailable/);

  // Recovery restores alerts cleanly
  failAlerts = false;
  await h.__eval("loadAlerts()");
  assert.equal(h.__eval("alertsUnavailable"), false);
  assert.match(h.__getEl("count").textContent, /1 alert triggered/);
});

test("failed 24h refresh labels cached daily metrics and omitted items show unavailable", async () => {
  let payload = {
    mode: "live", source: "OSRS Wiki", collected: 1800004000, daily_collected: 1800000000,
    daily_error: "Timed out contacting OSRS Wiki", last_error: null, now: 1800004200, threshold: 900,
    items: [sampleItem()],
  };
  const h = createHarness(async reqPath => {
    if (reqPath === "/catalogue") return {ok: true, json: async () => payload};
    if (reqPath === "/alerts") return {ok: true, json: async () => ({alerts: [], triggered_count: 0})};
    if (reqPath.includes("/history")) return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, total_high_volume: 0, total_low_volume: 0, buckets: []})};
    if (reqPath.includes("/events")) return {ok: true, json: async () => ({events: []})};
    throw new Error("Unexpected request: " + reqPath);
  });

  await h.__eval("loadCatalogue()");
  assert.match(h.__getEl("error").textContent, /24h metrics refresh failed:.*Showing cached 24h data \(1h 10m old\)/);
  assert.match(collectText(h.__getEl("quotes")), /Cached 24h data · 1h 10m old \(refresh failed\)/);

  // Successful 24h update clears warning; item omitted from 24h response shows Unavailable
  payload = {
    ...payload,
    daily_collected: 1800004200,
    daily_error: null,
    items: [sampleItem({
      daily: {volume: null, high_volume: null, low_volume: null, avg_high: null, avg_low: null, change_pct: null, basis: null},
    })],
  };
  await h.__eval("loadCatalogue()");
  assert.equal(h.__getEl("error").textContent, "");
  assert.match(collectText(h.__getEl("quotes")), /24h Volume Unavailable/);
  assert.doesNotMatch(collectText(h.__getEl("quotes")), /Cached 24h data/);
});

test("isSafeOfficialUrl only allows official HTTPS hosts", () => {
  const h = createHarness(async () => {
    throw new Error("No network expected");
  });
  assert.equal(h.__eval(`isSafeOfficialUrl("https://oldschool.runescape.com/news")`), true);
  assert.equal(h.__eval(`isSafeOfficialUrl("https://oldschool.runescape.wiki/w/Update")`), true);
  assert.equal(h.__eval(`isSafeOfficialUrl("http://oldschool.runescape.com/news")`), false);
  assert.equal(h.__eval(`isSafeOfficialUrl("javascript:alert(1)")`), false);
  assert.equal(h.__eval(`isSafeOfficialUrl("https://evil.example/news")`), false);
});
