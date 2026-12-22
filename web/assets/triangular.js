/* Triangular arbitrage page: best three-trade cycles per exchange, with your own fees. */
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);

  const state = {
    data: null,
    exchange: CA.store.get("triangular.exchange", null),
    minNet: CA.store.get("triangular.minNet", -1000),
    hideSuspicious: CA.store.get("triangular.hideSuspicious", true),
    feeMode: CA.store.get("triangular.feeMode", "standard"),  // standard | custom | maker
    customFee: CA.store.get("triangular.customFee", 0.075),   // percent per trade
    search: "",
  };

  /**
   * The cycle under the chosen fee setting.
   *  standard: every trade pays the exchange's taker fee (what the scanner computed)
   *  custom:   every trade pays the fee you typed in
   *  maker:    the first trade is a limit order at the best price on its own side
   *            (buy at the bid, sell at the ask) paying the maker fee; the other two are taker
   */
  function evaluate(cycle) {
    let product = 1;
    const legs = cycle.legs.map((leg, i) => {
      const maker = state.feeMode === "maker" && i === 0;
      let price = leg.price;
      let fee = leg.fee;
      if (maker) {
        price = leg.side === "buy" ? (leg.bid ?? leg.price) : (leg.ask ?? leg.price);
        fee = leg.maker_fee ?? leg.fee;
      } else if (state.feeMode === "custom") {
        fee = state.customFee / 100;
      }
      product *= (leg.side === "buy" ? 1 / price : price) * (1 - fee);
      return { ...leg, price, fee, maker };
    });
    return { legs, net: (product - 1) * 100 };
  }

  function breakeven(cycle) {
    if (cycle.breakeven_fee_pct !== undefined) return cycle.breakeven_fee_pct;
    const gross = 1 + cycle.gross_pct / 100;  // data from an older scanner
    return gross > 1 ? (1 - Math.pow(gross, -1 / 3)) * 100 : null;
  }

  function bestNet(result) {
    let best = null;
    for (const c of result.cycles) {
      if (c.suspicious) continue;
      const net = evaluate(c).net;
      if (best === null || net > best) best = net;
    }
    return best;
  }

  function renderTabs() {
    const results = Object.fromEntries(state.data.results.map((r) => [r.id, r]));
    $("#tabs").innerHTML = state.data.exchanges.map((e) => {
      const result = results[e.id];
      if (!e.ok || !result) {
        return `<span class="chip down" title="${CA.esc(e.error || "not responding")}"><span class="dot"></span>${CA.esc(e.name)}</span>`;
      }
      const best = bestNet(result);
      const badge = best !== null ? `<span class="badge ${CA.signClass(best)}">${CA.pct(best)}</span>` : "";
      return `<button class="chip tab" data-ex="${CA.esc(e.id)}" aria-pressed="${e.id === state.exchange}"><span class="dot"></span>${CA.esc(e.name)} ${badge}</button>`;
    }).join("");
  }

  function routeHTML(route) {
    return `<span class="route">${route.map((coin) => CA.esc(coin)).join('<span class="arrow">→</span>')}</span>`;
  }

  function legsHTML(legs) {
    return `<div class="legs">${legs.map((leg) =>
      `${leg.side === "buy" ? "Buy" : "Sell"} <b>${CA.esc(leg.market)}</b> at <span class="num">${CA.price(leg.price)}</span>` +
      ` <span class="fee">${(leg.fee * 100).toFixed(3).replace(/\.?0+$/, "")}%${leg.maker ? " maker" : ""}</span>`
    ).join("<br>")}</div>`;
  }

  function breakevenHTML(cycle) {
    const limit = breakeven(cycle);
    if (limit === null) {
      return '<span class="muted" title="This cycle loses money even with zero fees">never</span>';
    }
    const takers = cycle.legs.map((l) => (l.fee * 100).toFixed(3).replace(/\.?0+$/, "") + "%");
    const title = `Profitable while every trade costs less than ${limit.toFixed(4)}%. ` +
      `Standard taker fees here: ${takers.join(", ")}.`;
    return `<span class="num" title="${CA.esc(title)}">≤ ${limit.toFixed(4)}%</span>`;
  }

  function render() {
    const data = state.data;
    if (!data) return;
    const result = data.results.find((r) => r.id === state.exchange);
    if (!result) {
      $("#summary").textContent = "";
      $("#rows").innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:28px">This exchange did not respond in the last scan.</td></tr>`;
      return;
    }
    const query = state.search.trim().toUpperCase();
    const evaluated = result.cycles.map((c) => ({ c, ...evaluate(c) }));
    const profitable = evaluated.filter((e) => e.net > 0 && !e.c.suspicious).length;
    const rows = evaluated
      .filter(({ c, net }) => {
        if (query) return c.route.some((coin) => coin.includes(query));
        if (state.hideSuspicious && c.suspicious) return false;
        return net >= state.minNet;
      })
      .sort((a, b) => b.net - a.net);

    const feeText = {
      standard: "the exchange's taker fee",
      custom: `${state.customFee}% per trade`,
      maker: "a maker first trade",
    }[state.feeMode];
    $("#summary").textContent =
      `${result.checked.toLocaleString("en-US")} cycles checked on ${result.name} · ` +
      `${profitable} profitable with ${feeText} · showing ${rows.length}`;

    if (!rows.length) {
      $("#rows").innerHTML = `<tr><td colspan="7" class="muted" style="text-align:center;padding:28px">
        ${query ? "No cycle with “" + CA.esc(state.search) + "” in the top results." : "No cycle passes the filters right now."}</td></tr>`;
      return;
    }
    $("#rows").innerHTML = rows.map(({ c, legs, net }, i) => `
      <tr>
        <td class="muted num">${i + 1}</td>
        <td class="left">${routeHTML(c.route)}</td>
        <td class="left">${legsHTML(legs)}</td>
        <td class="num">${CA.pct(c.gross_pct, 3)}</td>
        <td>${breakevenHTML(c)}</td>
        <td class="num ${CA.signClass(net)}"><b>${CA.pct(net, 3)}</b>${c.suspicious ? ' <span class="tag warn" title="Too good to be true: usually a halted or stale market">check</span>' : ""}</td>
        <td class="num">${CA.usd(c.min_volume_usd)}</td>
      </tr>`).join("");
  }

  function update(data, error) {
    if (!data) {
      $("#empty").innerHTML = CA.noDataHTML(error);
      return;
    }
    const first = !state.data;
    state.data = data;
    if (!data.results.some((r) => r.id === state.exchange) && data.results.length) {
      state.exchange = data.results[0].id;
    }
    if (first) {
      $("#content").hidden = false;
      $("#empty").hidden = true;
    }
    $("#minVolNote").textContent = CA.usd(data.settings.min_volume);
    renderTabs();
    render();
  }

  function showFeeControls() {
    $("#customFeeLabel").hidden = state.feeMode !== "custom";
    $("#makerNote").hidden = state.feeMode !== "maker";
  }

  function bind() {
    $("#minNet").value = String(state.minNet);
    $("#hideSuspicious").checked = state.hideSuspicious;
    $("#feeMode").value = state.feeMode;
    $("#customFee").value = String(state.customFee);
    showFeeControls();

    $("#search").addEventListener("input", (e) => { state.search = e.target.value; render(); });
    $("#minNet").addEventListener("change", (e) => {
      state.minNet = Number(e.target.value);
      CA.store.set("triangular.minNet", state.minNet);
      render();
    });
    $("#hideSuspicious").addEventListener("change", (e) => {
      state.hideSuspicious = e.target.checked;
      CA.store.set("triangular.hideSuspicious", state.hideSuspicious);
      render();
    });
    $("#feeMode").addEventListener("change", (e) => {
      state.feeMode = e.target.value;
      CA.store.set("triangular.feeMode", state.feeMode);
      showFeeControls();
      if (state.data) { renderTabs(); render(); }
    });
    $("#customFee").addEventListener("input", (e) => {
      const fee = Number(e.target.value);
      if (!isFinite(fee) || fee < 0 || fee > 5) return;
      state.customFee = fee;
      CA.store.set("triangular.customFee", fee);
      if (state.data) { renderTabs(); render(); }
    });
    $("#tabs").addEventListener("click", (e) => {
      const tab = e.target.closest("button.tab");
      if (!tab) return;
      state.exchange = tab.dataset.ex;
      CA.store.set("triangular.exchange", state.exchange);
      renderTabs();
      render();
    });
  }

  bind();
  CA.poll("data/triangular.json", update, $("#status"));
})();
