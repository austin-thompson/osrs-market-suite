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
      add(name) {
        classes.add(name);
      },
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

function createHarness(fetchImpl, initialStorage = {}, searchStr = "") {
  const elements = new Map();
  const store = new Map(Object.entries(initialStorage));
  const localStorage = {
    getItem: key => (store.has(key) ? store.get(key) : null),
    setItem: (key, val) => { store.set(key, String(val)); },
    removeItem: key => { store.delete(key); },
  };
  const getEl = id => {
    if (!elements.has(id)) {
      const node = makeNode(id === "per-page" ? "select" : "div");
      if (id === "per-page") node.value = "10";
      if (id === "chart") node.getBoundingClientRect = () => ({left: 0, width: 540});
      if (id.startsWith("sort-")) {
        const parent = makeNode("th");
        parent.append(node);
      }
      elements.set(id, node);
    }
    return elements.get(id);
  };
  const body = makeNode("body");

  const ctx = {
    console,
    URL,
    URLSearchParams,
    Date,
    Math,
    Number,
    String,
    Set,
    Array,
    Object,
    Promise,
    Error,
    JSON,
    encodeURIComponent,
    localStorage,
    location: {search: searchStr},
    setInterval: () => 0,
    fetch: fetchImpl,
    document: {
      body,
      getElementById: getEl,
      createElement: tag => makeNode(tag),
      createElementNS: (_ns, tag) => makeNode(tag),
      querySelectorAll: () => [],
      activeElement: body,
    },
  };
  vm.runInNewContext(marketJsBody, ctx);
  ctx.__eval = expr => vm.runInContext(expr, ctx);
  ctx.__getEl = getEl;
  ctx.__storage = store;
  ctx.__body = body;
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
  assert.match(collectText(h.__getEl("ctx-overview")), /24h Volume Unavailable/);
  assert.doesNotMatch(collectText(h.__getEl("quotes")), /24h Volume Unavailable/);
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

test("watchlist-first default and persistent preferences survive reload", async () => {
  const baseFetch = async reqPath => {
    if (reqPath === "/pins") return {ok: true, json: async () => [4151]};
    if (reqPath === "/catalogue") {
      return {ok: true, json: async () => ({
        mode: "live", source: "OSRS Wiki", collected: 1800000000, daily_collected: 1800000000,
        daily_error: null, last_error: null, now: 1800000060, threshold: 900,
        items: [sampleItem(), sampleItem({id: 11840, name: "Dragon boots"})],
      })};
    }
    if (reqPath === "/alerts") return {ok: true, json: async () => ({alerts: [], triggered_count: 0})};
    if (reqPath.includes("/history")) return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, buckets: []})};
    if (reqPath.includes("/events")) return {ok: true, json: async () => ({events: []})};
    throw new Error("Unexpected request: " + reqPath);
  };

  // First visit with pins defaults to Watchlist view
  const h1 = createHarness(baseFetch);
  await h1.__eval("start()");
  assert.equal(h1.__eval("onlyPinned"), true);
  assert.equal(h1.__getEl("watch").getAttribute("aria-pressed"), "true");
  assert.match(h1.__getEl("count").textContent, /^1 item/);

  // Explicit user preferences persist and reload cleanly
  const savedPrefs = JSON.stringify({
    onlyPinned: false,
    tableView: "margins",
    sortKey: "roi",
    sortDir: -1,
    pageSize: 50,
    interval: "6h",
    chartRange: "7d",
    filters: {minVolume: 500, minMargin: 10000, minRoi: 1.0, maxCapital: 2000000, recentOnly: true},
  });
  const h2 = createHarness(baseFetch, {"osrs-market-prefs-v1": savedPrefs});
  await h2.__eval("start()");
  assert.equal(h2.__eval("onlyPinned"), false);
  assert.equal(h2.__eval("tableView"), "margins");
  assert.equal(h2.__eval("sortKey"), "roi");
  assert.equal(h2.__eval("sortDir"), -1);
  assert.equal(h2.__eval("pageSize"), 50);
  assert.equal(h2.__eval("interval"), "6h");
  assert.equal(h2.__eval("chartRange"), "7d");
  assert.equal(h2.__getEl("filters-summary").textContent, "Filters (5 active)");
});

