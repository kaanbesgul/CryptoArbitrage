/* Home page: a few live numbers from the latest scan. */
(function () {
  "use strict";

  const $ = (selector) => document.querySelector(selector);

  function card(label, value, hint, cls = "") {
    return `<div class="card"><div class="label">${label}</div>
      <div class="value ${cls}">${value}</div><div class="hint">${hint}</div></div>`;
  }

  async function bestTriangle() {
    try {
      const res = await fetch("data/triangular.json", { cache: "no-store" });
      if (!res.ok) return null;
      const data = await res.json();
      let best = null;
      for (const r of data.results) {
        for (const c of r.cycles) {
          if (!c.suspicious && (!best || c.net_pct > best.cycle.net_pct)) best = { name: r.name, cycle: c };
        }
      }
      return best;
    } catch (_) {
      return null;
    }
  }

  async function update(data) {
    if (!data) {
      $("#live").innerHTML = card("Scanner", "offline", "Run <code>python -m arbitrage serve</code> to see live numbers.");
      return;
    }
    const up = data.exchanges.filter((e) => e.ok).length;
    const compared = data.opportunities.filter((o) => o.net_pct != null).length;
    const top = data.opportunities.find((o) => o.net_pct != null && !o.suspicious);
    const names = Object.fromEntries(data.exchanges.map((e) => [e.id, e.name]));
    const tri = await bestTriangle();

    $("#live").innerHTML = [
      card("Exchanges online", `${up}/${data.exchanges.length}`, `Scanned ${CA.ago(data.generated_at)}`),
      card("Coins compared", compared.toLocaleString("en-US"), `Listed on 2+ exchanges with $${(data.settings.min_volume / 1000).toFixed(0)}K+ daily volume`),
      top
        ? card("Best spatial spread", `${CA.esc(top.base)} ${CA.pct(top.net_pct)}`,
            `Buy on ${CA.esc(names[top.buy.exchange])}, sell on ${CA.esc(names[top.sell.exchange])} · after fees · ` +
            (top.transfer && top.transfer.state === "open" ? "transfer open" : "transfer status unknown"), CA.signClass(top.net_pct))
        : card("Best spatial spread", "–", "No coin passes the filters"),
      tri
        ? card("Best triangular cycle", CA.pct(tri.cycle.net_pct, 3),
            `${CA.esc(tri.cycle.route.join(" → "))} on ${CA.esc(tri.name)} · after fees`, CA.signClass(tri.cycle.net_pct))
        : card("Best triangular cycle", "–", "No data yet"),
    ].join("");
  }

  CA.poll("data/spatial.json", update, $("#status"));
})();
