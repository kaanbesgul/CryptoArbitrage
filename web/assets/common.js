/* Shared helpers: header/footer, number formatting, polling the scanner's JSON. */
(function () {
  "use strict";

  const NAV = [
    ["index.html", "Home"],
    ["spatial.html", "Spatial"],
    ["triangular.html", "Triangular"],
    ["info.html", "Guide"],
    ["about.html", "About"],
    ["donate.html", "Donate"],
  ];

  const CA = (window.CA = {});

  CA.esc = (value) =>
    String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  const trimZeros = (text) => (text.includes(".") ? text.replace(/\.?0+$/, "") : text);

  /** Price with about five significant digits, never in exponent form. */
  CA.price = (n) => {
    if (n == null || !isFinite(n)) return "–";
    const a = Math.abs(n);
    if (a >= 1000) return n.toLocaleString("en-US", { maximumFractionDigits: 2 });
    if (a >= 1) return trimZeros(n.toFixed(4));
    if (a === 0) return "0";
    const decimals = Math.min(14, -Math.floor(Math.log10(a)) + 4);
    return trimZeros(n.toFixed(decimals));
  };

  CA.pct = (n, digits = 2) => (n == null || !isFinite(n) ? "–" : (n > 0 ? "+" : "") + n.toFixed(digits) + "%");
  CA.signClass = (n) => (n > 0 ? "pos" : n < 0 ? "neg" : "");

  CA.usd = (n) => {
    if (n == null || !isFinite(n)) return "–";
    for (const [limit, suffix] of [[1e9, "B"], [1e6, "M"], [1e3, "K"]]) {
      if (n >= limit) return "$" + trimZeros((n / limit).toFixed(1)) + suffix;
    }
    return "$" + Math.round(n);
  };

  CA.ago = (iso) => {
    const seconds = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
    if (seconds < 60) return seconds + "s ago";
    if (seconds < 3600) return Math.floor(seconds / 60) + "m ago";
    return Math.floor(seconds / 3600) + "h ago";
  };

  CA.store = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem("ca." + key);
        return raw == null ? fallback : JSON.parse(raw);
      } catch (_) {
        return fallback;
      }
    },
    set(key, value) {
      try {
        localStorage.setItem("ca." + key, JSON.stringify(value));
      } catch (_) { /* private mode: settings just won't stick */ }
    },
  };

  /**
   * Fetch `url` now and again after every scan. Keeps `statusEl` showing how fresh
   * the data is. Calls onData(data) after each successful fetch.
   */
  CA.poll = (url, onData, statusEl) => {
    let last = null;
    let error = null;
    let timer = null;

    function renderStatus() {
      if (!statusEl) return;
      let cls = "status";
      let text;
      if (!last) {
        cls += " error";
        text = error ? "No data yet" : "Loading…";
      } else {
        const age = (Date.now() - Date.parse(last.generated_at)) / 1000;
        const up = last.exchanges.filter((e) => e.ok).length;
        const stale = age > Math.max(90, 4 * (last.interval || 15));
        cls += error ? " error" : stale ? " stale" : " live";
        text = `${error ? "Connection lost · " : stale ? "Stale · " : "Live · "}updated ${CA.ago(last.generated_at)} · ${up}/${last.exchanges.length} exchanges`;
        const down = last.exchanges.filter((e) => !e.ok).map((e) => `${e.name}: ${e.error}`);
        statusEl.title = down.length ? "Not responding:\n" + down.join("\n") : "All exchanges responded";
      }
      statusEl.className = cls;
      statusEl.innerHTML = `<span class="dot"></span><span>${CA.esc(text)}</span>`;
    }

    async function tick() {
      clearTimeout(timer);
      let delay = 15000;
      if (!document.hidden) {
        try {
          const res = await fetch(url, { cache: "no-store" });
          if (!res.ok) throw new Error(res.status === 404 ? "no-data" : "HTTP " + res.status);
          last = await res.json();
          error = null;
          onData(last);
        } catch (e) {
          error = e;
          if (!last) onData(null, e);
        }
        if (last) delay = Math.min(60000, Math.max(5000, (last.interval || 15) * 1000));
      }
      renderStatus();
      timer = setTimeout(tick, delay);
    }

    document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
    setInterval(renderStatus, 1000);
    tick();
  };

  CA.noDataHTML = (error) => `
    <div class="notice">
      <p><b>No scan results yet.</b></p>
      <p>Start the scanner from the project folder:</p>
      <p><code>python -m arbitrage serve</code></p>
      <p class="muted">The first scan takes about 30 seconds while exchange markets load.${error && error.message !== "no-data" ? " (" + CA.esc(error.message) + ")" : ""}</p>
    </div>`;

  function renderLayout() {
    const page = location.pathname.split("/").pop() || "index.html";
    const links = NAV.map(([href, label]) =>
      `<a href="${href}"${href === page ? ' aria-current="page"' : ""}>${label}</a>`).join("");
    const header = document.getElementById("site-header");
    if (header) {
      header.innerHTML = `
        <div class="site-header"><div class="inner">
          <a class="brand" href="index.html"><img src="favicon.svg" alt="">CRYPTO ARBITRAGE</a>
          <button class="nav-toggle" aria-expanded="false" aria-controls="nav">Menu</button>
          <nav class="nav" id="nav">${links}</nav>
        </div></div>`;
      const toggle = header.querySelector(".nav-toggle");
      const nav = header.querySelector(".nav");
      toggle.addEventListener("click", () => {
        const open = nav.classList.toggle("open");
        toggle.setAttribute("aria-expanded", String(open));
      });
    }
    const footer = document.getElementById("site-footer");
    if (footer) {
      footer.innerHTML = `
        <div class="site-footer"><div class="inner">
          <nav>${links}</nav>
          <div>Prices are read from public exchange APIs and may be delayed. Nothing here is financial advice: check fees, volumes and transfer status yourself before you trade.</div>
          <div>cryptokandela@yahoo.com · © Kaan Beşgül · <a href="https://github.com/kaanbesgul/CryptoArbitrage">Source on GitHub</a></div>
        </div></div>`;
    }
  }

  renderLayout();
})();
