/* Portfolio dashboard client for OSRS Market Suite (v0.9.0). */
(function () {
  "use strict";

  const LAYOUT_KEY = "osrs_portfolio_layout_v1";
  const TAB_KEY = "osrs_active_tab_v1";
  const DEFAULT_ORDER = ["investments", "bank", "flips"];

  const byId = id => document.getElementById(id);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  };

  function gpCompact(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    const abs = Math.abs(value);
    const sign = value < 0 ? "-" : "";
    if (abs >= 1e9) return sign + (abs / 1e9).toFixed(2) + "B";
    if (abs >= 1e6) return sign + (abs / 1e6).toFixed(2) + "M";
    if (abs >= 1e4) return sign + (abs / 1e3).toFixed(1) + "K";
    return value.toLocaleString("en-US");
  }

  function gpSigned(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return "—";
    return (value > 0 ? "+" : "") + gpCompact(value);
  }

  function pctSigned(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return "";
    return (value > 0 ? "+" : "") + Number(value).toFixed(2) + "%";
  }

  function signClass(value) {
    if (value === null || value === undefined || value === 0) return "";
    return value > 0 ? "pos" : "neg";
  }

  function formatDuration(seconds) {
    if (seconds === null || seconds === undefined) return "—";
    if (seconds < 3600) return Math.max(1, Math.round(seconds / 60)) + "m";
    if (seconds < 86400) return (seconds / 3600).toFixed(1) + "h";
    return (seconds / 86400).toFixed(1) + "d";
  }

  function formatUtc(ts) {
    if (ts === null || ts === undefined) return "—";
    return new Date(ts * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC";
  }

  function loadLayout() {
    const fallback = {
      order: [...DEFAULT_ORDER],
      collapsed: {},
      valuation: "instant",
      showTags: true,
    };
    try {
      const raw = localStorage.getItem(LAYOUT_KEY);
      if (!raw) return fallback;
      const parsed = JSON.parse(raw);
      const order = Array.isArray(parsed.order)
        ? parsed.order.filter(k => DEFAULT_ORDER.includes(k))
        : [];
      for (const key of DEFAULT_ORDER) {
        if (!order.includes(key)) order.push(key);
      }
      return {
        order,
        collapsed: parsed.collapsed && typeof parsed.collapsed === "object" ? parsed.collapsed : {},
        valuation: parsed.valuation === "patient" ? "patient" : "instant",
        showTags: parsed.showTags !== false,
      };
    } catch {
      return fallback;
    }
  }

  function saveLayout(layout) {
    try {
      localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
    } catch {
      /* ignore storage errors */
    }
  }

  function isPopout() {
    try {
      return new URLSearchParams(window.location.search).get("popout") === "1";
    } catch {
      return false;
    }
  }

  const state = {
    activeTab: "market",
    layout: loadLayout(),
    data: null,
    catalogueItems: [],
    selectedPositionId: null,
    invStatus: "open",
    flipStatus: "open",
    invTagFilter: "",
    loading: false,
  };

  function setError(message) {
    const box = byId("pf-error");
    if (!box) return;
    if (!message) {
      box.hidden = true;
      box.textContent = "";
    } else {
      box.hidden = false;
      box.textContent = message;
    }
  }

  async function apiJson(url, options) {
    const res = await fetch(url, options);
    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      try {
        const body = await res.json();
        if (body && body.detail) detail = String(body.detail);
      } catch {
        /* ignore */
      }
      throw new Error(detail);
    }
    return res.json();
  }

  async function ensureCatalogueItems() {
    if (state.catalogueItems.length > 0) return state.catalogueItems;
    try {
      const snap = await apiJson("/catalogue");
      state.catalogueItems = Array.isArray(snap.items) ? snap.items : [];
      const datalist = byId("pf-item-options");
      if (datalist) {
        const frag = [];
        for (const item of state.catalogueItems) {
          const opt = document.createElement("option");
          opt.value = `${item.name} (${item.id})`;
          frag.push(opt);
        }
        datalist.replaceChildren(...frag);
      }
    } catch {
      /* catalogue fetch optional; user can still enter numeric item ID */
    }
    return state.catalogueItems;
  }

  function resolveItemId(rawInput) {
    const text = String(rawInput || "").trim();
    if (!text) return null;
    if (/^\d+$/.test(text)) return Number(text);
    const paren = text.match(/\((\d+)\)\s*$/);
    if (paren) return Number(paren[1]);
    const lower = text.toLowerCase();
    const exact = state.catalogueItems.find(i => String(i.name || "").toLowerCase() === lower);
    if (exact) return Number(exact.id);
    const partial = state.catalogueItems.find(i => String(i.name || "").toLowerCase().includes(lower));
    return partial ? Number(partial.id) : null;
  }

  function setTab(tab) {
    if (isPopout()) tab = "market";
    state.activeTab = tab === "portfolio" ? "portfolio" : "market";
    const navMarket = byId("nav-market");
    const navPortfolio = byId("nav-portfolio");
    const pfView = byId("portfolio-view");
    if (navMarket) navMarket.setAttribute("aria-selected", String(state.activeTab === "market"));
    if (navPortfolio) navPortfolio.setAttribute("aria-selected", String(state.activeTab === "portfolio"));
    if (pfView) pfView.hidden = state.activeTab !== "portfolio";
    if (document.body && document.body.classList) {
      document.body.classList.toggle("portfolio-mode", state.activeTab === "portfolio");
    }
    try {
      localStorage.setItem(TAB_KEY, state.activeTab);
    } catch {
      /* ignore */
    }
    if (state.activeTab === "portfolio") {
      loadPortfolio().catch(err => setError(err.message));
    }
  }

  async function loadPortfolio() {
    state.loading = true;
    setError("");
    try {
      const data = await apiJson("/portfolio");
      state.data = data;
      render();
    } catch (err) {
      setError(err.message || "Unable to load portfolio");
    } finally {
      state.loading = false;
    }
  }

  function syncToolbar() {
    const btnInstant = byId("pf-val-instant");
    const btnPatient = byId("pf-val-patient");
    const btnTags = byId("pf-toggle-tags");
    if (btnInstant) btnInstant.setAttribute("aria-pressed", String(state.layout.valuation === "instant"));
    if (btnPatient) btnPatient.setAttribute("aria-pressed", String(state.layout.valuation === "patient"));
    if (btnTags) btnTags.setAttribute("aria-pressed", String(state.layout.showTags));
  }

  function moveSection(key, delta) {
    const idx = state.layout.order.indexOf(key);
    if (idx < 0) return;
    const next = idx + delta;
    if (next < 0 || next >= state.layout.order.length) return;
    const order = [...state.layout.order];
    [order[idx], order[next]] = [order[next], order[idx]];
    state.layout.order = order;
    saveLayout(state.layout);
    render();
  }

  function toggleSection(key) {
    state.layout.collapsed[key] = !state.layout.collapsed[key];
    saveLayout(state.layout);
    render();
  }

  function setValuationMode(mode) {
    state.layout.valuation = mode === "patient" ? "patient" : "instant";
    saveLayout(state.layout);
    syncToolbar();
    render();
  }

  function toggleShowTags() {
    state.layout.showTags = !state.layout.showTags;
    saveLayout(state.layout);
    syncToolbar();
    render();
  }

  function buildSectionShell(key, title, idx, total) {
    const collapsed = Boolean(state.layout.collapsed[key]);
    const section = el("section", null, "pf-section" + (collapsed ? " collapsed" : ""));
    section.dataset.section = key;

    const head = el("div", null, "pf-section-head");
    head.append(el("div", title, "pf-section-title"));

    const controls = el("div", null, "pf-section-controls");
    const upBtn = el("button", "↑");
    upBtn.type = "button";
    upBtn.title = "Move section up";
    upBtn.disabled = idx === 0;
    upBtn.addEventListener("click", () => moveSection(key, -1));

    const downBtn = el("button", "↓");
    downBtn.type = "button";
    downBtn.title = "Move section down";
    downBtn.disabled = idx === total - 1;
    downBtn.addEventListener("click", () => moveSection(key, 1));

    const toggleBtn = el("button", collapsed ? "▸ Expand" : "▾ Collapse");
    toggleBtn.type = "button";
    toggleBtn.setAttribute("aria-expanded", String(!collapsed));
    toggleBtn.addEventListener("click", () => toggleSection(key));

    controls.append(upBtn, downBtn, toggleBtn);
    head.append(controls);

    const body = el("div", null, "pf-section-body");
    section.append(head, body);
    return {section, body};
  }

  function kpiCard(label, value, sub, valueClass) {
    const card = el("div", null, "pf-kpi");
    card.append(el("small", label));
    card.append(el("strong", value, valueClass || ""));
    if (sub) card.append(el("span", sub, "sub"));
    return card;
  }

  function renderCompactTags(tags) {
    const wrap = el("div", null, "pf-tags");
    if (!state.layout.showTags || !tags || tags.length === 0) return wrap;
    wrap.append(el("span", tags[0].name, "pf-tag"));
    if (tags.length > 1) {
      wrap.append(el("span", `+${tags.length - 1}`, "pf-tag more"));
    }
    return wrap;
  }

  function buildPositionsTable(positions, isFlip) {
    if (!positions.length) {
      return el("p", isFlip ? "No flips in this view." : "No investments in this view.", "pf-empty");
    }
    const mode = state.layout.valuation;
    const wrap = el("div", null, "pf-table-wrap");
    const table = el("table", null, "pf-table");
    const thead = document.createElement("thead");
    const hrow = document.createElement("tr");
    const headers = isFlip
      ? ["Item", "Qty", "Avg buy", "Break-even", "Current", "Net P&L", "Fresh"]
      : ["Item", "Tags", "Qty", "Avg cost", "Current", "Net P&L", "Fresh"];
    headers.forEach((h, i) => {
      const th = el("th", h, i >= (isFlip ? 1 : 2) && i < headers.length - 1 ? "num" : "");
      if (!isFlip && i === 1 && !state.layout.showTags) th.hidden = true;
      hrow.append(th);
    });
    thead.append(hrow);
    table.append(thead);

    const tbody = document.createElement("tbody");
    for (const pos of positions) {
      const tr = document.createElement("tr");
      if (pos.id === state.selectedPositionId) tr.className = "selected";
      tr.addEventListener("click", () => {
        state.selectedPositionId = state.selectedPositionId === pos.id ? null : pos.id;
        render();
      });

      const val = pos.valuation[mode];
      const pnl = pos.status === "open" ? val.unrealized_pnl_gp : pos.realized_pnl_gp;
      const roi = pos.status === "open" ? val.unrealized_roi_pct : null;
      const pnlText =
        pnl === null || pnl === undefined
          ? pos.cost_basis_known
            ? "—"
            : "Unknown cost"
          : gpSigned(pnl) + (roi !== null && roi !== undefined ? ` (${pctSigned(roi)})` : "");

      const nameTd = el("td", pos.item_name);
      tr.append(nameTd);

      if (!isFlip) {
        const tagTd = document.createElement("td");
        if (!state.layout.showTags) tagTd.hidden = true;
        tagTd.append(renderCompactTags(pos.tags));
        tr.append(tagTd);
      }

      tr.append(el("td", pos.status === "open" ? pos.open_qty.toLocaleString("en-US") : "Closed", "num"));
      tr.append(el("td", pos.avg_cost_gp !== null ? gpCompact(pos.avg_cost_gp) : "Unknown", "num"));
      if (isFlip) {
        tr.append(el("td", pos.breakeven_gp !== null ? gpCompact(pos.breakeven_gp) : "—", "num"));
      }
      tr.append(el("td", val.quote_gp !== null ? gpCompact(val.quote_gp) : "—", "num"));
      tr.append(el("td", pnlText, "num " + signClass(pnl)));
      tr.append(el("td", val.quote_status || "Unavailable"));
      tbody.append(tr);
    }
    table.append(tbody);
    wrap.append(table);
    return wrap;
  }

  function renderInvestmentsSection(body) {
    const group = state.data.investments;
    const sum = group.summary;
    const mode = state.layout.valuation;
    const side = sum[mode];

    const kpis = el("div", null, "pf-kpis");
    kpis.append(
      kpiCard("Capital deployed", gpCompact(sum.capital_deployed_gp), `${sum.open_count} open`),
      kpiCard(
        `Market value (${mode})`,
        gpCompact(side.market_value_gp),
        side.unvalued_count ? `${side.unvalued_count} missing quote` : "Post-tax est."
      ),
      kpiCard(
        "Net unrealized",
        gpSigned(side.unrealized_pnl_gp),
        pctSigned(side.unrealized_roi_pct),
        signClass(side.unrealized_pnl_gp)
      ),
      kpiCard("Realized P&L", gpSigned(sum.realized_pnl_gp), `${sum.closed_count} closed`, signClass(sum.realized_pnl_gp))
    );
    body.append(kpis);

    const subbar = el("div", null, "pf-subbar");
    const statusSeg = el("div", null, "seg");
    for (const status of ["open", "closed", "all"]) {
      const btn = el("button", status[0].toUpperCase() + status.slice(1));
      btn.type = "button";
      btn.setAttribute("aria-pressed", String(state.invStatus === status));
      btn.addEventListener("click", () => {
        state.invStatus = status;
        render();
      });
      statusSeg.append(btn);
    }

    const tagBar = el("div", null, "pf-tags");
    if (state.layout.showTags && state.data.tags.length > 0) {
      const allChip = el("button", "All tags", "chip");
      allChip.type = "button";
      allChip.setAttribute("aria-pressed", String(!state.invTagFilter));
      allChip.addEventListener("click", () => {
        state.invTagFilter = "";
        render();
      });
      tagBar.append(allChip);
      for (const tag of state.data.tags) {
        const chip = el("button", tag.name, "chip");
        chip.type = "button";
        chip.setAttribute("aria-pressed", String(state.invTagFilter === tag.name));
        chip.addEventListener("click", () => {
          state.invTagFilter = state.invTagFilter === tag.name ? "" : tag.name;
          render();
        });
        tagBar.append(chip);
      }
    }

    subbar.append(statusSeg, tagBar);
    body.append(subbar);

    let list = group.positions;
    if (state.invStatus !== "all") list = list.filter(p => p.status === state.invStatus);
    if (state.invTagFilter) {
      list = list.filter(p => p.tags.some(t => t.name === state.invTagFilter));
    }
    body.append(buildPositionsTable(list, false));
  }

  function svgEl(tag, attrs = {}) {
    const node = document.createElementNS
      ? document.createElementNS("http://www.w3.org/2000/svg", tag)
      : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
  }

  function renderWealthChart(snapshots, events) {
    const svg = svgEl("svg", {
      class: "pf-wealth-chart",
      viewBox: "0 0 640 160",
      role: "img",
      "aria-label": "Historical total wealth and wealth events",
    });
    if (!snapshots || snapshots.length === 0) {
      const txt = svgEl("text", {x: 320, y: 84, "text-anchor": "middle", fill: "#8f9a94", "font-size": 12});
      txt.textContent = "Record your first wealth snapshot to plot wealth history.";
      svg.append(txt);
      return svg;
    }
    const padL = 56;
    const padR = 16;
    const padT = 16;
    const padB = 24;
    const w = 640 - padL - padR;
    const h = 160 - padT - padB;
    const ordered = [...snapshots].sort((a, b) => a.recorded_at - b.recorded_at || a.id - b.id);
    const minT = ordered[0].recorded_at;
    const maxT = Math.max(ordered[ordered.length - 1].recorded_at, minT + 1);
    const vals = ordered.map(s => s.total_wealth_gp);
    const minV = Math.min(...vals);
    const maxV = Math.max(...vals, minV + 1);
    const xOf = t => padL + ((t - minT) / (maxT - minT)) * w;
    const yOf = v => padT + h - ((v - minV) / (maxV - minV)) * h;

    // Horizontal guide labels.
    const topLbl = svgEl("text", {x: padL - 6, y: padT + 4, "text-anchor": "end", fill: "#8f9a94", "font-size": 10});
    topLbl.textContent = gpCompact(maxV);
    const botLbl = svgEl("text", {x: padL - 6, y: padT + h + 3, "text-anchor": "end", fill: "#8f9a94", "font-size": 10});
    botLbl.textContent = gpCompact(minV);
    svg.append(topLbl, botLbl);

    const pts = ordered.map(s => `${xOf(s.recorded_at).toFixed(1)},${yOf(s.total_wealth_gp).toFixed(1)}`).join(" ");
    svg.append(svgEl("polyline", {points: pts, fill: "none", stroke: "#d4a853", "stroke-width": 2.2}));
    for (const s of ordered) {
      const c = svgEl("circle", {cx: xOf(s.recorded_at).toFixed(1), cy: yOf(s.total_wealth_gp).toFixed(1), r: 3.5, fill: "#d4a853"});
      svg.append(c);
    }

    // Plot Wealth Event markers within the chart's time span.
    const impactColors = {gain: "#69c69b", loss: "#e57373", conversion: "#d4a853", neutral: "#9aa8a1"};
    for (const ev of events || []) {
      if (ev.occurred_at < minT || ev.occurred_at > maxT) continue;
      const ex = xOf(ev.occurred_at);
      const color = impactColors[ev.wealth_impact] || "#9aa8a1";
      svg.append(svgEl("line", {x1: ex.toFixed(1), y1: padT, x2: ex.toFixed(1), y2: padT + h, stroke: color, "stroke-dasharray": "3 3", "stroke-opacity": 0.5}));
      svg.append(svgEl("polygon", {points: `${ex.toFixed(1)},${padT - 5} ${(ex + 4).toFixed(1)},${padT} ${ex.toFixed(1)},${padT + 5} ${(ex - 4).toFixed(1)},${padT}`, fill: color}));
    }
    return svg;
  }

  function renderBankSection(body) {
    const wealth = state.data.wealth || {summary: {latest: null, deltas: {}, breakdown: null}, snapshots: [], events: []};
    const alloc = state.data.allocation || {configured: false, mode: "gp"};
    const sum = wealth.summary || {};
    const latest = sum.latest;
    const deltas = sum.deltas || {};

    // Top wealth KPI strip.
    const kpis = el("div", null, "pf-kpis");
    kpis.append(
      kpiCard(
        "Total wealth",
        latest ? gpCompact(latest.total_wealth_gp) : "No snapshot",
        latest ? `Updated ${formatUtc(latest.recorded_at)}` : "Bank + Gear + Inv + GE"
      ),
      kpiCard(
        "Estimated cash",
        alloc.estimated_cash_gp !== null && alloc.estimated_cash_gp !== undefined
          ? gpCompact(alloc.estimated_cash_gp)
          : latest && latest.cash_gp !== null
            ? gpCompact(latest.cash_gp)
            : "—",
        alloc.reference_cash_gp !== null && alloc.reference_cash_gp !== undefined
          ? `Reconciled: ${gpCompact(alloc.reference_cash_gp)}`
          : "Included in total"
      ),
      kpiCard(
        "7D change",
        deltas["7d"] ? gpSigned(deltas["7d"].delta_gp) : "—",
        deltas["7d"] ? pctSigned(deltas["7d"].delta_pct) : "Need 2+ snapshots",
        signClass(deltas["7d"]?.delta_gp)
      ),
      kpiCard(
        "30D / All change",
        deltas["30d"] ? gpSigned(deltas["30d"].delta_gp) : deltas.all ? gpSigned(deltas.all.delta_gp) : "—",
        deltas["30d"] ? pctSigned(deltas["30d"].delta_pct) : deltas.all ? pctSigned(deltas.all.delta_pct) : "",
        signClass(deltas["30d"]?.delta_gp ?? deltas.all?.delta_gp)
      )
    );
    body.append(kpis);

    // SVG Wealth History chart with Wealth Event markers.
    body.append(renderWealthChart(wealth.snapshots, wealth.events));

    // Non-double-counted Asset Breakdown.
    if (sum.breakdown && sum.breakdown.total_wealth_gp > 0) {
      const bd = sum.breakdown;
      const colors = {cash: "#69c69b", equipment: "#7aa2f7", investments: "#d4a853", flips: "#e0af68", other: "#4b5954"};
      if (bd.overlap_warning) {
        body.append(
          el(
            "div",
            "Tracked components exceed the latest wealth snapshot total. Record a fresh snapshot to reconcile asset breakdown without double-counting.",
            "pf-warn"
          )
        );
      } else {
        const track = el("div", null, "pf-bar-track");
        const legend = el("div", null, "pf-tags");
        for (const seg of bd.segments) {
          if (!seg.gp || seg.gp <= 0 || seg.pct === null) continue;
          const bar = el("div", null, "pf-bar-seg");
          bar.style = `width:${seg.pct}%;background:${colors[seg.key] || "#666"}`;
          track.append(bar);
          legend.append(el("span", `${seg.label}: ${gpCompact(seg.gp)} (${seg.pct}%)`, "pf-tag"));
        }
        body.append(track, legend);
      }
    }

    // Growth attribution drill-down when 2+ snapshots exist.
    const attr = state.data.analytics?.attribution;
    if (attr) {
      const attrCard = el("div", null, "pf-form-card");
      attrCard.append(el("strong", "Wealth growth attribution (earliest → latest snapshot)"));
      const attrKpis = el("div", null, "pf-kpis");
      attrKpis.append(
        kpiCard("Total growth", gpSigned(attr.total_growth_gp), `${gpCompact(attr.start_wealth_gp)} → ${gpCompact(attr.end_wealth_gp)}`, signClass(attr.total_growth_gp)),
        kpiCard("Realized flips", gpSigned(attr.realized_flip_pnl_gp), "Recorded sells", signClass(attr.realized_flip_pnl_gp)),
        kpiCard("Realized investments", gpSigned(attr.realized_investment_pnl_gp), "Recorded sells", signClass(attr.realized_investment_pnl_gp)),
        kpiCard("Wealth events (net)", gpSigned(attr.wealth_events_net_gp), "Gains minus losses", signClass(attr.wealth_events_net_gp)),
        kpiCard("Other / unattributed", gpSigned(attr.unattributed_gp), "PvM, drops, unrealized", signClass(attr.unattributed_gp))
      );
      attrCard.append(attrKpis);
      body.append(attrCard);
    }

    // Capital Allocation panel (GP default + % toggle + Rebalance).
    const allocBox = el("div", null, "pf-form-card");
    const allocHead = el("div", null, "pf-subbar");
    allocHead.append(el("strong", "Capital allocation"));
    const allocBtns = el("div", null, "pf-toolbar-group");
    const allocDisplayMode = state.allocDisplayMode || alloc.mode || "gp";
    const modeSeg = el("div", null, "seg");
    const gpBtn = el("button", "GP");
    gpBtn.type = "button";
    gpBtn.setAttribute("aria-pressed", String(allocDisplayMode === "gp"));
    gpBtn.addEventListener("click", () => {
      state.allocDisplayMode = "gp";
      render();
    });
    const pctBtn = el("button", "%");
    pctBtn.type = "button";
    pctBtn.setAttribute("aria-pressed", String(allocDisplayMode === "pct"));
    pctBtn.addEventListener("click", () => {
      state.allocDisplayMode = "pct";
      render();
    });
    modeSeg.append(gpBtn, pctBtn);

    const rebalanceBtn = el("button", "Rebalance");
    rebalanceBtn.type = "button";
    rebalanceBtn.disabled = !(alloc.configured && alloc.reference_cash_gp !== null && (alloc.investment_pct !== null || alloc.flip_pct !== null));
    rebalanceBtn.addEventListener("click", async () => {
      setError("");
      try {
        await apiJson("/portfolio/allocation/rebalance", {method: "POST"});
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    allocBtns.append(modeSeg, rebalanceBtn);
    allocHead.append(allocBtns);
    allocBox.append(allocHead);

    const allocGrid = el("div", null, "pf-alloc-grid");
    const makeAllocBar = (label, deployed, budget, pct, isOver) => {
      const card = el("div", null, "pf-alloc-card");
      const ratio = budget && budget > 0 ? Math.min(100, Math.round((deployed / budget) * 100)) : 0;
      const budgetTxt =
        allocDisplayMode === "pct" && pct !== null && pct !== undefined
          ? `${pct}% (${gpCompact(budget)})`
          : `${gpCompact(budget)}` + (pct !== null && pct !== undefined ? ` (${pct}%)` : "");
      card.append(
        el("small", `${label} · Budget: ${budget !== null && budget !== undefined ? budgetTxt : "Not set"}`),
        el("strong", `Deployed: ${gpCompact(deployed)} · Avail: ${budget !== null && budget !== undefined ? gpSigned(budget - deployed) : "—"}`, isOver ? "neg" : "")
      );
      const prog = el("div", null, "pf-progress" + (isOver ? " over" : ""));
      const fill = document.createElement("i");
      fill.style = `width:${ratio}%`;
      prog.append(fill);
      card.append(prog);
      return card;
    };
    allocGrid.append(
      makeAllocBar("Investments", alloc.investment_deployed_gp || 0, alloc.investment_budget_gp, alloc.investment_pct, Boolean(alloc.over_budget?.investment)),
      makeAllocBar("Flips", alloc.flip_deployed_gp || 0, alloc.flip_budget_gp, alloc.flip_pct, Boolean(alloc.over_budget?.flip)),
      kpiCard(
        "Unallocated cash",
        alloc.unallocated_cash_gp !== null && alloc.unallocated_cash_gp !== undefined ? gpCompact(alloc.unallocated_cash_gp) : "—",
        alloc.trading_budget_gp !== null && alloc.trading_budget_gp !== undefined ? `Trading budget: ${gpCompact(alloc.trading_budget_gp)}` : "Optional"
      )
    );
    allocBox.append(allocGrid);

    // Inline budget editor.
    const allocForm = document.createElement("form");
    allocForm.className = "pf-form-grid";
    const refCashIn = document.createElement("input");
    refCashIn.type = "number";
    refCashIn.min = "0";
    refCashIn.placeholder = "Confirmed cash (GP)";
    if (alloc.reference_cash_gp !== null && alloc.reference_cash_gp !== undefined) refCashIn.value = String(alloc.reference_cash_gp);
    const invIn = document.createElement("input");
    invIn.type = "number";
    invIn.min = "0";
    invIn.step = allocDisplayMode === "pct" ? "0.1" : "1";
    invIn.placeholder = allocDisplayMode === "pct" ? "Investments %" : "Investments budget (GP)";
    if (allocDisplayMode === "pct" && alloc.investment_pct !== null && alloc.investment_pct !== undefined) invIn.value = String(alloc.investment_pct);
    else if (allocDisplayMode === "gp" && alloc.investment_budget_gp !== null && alloc.investment_budget_gp !== undefined) invIn.value = String(alloc.investment_budget_gp);
    const flipIn = document.createElement("input");
    flipIn.type = "number";
    flipIn.min = "0";
    flipIn.step = allocDisplayMode === "pct" ? "0.1" : "1";
    flipIn.placeholder = allocDisplayMode === "pct" ? "Flips %" : "Flips budget (GP)";
    if (allocDisplayMode === "pct" && alloc.flip_pct !== null && alloc.flip_pct !== undefined) flipIn.value = String(alloc.flip_pct);
    else if (allocDisplayMode === "gp" && alloc.flip_budget_gp !== null && alloc.flip_budget_gp !== undefined) flipIn.value = String(alloc.flip_budget_gp);
    const saveAllocBtn = el("button", "Save budget");
    saveAllocBtn.type = "submit";
    allocForm.append(refCashIn, invIn, flipIn, saveAllocBtn);
    allocForm.addEventListener("submit", async ev => {
      ev.preventDefault();
      setError("");
      const refCash = refCashIn.value !== "" ? Number(refCashIn.value) : null;
      const payload = {mode: allocDisplayMode, reference_cash_gp: refCash};
      if (allocDisplayMode === "pct") {
        payload.investment_pct = invIn.value !== "" ? Number(invIn.value) : null;
        payload.flip_pct = flipIn.value !== "" ? Number(flipIn.value) : null;
      } else {
        payload.investment_budget_gp = invIn.value !== "" ? Number(invIn.value) : null;
        payload.flip_budget_gp = flipIn.value !== "" ? Number(flipIn.value) : null;
        if (refCash && refCash > 0) {
          if (payload.investment_budget_gp !== null) payload.investment_pct = Number(((payload.investment_budget_gp / refCash) * 100).toFixed(2));
          if (payload.flip_budget_gp !== null) payload.flip_pct = Number(((payload.flip_budget_gp / refCash) * 100).toFixed(2));
        }
      }
      try {
        await apiJson("/portfolio/allocation", {
          method: "PUT",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload),
        });
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    allocBox.append(allocForm);
    body.append(allocBox);

    // Side-by-side Snapshot & Wealth Events forms + timelines.
    const split = el("div", null, "pf-split");

    // 1. Wealth Snapshot form & recent list.
    const snapBox = el("div", null, "pf-form-card");
    snapBox.append(el("strong", "Record wealth snapshot"));
    const snapForm = document.createElement("form");
    snapForm.className = "pf-form-grid";
    const fBank = document.createElement("input");
    fBank.type = "number";
    fBank.min = "0";
    fBank.placeholder = "Bank value (GP)";
    fBank.required = true;
    const fGear = document.createElement("input");
    fGear.type = "number";
    fGear.min = "0";
    fGear.placeholder = "Equipped gear (GP)";
    const fInv = document.createElement("input");
    fInv.type = "number";
    fInv.min = "0";
    fInv.placeholder = "Inventory (GP)";
    const fGe = document.createElement("input");
    fGe.type = "number";
    fGe.min = "0";
    fGe.placeholder = "GE assets (GP)";
    const fCash = document.createElement("input");
    fCash.type = "number";
    fCash.min = "0";
    fCash.placeholder = "Cash stack (included in total)";
    const fNote = document.createElement("input");
    fNote.type = "text";
    fNote.placeholder = "Notes (optional)";
    const fSubmit = el("button", "Save snapshot");
    fSubmit.type = "submit";
    snapForm.append(fBank, fGear, fInv, fGe, fCash, fNote, fSubmit);
    snapForm.addEventListener("submit", async ev => {
      ev.preventDefault();
      setError("");
      try {
        await apiJson("/portfolio/snapshots", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            bank_gp: Number(fBank.value || 0),
            equipped_gp: Number(fGear.value || 0),
            inventory_gp: Number(fInv.value || 0),
            ge_assets_gp: Number(fGe.value || 0),
            cash_gp: fCash.value !== "" ? Number(fCash.value) : null,
            notes: fNote.value,
          }),
        });
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    snapBox.append(snapForm);

    const snapList = el("div", null, "pf-tx-list");
    for (const s of [...(wealth.snapshots || [])].reverse().slice(0, 5)) {
      const row = el("div", null, "pf-tx-row");
      row.append(
        el("span", `${gpCompact(s.total_wealth_gp)} (Cash: ${s.cash_gp !== null ? gpCompact(s.cash_gp) : "—"})`),
        el("span", formatUtc(s.recorded_at))
      );
      const del = el("button", "×");
      del.type = "button";
      del.title = "Delete snapshot";
      del.addEventListener("click", async () => {
        await apiJson(`/portfolio/snapshots/${s.id}`, {method: "DELETE"});
        await loadPortfolio();
      });
      row.append(del);
      snapList.append(row);
    }
    snapBox.append(snapList);

    // 2. Wealth Events & Milestones (merchants & Ironmen).
    const evBox = el("div", null, "pf-form-card");
    evBox.append(el("strong", "Wealth events & milestones"));
    const evForm = document.createElement("form");
    evForm.className = "pf-form-grid";
    const evTitle = document.createElement("input");
    evTitle.type = "text";
    evTitle.placeholder = "e.g. Twisted bow drop or 1B bank";
    evTitle.required = true;
    const evType = document.createElement("select");
    for (const [val, label] of [
      ["rare_drop", "Rare drop"],
      ["pvm", "PvM earnings"],
      ["skilling", "Skilling"],
      ["gear_acquisition", "Gear acquisition"],
      ["gear_upgrade", "Gear upgrade"],
      ["major_expense", "Major expense"],
      ["bond", "Bond"],
      ["loss", "Loss"],
      ["milestone", "Milestone"],
      ["other", "Other"],
    ]) {
      const opt = el("option", label);
      opt.value = val;
      evType.append(opt);
    }
    const evImpact = document.createElement("select");
    for (const [val, label] of [
      ["gain", "New wealth (+gain)"],
      ["conversion", "Asset conversion (0 net)"],
      ["loss", "Wealth loss (-loss)"],
      ["neutral", "Milestone / neutral"],
    ]) {
      const opt = el("option", label);
      opt.value = val;
      evImpact.append(opt);
    }
    const evVal = document.createElement("input");
    evVal.type = "number";
    evVal.min = "0";
    evVal.placeholder = "Est. value (GP, optional)";
    const evSubmit = el("button", "Add event");
    evSubmit.type = "submit";
    evForm.append(evTitle, evType, evImpact, evVal, evSubmit);
    evForm.addEventListener("submit", async ev => {
      ev.preventDefault();
      setError("");
      try {
        await apiJson("/portfolio/wealth-events", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            title: evTitle.value,
            event_type: evType.value,
            wealth_impact: evImpact.value,
            value_gp: evVal.value !== "" ? Number(evVal.value) : null,
          }),
        });
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    evBox.append(evForm);

    const evList = el("div", null, "pf-tx-list");
    for (const we of (wealth.events || []).slice(0, 6)) {
      const row = el("div", null, "pf-tx-row");
      const left = el("span", `${we.title}${we.value_gp !== null ? ` · ${gpCompact(we.value_gp)}` : ""}`);
      const badge = el("span", we.wealth_impact, `pf-badge-impact ${we.wealth_impact}`);
      const del = el("button", "×");
      del.type = "button";
      del.title = "Delete wealth event";
      del.addEventListener("click", async () => {
        await apiJson(`/portfolio/wealth-events/${we.id}`, {method: "DELETE"});
        await loadPortfolio();
      });
      row.append(left, badge, del);
      evList.append(row);
    }
    evBox.append(evList);

    split.append(snapBox, evBox);
    body.append(split);
  }

  function renderFlipsSection(body) {
    const group = state.data.flips;
    const sum = group.summary;
    const mode = state.layout.valuation;
    const side = sum[mode];

    const analytics = state.data.analytics;
    const flipStats = analytics?.flips;
    const byPeriod = analytics?.realized_by_period;
    const kpis = el("div", null, "pf-kpis");
    kpis.append(
      kpiCard("Active capital", gpCompact(sum.capital_deployed_gp), `${sum.open_count} active`),
      kpiCard(
        "Realized P&L (30D / All)",
        byPeriod ? `${gpSigned(byPeriod["30d"].flips_gp)} / ${gpSigned(byPeriod.all.flips_gp)}` : gpSigned(sum.realized_pnl_gp),
        byPeriod ? `24H: ${gpSigned(byPeriod["24h"].flips_gp)} · 7D: ${gpSigned(byPeriod["7d"].flips_gp)}` : `${sum.closed_count} closed`,
        signClass(sum.realized_pnl_gp)
      ),
      kpiCard(
        "Win rate / Avg flip",
        flipStats && flipStats.win_rate_pct !== null ? `${flipStats.win_rate_pct}%` : "—",
        flipStats && flipStats.avg_profit_gp !== null
          ? `Avg: ${gpSigned(flipStats.avg_profit_gp)} · Hold: ${formatDuration(flipStats.avg_hold_seconds)}`
          : `${sum.closed_count} completed`
      ),
      kpiCard("GE tax paid", gpCompact(sum.total_ge_tax_gp), `Unrealized: ${gpSigned(side.unrealized_pnl_gp)}`)
    );
    body.append(kpis);

    const subbar = el("div", null, "pf-subbar");
    const statusSeg = el("div", null, "seg");
    for (const status of ["open", "closed", "all"]) {
      const btn = el("button", status[0].toUpperCase() + status.slice(1));
      btn.type = "button";
      btn.setAttribute("aria-pressed", String(state.flipStatus === status));
      btn.addEventListener("click", () => {
        state.flipStatus = status;
        render();
      });
      statusSeg.append(btn);
    }
    subbar.append(statusSeg);
    body.append(subbar);

    let list = group.positions;
    if (state.flipStatus !== "all") list = list.filter(p => p.status === state.flipStatus);
    body.append(buildPositionsTable(list, true));
  }

  function findSelectedPosition() {
    if (!state.data || state.selectedPositionId === null) return null;
    const all = [...state.data.investments.positions, ...state.data.flips.positions];
    return all.find(p => p.id === state.selectedPositionId) || null;
  }

  function renderDetail() {
    const host = byId("pf-detail-host");
    if (!host) return;
    const pos = findSelectedPosition();
    if (!pos) {
      host.hidden = true;
      host.replaceChildren();
      return;
    }
    host.hidden = false;
    const card = el("div", null, "pf-detail");

    const head = el("div", null, "pf-detail-head");
    const titleWrap = document.createElement("div");
    titleWrap.append(
      el("strong", `${pos.item_name} (#${pos.item_id}) · ${pos.category === "flip" ? "Flip" : "Investment"}`),
      el(
        "div",
        `Open qty: ${pos.open_qty.toLocaleString("en-US")} · Avg cost: ${pos.avg_cost_gp !== null ? gpCompact(pos.avg_cost_gp) : "Unknown"} · Break-even: ${pos.breakeven_gp !== null ? gpCompact(pos.breakeven_gp) : "—"} · Held: ${formatDuration(pos.holding_seconds)}`,
        "pf-empty"
      )
    );

    const actions = el("div", null, "pf-toolbar-group");
    const viewMarketBtn = el("button", "Inspect in Market →");
    viewMarketBtn.type = "button";
    viewMarketBtn.addEventListener("click", () => {
      setTab("market");
      const searchInput = byId("search");
      if (searchInput) {
        searchInput.value = String(pos.item_id);
        searchInput.dispatchEvent(new Event("input"));
      }
    });
    const delBtn = el("button", "Delete position");
    delBtn.type = "button";
    delBtn.addEventListener("click", async () => {
      try {
        await apiJson(`/portfolio/positions/${pos.id}`, {method: "DELETE"});
        state.selectedPositionId = null;
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    const closeBtn = el("button", "Close");
    closeBtn.type = "button";
    closeBtn.addEventListener("click", () => {
      state.selectedPositionId = null;
      render();
    });
    actions.append(viewMarketBtn, delBtn, closeBtn);
    head.append(titleWrap, actions);
    card.append(head);

    // Dual valuation comparison (Instant vs Patient).
    const valGrid = el("div", null, "pf-kpis");
    const inst = pos.valuation.instant;
    const pat = pos.valuation.patient;
    valGrid.append(
      kpiCard(
        "Instant (Low)",
        inst.quote_gp !== null ? gpCompact(inst.quote_gp) : "Unavailable",
        `Net P&L: ${gpSigned(inst.unrealized_pnl_gp)} ${pctSigned(inst.unrealized_roi_pct)} (${inst.quote_status})`,
        signClass(inst.unrealized_pnl_gp)
      ),
      kpiCard(
        "Patient (High)",
        pat.quote_gp !== null ? gpCompact(pat.quote_gp) : "Unavailable",
        `Net P&L: ${gpSigned(pat.unrealized_pnl_gp)} ${pctSigned(pat.unrealized_roi_pct)} (${pat.quote_status})`,
        signClass(pat.unrealized_pnl_gp)
      ),
      kpiCard("Realized P&L", gpSigned(pos.realized_pnl_gp), `GE tax: ${gpCompact(pos.total_ge_tax_gp)}`, signClass(pos.realized_pnl_gp)),
      kpiCard("Target sell", pos.target_sell_gp ? gpCompact(pos.target_sell_gp) : "Not set", pos.notes || "No notes")
    );
    card.append(valGrid);

    if (pos.tags.length > 0) {
      const tagRow = el("div", null, "pf-tags");
      for (const t of pos.tags) tagRow.append(el("span", t.name, "pf-tag"));
      card.append(tagRow);
    }

    // Add buy / sell transaction form.
    const txForm = document.createElement("form");
    txForm.className = "pf-form-grid";
    const sideSel = document.createElement("select");
    sideSel.setAttribute("aria-label", "Transaction side");
    sideSel.append(el("option", "Sell", ""), el("option", "Buy", ""));
    sideSel.children[0].value = "sell";
    sideSel.children[1].value = "buy";
    const qtyIn = document.createElement("input");
    qtyIn.type = "number";
    qtyIn.min = "1";
    qtyIn.placeholder = `Qty (open: ${pos.open_qty})`;
    qtyIn.required = true;
    const priceIn = document.createElement("input");
    priceIn.type = "number";
    priceIn.min = "0";
    priceIn.placeholder = "Unit price (GP)";
    priceIn.required = true;
    const noteIn = document.createElement("input");
    noteIn.type = "text";
    noteIn.placeholder = "Note (optional)";
    const txSubmit = el("button", "Record trade");
    txSubmit.type = "submit";
    txForm.append(sideSel, qtyIn, priceIn, noteIn, txSubmit);
    txForm.addEventListener("submit", async ev => {
      ev.preventDefault();
      setError("");
      try {
        await apiJson(`/portfolio/positions/${pos.id}/transactions`, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            side: sideSel.value,
            quantity: Number(qtyIn.value),
            unit_price_gp: Number(priceIn.value),
            notes: noteIn.value,
          }),
        });
        await loadPortfolio();
      } catch (err) {
        setError(err.message);
      }
    });
    card.append(txForm);

    // Transaction history list.
    const txList = el("div", null, "pf-tx-list");
    for (const tx of pos.transactions) {
      const row = el("div", null, "pf-tx-row");
      const priceText = tx.unit_price_gp !== null ? gpCompact(tx.unit_price_gp) : "Unknown cost";
      const left = el(
        "span",
        `${tx.side.toUpperCase()} ${tx.quantity.toLocaleString("en-US")} @ ${priceText}` +
          (tx.ge_tax_gp ? ` (tax ${gpCompact(tx.ge_tax_gp)})` : "")
      );
      const rightText =
        (tx.realized_pnl_gp !== null && tx.realized_pnl_gp !== undefined
          ? `P&L ${gpSigned(tx.realized_pnl_gp)} · `
          : "") + formatUtc(tx.occurred_at);
      const right = el("span", rightText, signClass(tx.realized_pnl_gp));
      const txBtns = el("span", null, "pf-toolbar-group");
      const editBtn = el("button", "Edit");
      editBtn.type = "button";
      editBtn.addEventListener("click", async () => {
        const nextQty = globalThis.prompt ? globalThis.prompt("Quantity:", String(tx.quantity)) : null;
        if (nextQty === null) return;
        const nextPrice = globalThis.prompt
          ? globalThis.prompt("Unit price (GP):", tx.unit_price_gp !== null ? String(tx.unit_price_gp) : "")
          : null;
        if (nextPrice === null) return;
        setError("");
        try {
          await apiJson(`/portfolio/transactions/${tx.id}`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
              quantity: Number(nextQty),
              unit_price_gp: nextPrice === "" ? null : Number(nextPrice),
            }),
          });
          await loadPortfolio();
        } catch (err) {
          setError(err.message);
        }
      });
      const delTxBtn = el("button", "×");
      delTxBtn.type = "button";
      delTxBtn.title = "Delete transaction";
      delTxBtn.addEventListener("click", async () => {
        setError("");
        try {
          await apiJson(`/portfolio/transactions/${tx.id}`, {method: "DELETE"});
          await loadPortfolio();
        } catch (err) {
          setError(err.message);
        }
      });
      txBtns.append(right, editBtn, delTxBtn);
      row.append(left, txBtns);
      txList.append(row);
    }
    card.append(txList);

    host.replaceChildren(card);
  }

  function render() {
    syncToolbar();
    const container = byId("pf-sections");
    if (!container || !state.data) return;

    renderDetail();

    const titles = {
      investments: "Investments",
      bank: "Bank & Wealth",
      flips: "Flips",
    };
    const nodes = [];
    state.layout.order.forEach((key, idx) => {
      const {section, body} = buildSectionShell(key, titles[key], idx, state.layout.order.length);
      if (key === "investments") renderInvestmentsSection(body);
      else if (key === "bank") renderBankSection(body);
      else if (key === "flips") renderFlipsSection(body);
      nodes.push(section);
    });
    container.replaceChildren(...nodes);
  }

  function bindEvents() {
    const navMarket = byId("nav-market");
    const navPortfolio = byId("nav-portfolio");
    if (navMarket) navMarket.addEventListener("click", () => setTab("market"));
    if (navPortfolio) navPortfolio.addEventListener("click", () => setTab("portfolio"));

    const btnInstant = byId("pf-val-instant");
    const btnPatient = byId("pf-val-patient");
    const btnTags = byId("pf-toggle-tags");
    const btnRefresh = byId("pf-refresh-btn");
    const btnExport = byId("pf-export-btn");
    const btnRestore = byId("pf-restore-btn");
    const fileRestore = byId("pf-restore-file");
    if (btnInstant) btnInstant.addEventListener("click", () => setValuationMode("instant"));
    if (btnPatient) btnPatient.addEventListener("click", () => setValuationMode("patient"));
    if (btnTags) btnTags.addEventListener("click", () => toggleShowTags());
    if (btnRefresh) btnRefresh.addEventListener("click", () => loadPortfolio());
    if (btnExport) {
      btnExport.addEventListener("click", async () => {
        setError("");
        try {
          const backup = await apiJson("/portfolio/backup");
          const blob = new Blob([JSON.stringify(backup, null, 2)], {type: "application/json"});
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `osrs-portfolio-backup-${new Date().toISOString().slice(0, 10)}.json`;
          a.click();
          URL.revokeObjectURL(url);
        } catch (err) {
          setError(err.message);
        }
      });
    }
    if (btnRestore && fileRestore) {
      btnRestore.addEventListener("click", () => fileRestore.click());
      fileRestore.addEventListener("change", async () => {
        const file = fileRestore.files && fileRestore.files[0];
        if (!file) return;
        setError("");
        try {
          const parsed = JSON.parse(await file.text());
          await apiJson("/portfolio/backup", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(parsed),
          });
          await loadPortfolio();
        } catch (err) {
          setError(err.message || "Invalid backup JSON");
        } finally {
          fileRestore.value = "";
        }
      });
    }

    const newBtn = byId("pf-new-pos-btn");
    const newCard = byId("pf-new-pos-card");
    const cancelBtn = byId("pf-new-pos-cancel");
    const unknownBox = byId("pf-unknown-cost");
    const priceInput = byId("pf-price");
    if (newBtn && newCard) {
      newBtn.addEventListener("click", () => {
        newCard.hidden = !newCard.hidden;
        if (!newCard.hidden) ensureCatalogueItems();
      });
    }
    if (cancelBtn && newCard) {
      cancelBtn.addEventListener("click", () => {
        newCard.hidden = true;
      });
    }
    if (unknownBox && priceInput) {
      unknownBox.addEventListener("change", () => {
        priceInput.disabled = unknownBox.checked;
        if (unknownBox.checked) priceInput.value = "";
      });
    }

    const form = byId("pf-new-pos-form");
    const updateBudgetWarning = () => {
      const warn = byId("pf-budget-warn");
      if (!warn || !state.data || !state.data.allocation || !state.data.allocation.configured) {
        if (warn) warn.hidden = true;
        return;
      }
      const unknown = Boolean(byId("pf-unknown-cost")?.checked);
      const qty = Number(byId("pf-qty")?.value || 0);
      const price = Number(byId("pf-price")?.value || 0);
      if (unknown || qty <= 0 || price <= 0) {
        warn.hidden = true;
        return;
      }
      const cost = qty * price;
      const cat = byId("pf-category")?.value || "investment";
      const alloc = state.data.allocation;
      const avail = cat === "flip" ? alloc.flip_available_gp : alloc.investment_available_gp;
      if (avail !== null && avail !== undefined && cost > avail) {
        warn.hidden = false;
        warn.textContent = `Budget warning: this ${gpCompact(cost)} purchase exceeds available ${cat} budget (${gpCompact(avail)} remaining). You can still override and save.`;
      } else {
        warn.hidden = true;
      }
    };
    for (const id of ["pf-qty", "pf-price", "pf-category", "pf-unknown-cost"]) {
      const elNode = byId(id);
      if (elNode) elNode.addEventListener("input", updateBudgetWarning);
      if (elNode) elNode.addEventListener("change", updateBudgetWarning);
    }
    if (form) {
      form.addEventListener("submit", async ev => {
        ev.preventDefault();
        setError("");
        await ensureCatalogueItems();
        const itemId = resolveItemId(byId("pf-item-input")?.value);
        if (!itemId) {
          setError("Enter a valid OSRS item name or numeric ID.");
          return;
        }
        const unknown = Boolean(byId("pf-unknown-cost")?.checked);
        const rawPrice = byId("pf-price")?.value;
        if (!unknown && (rawPrice === "" || rawPrice === undefined)) {
          setError("Enter a unit price or check Unknown acquisition cost.");
          return;
        }
        const rawTarget = byId("pf-target")?.value;
        const rawTags = String(byId("pf-tags-input")?.value || "")
          .split(",")
          .map(s => s.trim())
          .filter(Boolean);
        try {
          const created = await apiJson("/portfolio/positions", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
              item_id: itemId,
              category: byId("pf-category")?.value || "investment",
              quantity: Number(byId("pf-qty")?.value),
              unit_price_gp: unknown ? null : Number(rawPrice),
              target_sell_gp: rawTarget ? Number(rawTarget) : null,
              notes: byId("pf-notes-input")?.value || "",
              tags: rawTags,
            }),
          });
          if (newCard) newCard.hidden = true;
          form.reset();
          if (priceInput) priceInput.disabled = false;
          state.selectedPositionId = created.id;
          await loadPortfolio();
        } catch (err) {
          setError(err.message);
        }
      });
    }
  }

  function init() {
    bindEvents();
    syncToolbar();
    if (!isPopout()) {
      let savedTab = "market";
      try {
        savedTab = localStorage.getItem(TAB_KEY) || "market";
      } catch {
        savedTab = "market";
      }
      if (savedTab === "portfolio") setTab("portfolio");
    }
  }

  function openQuickTrade(item) {
    setTab("portfolio");
    const newCard = byId("pf-new-pos-card");
    if (newCard) newCard.hidden = false;
    const itemIn = byId("pf-item-input");
    if (itemIn && item) itemIn.value = `${item.name} (${item.id})`;
    const priceIn = byId("pf-price");
    if (priceIn && item && item.low && item.low.gp !== null && item.low.gp !== undefined) {
      priceIn.value = String(item.low.gp);
    }
    ensureCatalogueItems();
  }

  window.osrsPortfolio = {
    openTab: setTab,
    openQuickTrade,
    loadPortfolio,
    moveSection,
    toggleSection,
    setValuationMode,
    toggleShowTags,
    getLayout: () => ({...state.layout, order: [...state.layout.order], collapsed: {...state.layout.collapsed}}),
    state,
  };

  init();
})();
