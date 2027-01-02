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

  function renderBankSection(body) {
    body.append(
      el(
        "p",
        "Bank & Wealth snapshots, wealth history chart, Wealth Events (for merchants & Ironmen) and GP/% capital allocation arrive in v0.10.0. You can already reorder or collapse this section.",
        "pf-placeholder"
      )
    );
  }

  function renderFlipsSection(body) {
    const group = state.data.flips;
    const sum = group.summary;
    const mode = state.layout.valuation;
    const side = sum[mode];

    const kpis = el("div", null, "pf-kpis");
    kpis.append(
      kpiCard("Active capital", gpCompact(sum.capital_deployed_gp), `${sum.open_count} active`),
      kpiCard("Realized P&L", gpSigned(sum.realized_pnl_gp), `${sum.closed_count} closed`, signClass(sum.realized_pnl_gp)),
      kpiCard("Unrealized P&L", gpSigned(side.unrealized_pnl_gp), pctSigned(side.unrealized_roi_pct), signClass(side.unrealized_pnl_gp)),
      kpiCard("GE tax paid", gpCompact(sum.total_ge_tax_gp), "Recorded sells")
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
      row.append(left, right);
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
    if (btnInstant) btnInstant.addEventListener("click", () => setValuationMode("instant"));
    if (btnPatient) btnPatient.addEventListener("click", () => setValuationMode("patient"));
    if (btnTags) btnTags.addEventListener("click", () => toggleShowTags());
    if (btnRefresh) btnRefresh.addEventListener("click", () => loadPortfolio());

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

  window.osrsPortfolio = {
    openTab: setTab,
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