test("changes since last visit highlights movers, ignores stale quotes, and clears on markChecked", async () => {
  const prevVisit = JSON.stringify({
    savedAt: 1799990000,
    items: {
      "4151": {high: 1400000, low: 1350000, volume: 400},
      "11840": {high: 100000, low: 95000, volume: 500},
    },
  });
  const h = createHarness(async reqPath => {
    if (reqPath === "/catalogue") {
      return {ok: true, json: async () => ({
        mode: "live", source: "OSRS Wiki", collected: 1800000000, daily_collected: 1800000000,
        daily_error: null, last_error: null, now: 1800000800, threshold: 900,
        items: [
          sampleItem(),
          sampleItem({
            id: 11840, name: "Dragon boots",
            high: {gp: 200000, traded: 1799990000, seconds: 10800, status: "Stale"},
            low: {gp: 190000, traded: 1799990000, seconds: 10800, status: "Stale"},
            daily: {volume: 500, high_volume: 250, low_volume: 250, avg_high: 100000, avg_low: 95000, change_pct: null, basis: null},
          }),
        ],
      })};
    }
    if (reqPath === "/alerts") return {ok: true, json: async () => ({alerts: [], triggered_count: 0})};
    if (reqPath.includes("/history")) return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, buckets: []})};
    if (reqPath.includes("/events")) return {ok: true, json: async () => ({events: []})};
    throw new Error("Unexpected request: " + reqPath);
  }, {"osrs-market-visit-v1": prevVisit});

  await h.__eval("loadCatalogue()");
  assert.equal(h.__getEl("visit-bar").hidden, false);
  const barText = collectText(h.__getEl("visit-movers"));
  assert.match(barText, /Since last check \(3h 0m ago\)/);
  assert.match(barText, /Abyssal whip \+7\.3%/);
  assert.doesNotMatch(barText, /Dragon boots/);
  assert.match(collectText(h.__getEl("quotes")), /Since last check \+100,000 GP \(\+7\.3%\)/);

  h.__eval("markChecked()");
  assert.equal(h.__getEl("visit-bar").hidden, true);
  assert.ok(h.__storage.has("osrs-market-visit-v1"));
});

test("opportunity filtering excludes non-matching items and updates empty state", async () => {
  const h = createHarness(async reqPath => {
    if (reqPath === "/catalogue") {
      return {ok: true, json: async () => ({
        mode: "live", source: "OSRS Wiki", collected: 1800000000, daily_collected: 1800000000,
        daily_error: null, last_error: null, now: 1800000060, threshold: 900,
        items: [
          sampleItem(),
          sampleItem({
            id: 560, name: "Death rune",
            high: {gp: 200, traded: 1800000000, seconds: 60, status: "Recent"},
            low: {gp: 190, traded: 1800000000, seconds: 60, status: "Stale"},
            daily: {volume: 50000, high_volume: 25000, low_volume: 25000, avg_high: 195, avg_low: 185, change_pct: 2.5, basis: "high"},
            metrics: {tax: 4, tax_exempt: false, tax_capped: false, margin: 6, roi_pct: 3.16, max_profit: 150000},
          }),
        ],
      })};
    }
    if (reqPath === "/alerts") return {ok: true, json: async () => ({alerts: [], triggered_count: 0})};
    if (reqPath.includes("/history")) return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, buckets: []})};
    if (reqPath.includes("/events")) return {ok: true, json: async () => ({events: []})};
    throw new Error("Unexpected request: " + reqPath);
  });

  await h.__eval("loadCatalogue()");
  h.__eval(`filters = {minVolume: 500, minMargin: 10000, minRoi: 1.0, maxCapital: 1500000, recentOnly: true}; applyFilterControls(); render();`);
  assert.match(h.__getEl("count").textContent, /^1 item/);
  assert.match(collectText(h.__getEl("rows")), /Abyssal whip/);
  assert.doesNotMatch(collectText(h.__getEl("rows")), /Death rune/);

  h.__eval(`filters.minMargin = 9999999; applyFilterControls(); render();`);
  assert.match(h.__getEl("empty").textContent, /No items match the current filters/);
});

