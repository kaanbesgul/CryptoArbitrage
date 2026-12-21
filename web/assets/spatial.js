/* Spatial arbitrage page: best buy/sell exchange pair per coin. */
(function () {
  "use strict";

  const MAX_ROWS = 300;
  const $ = (selector) => document.querySelector(selector);

  const state = {
    data: null,
    names: {},
    disabled: new Set(CA.store.get("spatial.disabled", [])),
    minNet: CA.store.get("spatial.minNet", 0),
    minVol: CA.store.get("spatial.minVol", 50000),
    hideSuspicious: CA.store.get("spatial.hideSuspicious", true),
    transferMode: CA.store.get("spatial.transfer", "notclosed"),  // any | notclosed | open
    sort: CA.store.get("spatial.sort", { key: "net", dir: -1 }),
    search: "",
    open: new Set(),
  };

  // Same rules as transfer_route() in arbitrage/transfers.py.
  // A status is {dep: [networks], wd: [networks]}, "*" = open on an unnamed network.
  function transferRoute(buy, sell) {
    if (buy && !buy.wd.length) return { state: "closed", reason: "withdraw" };
    if (sell && !sell.dep.length) return { state: "closed", reason: "deposit" };
    if (!buy || !sell) return { state: "unknown", reason: "no-data" };
    if (buy.wd.includes("*") || sell.dep.includes("*")) return { state: "open", networks: [] };
    const common = buy.wd.filter((n) => sell.dep.includes(n)).sort();
    return common.length ? { state: "open", networks: common } : { state: "unknown", reason: "network" };
  }

  function routeAllowed(route) {
    if (state.transferMode === "open") return route.state === "open";
    if (state.transferMode === "notclosed") return route.state !== "closed";
    return true;
  }

  // Same formula as arbitrage/spatial.py: buy at the ask, sell at the bid, pay both taker fees.
  function bestPair(prices) {
    const usable = Object.entries(prices).filter(([ex, p]) =>
      !state.disabled.has(ex) && !p.outlier && !p.wide && p.volume >= state.minVol);
    let best = null;
    for (const [buyEx, buy] of usable) {
      for (const [sellEx, sell] of usable) {
        if (buyEx === sellEx) continue;
        const net = (sell.bid * (1 - buy.fee) * (1 - sell.fee)) / buy.ask - 1;
        if (best && net <= best.net) continue;
        const route = transferRoute(buy.transfer, sell.transfer);
        if (!routeAllowed(route)) continue;
        best = {
          buyEx, sellEx, ask: buy.ask, bid: sell.bid, net, route,
          gross: sell.bid / buy.ask - 1,
          volume: Math.min(buy.volume, sell.volume),
        };
      }
    }
    return best;
  }

  const name = (ex) => state.names[ex] || ex;

  function shortList(networks) {
    if (!networks.length) return "";
    return networks.slice(0, 2).join(", ") + (networks.length > 2 ? " +" + (networks.length - 2) : "");
  }

  function routeHTML(o, best) {
    const route = best.route;
    if (route.state === "open") {
      const title = `Withdraw from ${name(best.buyEx)}, deposit on ${name(best.sellEx)}` +
        (route.networks.length ? ` via ${route.networks.join(", ")}` : " (the exchange does not name the network)");
      return `<span class="tag ok" title="${CA.esc(title)}">✓ ${CA.esc(shortList(route.networks) || "open")}</span>`;
    }
    if (route.state === "closed") {
      const title = route.reason === "withdraw"
        ? `Withdrawals of ${o.base} are closed on ${name(best.buyEx)}`
        : `Deposits of ${o.base} are closed on ${name(best.sellEx)}`;
      return `<span class="tag bad" title="${CA.esc(title)}">✗ closed</span>`;
    }
    let title;
    if (route.reason === "network") {
      title = `Both sides are open, but on differently named networks (${o.prices[best.buyEx].transfer.wd.join(", ")} → ` +
        `${o.prices[best.sellEx].transfer.dep.join(", ")}). Check that they are the same chain.`;
    } else {
      const missing = [best.buyEx, best.sellEx].filter((ex) => !o.prices[ex].transfer).map(name);
      title = `${missing.join(" and ")} ${missing.length > 1 ? "do" : "does"} not publish deposit/withdrawal status without an API key. Check on the exchange.`;
    }
    return `<span class="tag" title="${CA.esc(title)}">? unknown</span>`;
  }

  function sideHTML(networks) {
    if (!networks) return '<span class="muted" title="This exchange does not publish it">–</span>';
    if (!networks.length) return '<span class="neg">✗ closed</span>';
    const named = networks.filter((n) => n !== "*");
    return `<span class="pos" title="${CA.esc(named.join(", ") || "Open, network not listed")}">✓</span> <span class="muted">${CA.esc(shortList(named))}</span>`;
  }

  const SORTERS = {
    coin: (a, b) => a.o.base.localeCompare(b.o.base),
    net: (a, b) => (a.best ? a.best.net : -Infinity) - (b.best ? b.best.net : -Infinity),
    gross: (a, b) => (a.best ? a.best.gross : -Infinity) - (b.best ? b.best.gross : -Infinity),
    volume: (a, b) => (a.best ? a.best.volume : -Infinity) - (b.best ? b.best.volume : -Infinity),
  };

  function renderChips() {
    const chips = state.data.exchanges.map((e) => {
      if (!e.ok) {
        return `<span class="chip down" title="${CA.esc(e.error || "not responding")}"><span class="dot"></span>${CA.esc(e.name)}</span>`;
      }
      const on = !state.disabled.has(e.id);
      return `<button class="chip" data-ex="${CA.esc(e.id)}" aria-pressed="${on}"><span class="dot"></span>${CA.esc(e.name)}</button>`;
    });
    $("#chips").innerHTML = chips.join("");
  }

  function detailHTML(o, best) {
    const rows = Object.entries(o.prices)
      .sort((a, b) => a[1].ask - b[1].ask)
      .map(([ex, p]) => {
        let note = "";
        let dim = false;
        if (best && ex === best.buyEx) note = '<span class="tag buy">buy here</span>';
        else if (best && ex === best.sellEx) note = '<span class="tag sell">sell here</span>';
        else if (state.disabled.has(ex)) { note = '<span class="tag">hidden</span>'; dim = true; }
        else if (p.outlier) { note = '<span class="tag warn">price far from others</span>'; dim = true; }
        else if (p.wide) { note = '<span class="tag warn" title="The bid/ask gap on this exchange is very wide: the order book is nearly empty">thin order book</span>'; dim = true; }
        else if (p.volume < state.minVol) { note = '<span class="tag">low volume</span>'; dim = true; }
        return `<tr class="${dim ? "dim" : ""}">
          <td>${CA.esc(name(ex))}</td>
          <td class="num">${CA.price(p.bid)}</td>
          <td class="num">${CA.price(p.ask)}</td>
          <td class="num">${CA.usd(p.volume)}</td>
          <td class="num">${(p.fee * 100).toFixed(2)}%</td>
          <td class="left">${sideHTML(p.transfer && p.transfer.dep)}</td>
          <td class="left">${sideHTML(p.transfer && p.transfer.wd)}</td>
          <td class="left">${note}</td></tr>`;
      }).join("");
    return `<table class="subtable"><thead><tr>
      <th>Exchange</th><th>Bid (sell)</th><th>Ask (buy)</th><th>24h volume</th><th>Taker fee</th>
      <th class="left">Deposit</th><th class="left">Withdraw</th><th class="left"></th>
      </tr></thead><tbody>${rows}</tbody></table>`;
  }

  function render() {
    const data = state.data;
    if (!data) return;
    const query = state.search.trim().toUpperCase();
    const limit = data.settings.suspicious_pct;
    let compared = 0;
    let positive = 0;
    let rows = [];

    for (const o of data.opportunities) {
      const best = bestPair(o.prices);
      if (best) {
        compared++;
        best.suspicious = best.gross * 100 > limit;
        if (best.net > 0 && !best.suspicious) positive++;
      }
      if (query) {
        // Searching for a coin shows it whatever its spread.
        if (o.base.includes(query)) rows.push({ o, best });
        continue;
      }
      if (!best || best.net * 100 < state.minNet) continue;
      if (state.hideSuspicious && best.suspicious) continue;
      rows.push({ o, best });
    }

    const sorter = SORTERS[state.sort.key] || SORTERS.net;
    rows.sort((a, b) => state.sort.dir * sorter(a, b) || a.o.base.localeCompare(b.o.base));
    const shown = rows.slice(0, MAX_ROWS);

    $("#summary").textContent =
      `${compared} coins compared across exchanges · ${positive} with a positive net spread · ` +
      `showing ${shown.length}${rows.length > shown.length ? " of " + rows.length : ""}`;

    document.querySelectorAll("th.sortable").forEach((th) => {
      if (th.dataset.sort === state.sort.key) th.setAttribute("aria-sort", state.sort.dir < 0 ? "descending" : "ascending");
      else th.removeAttribute("aria-sort");
    });

    if (!shown.length) {
      $("#rows").innerHTML = `<tr><td colspan="8" class="muted" style="text-align:center;padding:28px">
        ${query ? "No coin matches “" + CA.esc(state.search) + "”." : "Nothing passes the filters right now. Try a lower minimum net spread or volume, or allow unknown transfers."}</td></tr>`;
      return;
    }

    $("#rows").innerHTML = shown.map(({ o, best }) => {
      const open = state.open.has(o.base);
      const base = CA.esc(o.base);
      const cells = best
        ? `<td class="left"><span class="ex buy">${CA.esc(name(best.buyEx))}</span> <span class="num">${CA.price(best.ask)}</span></td>
           <td class="left"><span class="ex sell">${CA.esc(name(best.sellEx))}</span> <span class="num">${CA.price(best.bid)}</span></td>
           <td class="num">${CA.pct(best.gross * 100)}</td>
           <td class="num ${CA.signClass(best.net)}"><b>${CA.pct(best.net * 100)}</b>${best.suspicious ? ' <span class="tag warn" title="A gap this big is usually a different token with the same ticker, or closed withdrawals">check</span>' : ""}</td>
           <td class="left">${routeHTML(o, best)}</td>
           <td class="num">${CA.usd(best.volume)}</td>`
        : `<td colspan="6" class="muted" style="text-align:center">No usable exchange pair with the current filters</td>`;
      return `<tr class="row${open ? " open" : ""}" data-coin="${base}">
          <td><span class="toggle">›</span> <span class="coin">${base}</span></td>${cells}
          <td class="muted num">${Object.keys(o.prices).length}</td></tr>` +
        (open ? `<tr class="detail"><td colspan="8">${detailHTML(o, best)}</td></tr>` : "");
    }).join("");
  }

  function update(data, error) {
    if (!data) {
      $("#empty").innerHTML = CA.noDataHTML(error);
      return;
    }
    const first = !state.data;
    state.data = data;
    data.exchanges.forEach((e) => { state.names[e.id] = e.name; });
    if (first) {
      $("#content").hidden = false;
      $("#empty").hidden = true;
    }
    renderChips();
    render();
  }

  function bind() {
    $("#minNet").value = String(state.minNet);
    $("#minVol").value = String(state.minVol);
    $("#hideSuspicious").checked = state.hideSuspicious;
    $("#transfer").value = state.transferMode;
    $("#transfer").addEventListener("change", (e) => {
      state.transferMode = e.target.value;
      CA.store.set("spatial.transfer", state.transferMode);
      render();
    });

    $("#search").addEventListener("input", (e) => { state.search = e.target.value; render(); });
    $("#minNet").addEventListener("change", (e) => {
      state.minNet = Number(e.target.value);
      CA.store.set("spatial.minNet", state.minNet);
      render();
    });
    $("#minVol").addEventListener("change", (e) => {
      state.minVol = Number(e.target.value);
      CA.store.set("spatial.minVol", state.minVol);
      render();
    });
    $("#hideSuspicious").addEventListener("change", (e) => {
      state.hideSuspicious = e.target.checked;
      CA.store.set("spatial.hideSuspicious", state.hideSuspicious);
      render();
    });
    $("#chips").addEventListener("click", (e) => {
      const chip = e.target.closest("button.chip");
      if (!chip) return;
      const ex = chip.dataset.ex;
      if (state.disabled.has(ex)) state.disabled.delete(ex);
      else state.disabled.add(ex);
      CA.store.set("spatial.disabled", [...state.disabled]);
      renderChips();
      render();
    });
    document.querySelector("thead").addEventListener("click", (e) => {
      const th = e.target.closest("th.sortable");
      if (!th) return;
      const key = th.dataset.sort;
      state.sort = state.sort.key === key ? { key, dir: -state.sort.dir } : { key, dir: key === "coin" ? 1 : -1 };
      CA.store.set("spatial.sort", state.sort);
      render();
    });
    $("#rows").addEventListener("click", (e) => {
      const row = e.target.closest("tr.row");
      if (!row) return;
      const coin = row.dataset.coin;
      if (state.open.has(coin)) state.open.delete(coin);
      else state.open.add(coin);
      render();
    });
  }

  bind();
  CA.poll("data/spatial.json", update, $("#status"));
})();
