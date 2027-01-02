import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";
import vm from "node:vm";

const marketDir = path.dirname(fileURLToPath(import.meta.url));
const portfolioJs = fs.readFileSync(path.join(marketDir, "portfolio.js"), "utf8");

function makeNode(tag = "div") {
  const attrs = new Map();
  const classes = new Set();
  const listeners = new Map();
  const node = {
    tagName: tag.toUpperCase(),
    textContent: "",
    value: "",
    checked: false,
    hidden: false,
    disabled: false,
    dataset: {},
    children: [],
    classList: {
      add: c => classes.add(c),
      toggle: (c, force) => {
        if (force === undefined) classes.has(c) ? classes.delete(c) : classes.add(c);
        else if (force) classes.add(c);
        else classes.delete(c);
      },
      contains: c => classes.has(c),
    },
    get className() {
      return [...classes].join(" ");
    },
    set className(val) {
      classes.clear();
      for (const p of String(val || "").split(/\s+/).filter(Boolean)) classes.add(p);
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: k => (attrs.has(k) ? attrs.get(k) : null),
    addEventListener: (ev, fn) => {
      if (!listeners.has(ev)) listeners.set(ev, []);
      listeners.get(ev).push(fn);
    },
    dispatchEvent: ev => {
      for (const fn of listeners.get(ev.type) || []) fn(ev);
    },
    append(...items) {
      for (const item of items) {
        if (item !== null && item !== undefined) node.children.push(item);
      }
    },
    replaceChildren(...items) {
      node.children = [];
      node.append(...items);
    },
    reset() {},
  };
  return node;
}

function collectText(node) {
  if (!node) return "";
  if (typeof node === "string") return node;
  let out = node.textContent || "";
  for (const ch of node.children || []) out += " " + collectText(ch);
  return out;
}

const SAMPLE_PORTFOLIO = {
  mode: "offline",
  profile: {id: 1, name: "Default"},
  tags: [
    {id: 1, name: "Long-term"},
    {id: 2, name: "Upcoming update"},
  ],
  investments: {
    summary: {
      open_count: 2,
      closed_count: 0,
      capital_deployed_gp: 28_600_000,
      unknown_cost_count: 1,
      realized_pnl_gp: 0,
      total_ge_tax_gp: 0,
      instant: {market_value_gp: 33_000_000, unrealized_pnl_gp: 700_000, unrealized_roi_pct: 2.45, valued_count: 2, unvalued_count: 0},
      patient: {market_value_gp: 34_100_000, unrealized_pnl_gp: 1_550_000, unrealized_roi_pct: 5.42, valued_count: 2, unvalued_count: 0},
    },
    positions: [
      {
        id: 1,
        item_id: 4151,
        item_name: "Abyssal whip",
        category: "investment",
        status: "open",
        open_qty: 20,
        avg_cost_gp: 1_430_000,
        cost_basis_known: true,
        breakeven_gp: 1_459_184,
        target_sell_gp: 1_650_000,
        notes: "Hold",
        tags: [
          {id: 1, name: "Long-term"},
          {id: 2, name: "Upcoming update"},
        ],
        realized_pnl_gp: 0,
        total_ge_tax_gp: 0,
        holding_seconds: 86400,
        valuation: {
          instant: {quote_gp: 1_495_200, quote_status: "Recent", net_value_gp: 29_305_920, unrealized_pnl_gp: 705_920, unrealized_roi_pct: 2.47},
          patient: {quote_gp: 1_538_400, quote_status: "Recent", net_value_gp: 30_152_640, unrealized_pnl_gp: 1_552_640, unrealized_roi_pct: 5.43},
        },
        transactions: [
          {id: 1, side: "buy", quantity: 20, unit_price_gp: 1_430_000, ge_tax_gp: 0, occurred_at: 1800000000, realized_pnl_gp: null},
        ],
      },
      {
        id: 2,
        item_id: 11840,
        item_name: "Dragon boots",
        category: "investment",
        status: "open",
        open_qty: 25,
        avg_cost_gp: null,
        cost_basis_known: false,
        breakeven_gp: null,
        target_sell_gp: null,
        notes: "",
        tags: [{id: 1, name: "Long-term"}],
        realized_pnl_gp: null,
        total_ge_tax_gp: 0,
        holding_seconds: 86400,
        valuation: {
          instant: {quote_gp: 157_430, quote_status: "Stale", net_value_gp: 3_857_050, unrealized_pnl_gp: null, unrealized_roi_pct: null},
          patient: {quote_gp: 162_300, quote_status: "Recent", net_value_gp: 3_976_350, unrealized_pnl_gp: null, unrealized_roi_pct: null},
        },
        transactions: [
          {id: 2, side: "buy", quantity: 25, unit_price_gp: null, ge_tax_gp: 0, occurred_at: 1800000000, realized_pnl_gp: null},
        ],
      },
    ],
  },
  flips: {
    summary: {
      open_count: 0,
      closed_count: 1,
      capital_deployed_gp: 0,
      unknown_cost_count: 0,
      realized_pnl_gp: 120_000,
      total_ge_tax_gp: 90_000,
      instant: {market_value_gp: 0, unrealized_pnl_gp: 0, unrealized_roi_pct: null, valued_count: 0, unvalued_count: 0},
      patient: {market_value_gp: 0, unrealized_pnl_gp: 0, unrealized_roi_pct: null, valued_count: 0, unvalued_count: 0},
    },
    positions: [],
  },
};

function createHarness(initialStorage = {}, searchStr = "") {
  const elements = new Map();
  const store = new Map(Object.entries(initialStorage));
  const localStorage = {
    getItem: k => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
    removeItem: k => store.delete(k),
  };
  const body = makeNode("body");
  const document = {
    body,
    getElementById: id => {
      if (!elements.has(id)) elements.set(id, makeNode("div"));
      return elements.get(id);
    },
    createElement: tag => makeNode(tag),
  };
  const fetch = async url => {
    if (url === "/portfolio") return {ok: true, json: async () => SAMPLE_PORTFOLIO};
    return {ok: true, json: async () => ({items: []})};
  };
  const win = {
    location: {search: searchStr},
    localStorage,
    document,
    fetch,
    URLSearchParams,
    Event: class Event {
      constructor(type) {
        this.type = type;
      }
    },
  };
  win.window = win;
  const ctx = vm.createContext(win);
  vm.runInContext(portfolioJs, ctx);
  return {win, elements, store, body};
}

test("Portfolio layout reorder, collapse and valuation mode persist across reloads", async () => {
  const h = createHarness();
  h.win.osrsPortfolio.openTab("portfolio");
  await new Promise(r => setImmediate(r));

  assert.equal(h.body.classList.contains("portfolio-mode"), true);
  assert.deepEqual(Array.from(h.win.osrsPortfolio.getLayout().order), ["investments", "bank", "flips"]);

  // Move flips up and collapse bank.
  h.win.osrsPortfolio.moveSection("flips", -1);
  h.win.osrsPortfolio.toggleSection("bank");
  h.win.osrsPortfolio.setValuationMode("patient");

  const saved = Object.fromEntries(h.store.entries());
  const h2 = createHarness(saved);
  await new Promise(r => setImmediate(r));

  assert.deepEqual(Array.from(h2.win.osrsPortfolio.getLayout().order), ["investments", "flips", "bank"]);
  assert.equal(h2.win.osrsPortfolio.getLayout().collapsed.bank, true);
  assert.equal(h2.win.osrsPortfolio.getLayout().valuation, "patient");

  const sectionsText = collectText(h2.elements.get("pf-sections"));
  assert.match(sectionsText, /Abyssal whip/);
  assert.match(sectionsText, /Long-term/);
  assert.match(sectionsText, /\+1/);
  assert.match(sectionsText, /Unknown cost/);
  assert.match(sectionsText, /\+5\.43%/);
});

test("Popout mode stays on Market tab even if Portfolio was last active", () => {
  const h = createHarness({osrs_active_tab_v1: "portfolio"}, "?item=4151&popout=1");
  assert.equal(h.body.classList.contains("portfolio-mode"), false);
  h.win.osrsPortfolio.openTab("portfolio");
  assert.equal(h.body.classList.contains("portfolio-mode"), false);
});