test("chart date range filtering, hover readout, and in-range event context", () => {
  const h = createHarness(async () => {
    throw new Error("No network expected");
  });
  const nowTs = 1800000000;
  const history = {
    interval: "1h",
    collected: nowTs,
    error: null,
    buckets: [
      {timestamp: nowTs - 10 * 86400, avg_high: 1300000, avg_low: 1250000, high_volume: 100, low_volume: 80},
      {timestamp: nowTs - 12 * 3600, avg_high: 1450000, avg_low: 1400000, high_volume: 200, low_volume: 150},
      {timestamp: nowTs, avg_high: 1500000, avg_low: 1450000, high_volume: 300, low_volume: 250},
    ],
  };
  const events = [
    {id: 1, title: "Combat Rebalance", source_url: "https://oldschool.runescape.com/news/1", stage: "update", published_at: nowTs - 12 * 3600},
    {id: 2, title: "Old Poll", source_url: "https://oldschool.runescape.com/news/2", stage: "poll", published_at: nowTs - 10 * 86400},
  ];

  h.__eval(`chartRange = "24h";`);
  h.__eval(`renderChart(${JSON.stringify(history)}, ${JSON.stringify(events)})`);
  assert.match(h.__getEl("history-meta").textContent, /2 buckets · High vol 500 · Low vol 400 · 1 event in range/);
  assert.match(collectText(h.__getEl("event-list")), /in chart/);

  // Simulate hovering near the left side of the 24h range (the bucket with Combat Rebalance)
  h.__getEl("chart").onmousemove({clientX: 10});
  assert.match(h.__getEl("chart-hover").textContent, /High 1,450,000 · Low 1,400,000 · Vol 350 · Event: \[update\] Combat Rebalance/);

  h.__getEl("chart").onmouseleave();
  assert.match(h.__getEl("chart-hover").textContent, /Hover chart to inspect/);
});

test("index.html hides [hidden] flex containers and labels Acknowledge changes", () => {
  const html = fs.readFileSync(path.join(marketDir, "index.html"), "utf8");
  assert.match(html, /\[hidden\]\s*\{\s*display:\s*none\s*!important\s*\}/);
  assert.match(html, /id="mark-checked"[^>]*>Acknowledge changes<\/button>/);
});

test("v0.7.0 alerts scope tab, quick filter chips, contextual tabs, and popout URL mode", async () => {
  const fetchStub = async reqPath => {
    if (reqPath === "/pins") return {ok: true, json: async () => [4151]};
    if (reqPath === "/catalogue") {
      return {ok: true, json: async () => ({
        mode: "live", source: "OSRS Wiki", collected: 1800000000, daily_collected: 1800000000,
        daily_error: null, last_error: null, now: 1800000060, threshold: 900,
        items: [
          sampleItem(),
          sampleItem({
            id: 11840, name: "Dragon boots",
            high: {gp: 162300, traded: 1800000000, seconds: 60, status: "Recent"},
            low: {gp: 157430, traded: 1800000000, seconds: 60, status: "Recent"},
            daily: {volume: 1560, high_volume: 850, low_volume: 710, avg_high: 160000, avg_low: 155000, change_pct: 1.4, basis: "mid"},
            metrics: {tax: 3246, tax_exempt: false, tax_capped: false, margin: 1624, roi_pct: 1.03, max_profit: 113680},
          }),
        ],
      })};
    }
    if (reqPath === "/alerts") {
      return {ok: true, json: async () => ({
        alerts: [{id: 1, item_id: 11840, side: "high", direction: "above", threshold_gp: 160000, triggered: true, status: "Triggered", reason: null}],
        triggered_count: 1,
      })};
    }
    if (reqPath.includes("/history")) return {ok: true, json: async () => ({interval: "1h", collected: 1800000000, error: null, buckets: []})};
    if (reqPath.includes("/events")) return {ok: true, json: async () => ({events: []})};
    throw new Error("Unexpected request: " + reqPath);
  };

  // Normal mode: test Alerts scope tab, quick filter chip, and contextual tabs
  const h = createHarness(fetchStub);
  await h.__eval("start()");
  h.__getEl("alerts-tab").onclick();
  assert.equal(h.__eval("scopeMode"), "alerts");
  assert.match(h.__getEl("count").textContent, /^1 item/);
  assert.match(collectText(h.__getEl("rows")), /Dragon boots/);
  assert.doesNotMatch(collectText(h.__getEl("rows")), /Abyssal whip/);

  // Quick filter chip toggles Vol >= 1000
  h.__getEl("all").onclick();
  h.__getEl("chip-vol").onclick();
  assert.equal(h.__eval("filters.minVolume"), 1000);
  assert.equal(h.__getEl("chip-vol").getAttribute("aria-pressed"), "true");
  assert.match(h.__getEl("count").textContent, /^1 item/);

  // Contextual tabs toggle inspector panes
  h.__getEl("tab-alerts").onclick();
  assert.equal(h.__getEl("ctx-overview").hidden, true);
  assert.equal(h.__getEl("ctx-alerts").hidden, false);
  assert.equal(h.__getEl("ctx-events").hidden, true);

  // Popout URL mode (?item=11840&popout=1) selects target item, sets window title, and adds popout-mode class
  const pop = createHarness(fetchStub, {}, "?item=11840&popout=1");
  await pop.__eval("start()");
  assert.equal(pop.__body.classList.contains("popout-mode"), true);
  assert.equal(pop.__eval("selectedId"), 11840);
  assert.equal(pop.__getEl("name").textContent, "Dragon boots");
  assert.equal(pop.document.title, "Dragon boots · OSRS Market");
  assert.ok(pop.__getEl("detail-sprite").children.length > 0);
});

