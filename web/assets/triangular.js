/* Triangular arbitrage page: best three-trade cycles per exchange. */
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);

  const state = {
    data: null,
    exchange: CA.store.get("triangular.exchange", null),
    minNet: CA.store.get("triangular.minNet", -1000),
    hideSuspicious: CA.store.get("triangular.hideSuspicious", true),
    search: "",
  };

  const bestCycle = (result) => result.cycles.find((c) => !c.suspicious);

  function renderTabs() {
    const results = Object.fromEntries(state.data.results.map((r) => [r.id, r]));
    $("#tabs").innerHTML = state.data.exchanges.map((e) => {
      const result = results[e.id];
      if (!e.ok || !result) {
        return `<span class="chip down" title="${CA.esc(e.error || "not responding")}"><span class="dot"></span>${CA.esc(e.name)}</span>`;
      }
      const best = bestCycle(result);
      const badge = best ? `<span class="badge ${CA.signClass(best.net_pct)}">${CA.pct(best.net_pct)}</span>` : "";
      return `<button class="chip tab" data-ex="${CA.esc(e.id)}" aria-pressed="${e.id === state.exchange}"><span class="dot"></span>${CA.esc(e.name)} ${badge}</button>`;
    }).join("");
  }

  function routeHTML(route) {
    return `<span class="route">${route.map((coin) => CA.esc(coin)).join('<span class="arrow">→</span>')}</span>`;
  }

  function legsHTML(legs) {
    return `<div class="legs">${legs.map((leg) =>
      `${leg.side === "buy" ? "Buy" : "Sell"} <b>${CA.esc(leg.market)}</b> at <span class="num">${CA.price(leg.price)}</span>`
    ).join("<br>")}</div>`;
  }

  function render() {
    const data = state.data;
    if (!data) return;
    const result = data.results.find((r) => r.id === state.exchange);
    if (!result) {
      $("#summary").textContent = "";
      $("#rows").innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;padding:28px">This exchange did not respond in the last scan.</td></tr>`;
      return;
    }
    const query = state.search.trim().toUpperCase();
    const rows = result.cycles.filter((c) => {
      if (query) return c.route.some((coin) => coin.includes(query));
      if (state.hideSuspicious && c.suspicious) return false;
      return c.net_pct >= state.minNet;
    });
    const profitable = result.cycles.filter((c) => c.net_pct > 0 && !c.suspicious).length;

    $("#summary").textContent =
      `${result.checked.toLocaleString("en-US")} cycles checked on ${result.name} · ` +
      `${profitable} profitable after fees · showing the best ${rows.length}`;

    if (!rows.length) {
      $("#rows").innerHTML = `<tr><td colspan="6" class="muted" style="text-align:center;padding:28px">
        ${query ? "No cycle with “" + CA.esc(state.search) + "” in the top results." : "No cycle passes the filters right now."}</td></tr>`;
      return;
    }
    $("#rows").innerHTML = rows.map((c, i) => `
      <tr>
        <td class="muted num">${i + 1}</td>
        <td class="left">${routeHTML(c.route)}</td>
        <td class="left">${legsHTML(c.legs)}</td>
        <td class="num">${CA.pct(c.gross_pct, 3)}</td>
        <td class="num ${CA.signClass(c.net_pct)}"><b>${CA.pct(c.net_pct, 3)}</b>${c.suspicious ? ' <span class="tag warn" title="Too good to be true: usually a halted or stale market">check</span>' : ""}</td>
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

  function bind() {
    $("#minNet").value = String(state.minNet);
    $("#hideSuspicious").checked = state.hideSuspicious;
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