test("Game Updates tab fetches updates, renders source and summary, and updates status", async () => {
  let fetchedUpdates = false;
  const fetchStub = async (reqPath, opts) => {
    if (reqPath === "/catalogue") {
      return {
        ok: true,
        json: async () => ({
          mode: "offline",
          source: "Simulated",
          now: 1800000000,
          collected: 1799999970,
          stale_after: 900,
          items: [
            {
              id: 12926,
              name: "Toxic blowpipe",
              buy_limit: 8,
              high: {gp: 3200000, status: "Recent", seconds: 60, traded: 1799999940},
              low: {gp: 3150000, status: "Recent", seconds: 60, traded: 1799999940},
              metrics: {margin: 0, roi_pct: 0, tax: 64000, net_margin: -14000, max_profit: -112000},
              daily: {volume: 110, change_pct: 1.5, basis: "high"},
            },
          ],
        }),
      };
    }
    if (reqPath === "/pins" || reqPath === "/alerts") return {ok: true, json: async () => []};
    if (reqPath.includes("/history")) {
      return {
        ok: true,
        json: async () => ({
          collected: 1800000000,
          buckets: [
            {timestamp: 1799990000, avg_high: 3200000, avg_low: 3150000, high_volume: 10, low_volume: 8},
            {timestamp: 1800000000, avg_high: 3210000, avg_low: 3160000, high_volume: 12, low_volume: 9},
          ],
          total_high_volume: 22,
          total_low_volume: 17,
        }),
      };
    }
    if (reqPath === "/items/12926/updates/fetch" && opts && opts.method === "POST") {
      fetchedUpdates = true;
      return {
        ok: true,
        json: async () => ({ok: true, cached: false, source: "OSRS Wiki", imported: 1, total: 1}),
      };
    }
    if (reqPath.includes("/events")) {
      return {
        ok: true,
        json: async () => ({
          events: fetchedUpdates
            ? [
                {
                  id: 1,
                  title: "Equipment Rebalancing",
                  source_url: "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalancing",
                  stage: "update",
                  published_at: 1799995000,
                  summary: "Ranged attack reduced.",
                  source_label: "OSRS Wiki",
                },
              ]
            : [],
        }),
      };
    }
    return {ok: true, json: async () => ({})};
  };

  const h = createHarness(fetchStub);
  await h.__eval("start()");
  await h.__eval("loadHistory(12926, true)");
  assert.equal(h.__getEl("tab-events").textContent, "Game Updates");
  assert.match(collectText(h.__getEl("event-list")), /No game updates linked/);

  await h.__getEl("fetch-updates-btn").onclick();
  assert.match(h.__getEl("updates-status").textContent, /Imported 1 update \(OSRS Wiki\)/);
  assert.equal(h.__getEl("tab-events").textContent, "Game Updates (1)");
  const listText = collectText(h.__getEl("event-list"));
  assert.match(listText, /OSRS Wiki/);
  assert.match(listText, /Equipment Rebalancing/);
  assert.match(listText, /Ranged attack reduced/);
  assert.match(listText, /Hide/);
});
