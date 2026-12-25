"use strict";
/* kalshi_prices.js (v0.21.38): Kalshi's moneyline, spread and total prices after its fee, with source, time
   checked and availability, and a filter for prices around even money.
   window.JLPrices:
     render(panel, game, league)   one game's prices inside a card panel (game as parsed by slate.js)
     forGame(game, league)         that game's saved prices, or null (kept after the first read)
     rows(box, kind, near)         the rows to show for one market (pure; tested)
   On kalshi_prices.html it also draws every game. Data: model/kalshi_prices_results.json. */
(function (root) {
  const NEAR = 120; // around even money: -120 to +120, after the fee
  const FEW = 5; // lines shown before "Show all"
  const OLD_MINUTES = 60;
  const KINDS = [["spread", "Spread"], ["moneyline", "Moneyline"], ["total", "Total"]];
  const SIDES = { spread: ["away", "home"], moneyline: ["away", "home"], total: ["over", "under"] };

  const isNear = (p) => !!p && Math.abs(p.odds) <= NEAR;
  const odds = (n) => (n > 0 ? "+" : "−") + Math.abs(n);
  const cents = (x) => +(x * 100).toFixed(1) + "¢";
  const signed = (x) => (x > 0 ? "+" + x : x < 0 ? "−" + Math.abs(x) : "PK");
  // How far a line is from a coin flip; a missing side sorts last.
  const offEven = (row, kind) => {
    const asks = SIDES[kind].map((s) => row[s]).filter(Boolean).map((p) => p.ask);
    return asks.length === 2 ? Math.abs(asks[0] - asks[1]) : 2;
  };

  function rows(box, kind, near) {
    const all = (box && box.rows) || [];
    return near ? all.filter((r) => SIDES[kind].some((s) => isNear(r[s]))) : all;
  }
  // The few lines closest to a coin flip, still in line order.
  function closest(list, kind, n) {
    const keep = new Set([...list].sort((a, b) => offEven(a, kind) - offEven(b, kind)).slice(0, n));
    return list.filter((r) => keep.has(r));
  }
  const started = (g, now) => Date.parse(g.start) <= now;

  root.JLPrices = { rows, closest, isNear, odds, signed, NEAR };
  if (typeof module !== "undefined") module.exports = root.JLPrices;
  if (typeof document === "undefined") return;

  function el(tag, text, parent, cls) {
    const e = document.createElement(tag);
    if (text !== null) e.textContent = text;
    if (cls) e.className = cls;
    if (parent) parent.append(e);
    return e;
  }
  let loading = null;
  function load() {
    loading ||= fetch("model/kalshi_prices_results.json", { cache: "no-store" }).then((r) => {
      if (!r.ok) throw Error("HTTP " + r.status);
      return r.json();
    });
    loading.catch(() => (loading = null)); // a later open tries again
    return loading;
  }

  function cell(tr, p, near, line) {
    const td = el("td", null, tr);
    if (!p) return void el("span", "No seller", td, "kp-none");
    if (near && !isNear(p)) return void el("span", "—", td, "kp-none").setAttribute("aria-label", "Not near even");
    const top = el("div", null, td, "kp-price");
    if (line) el("span", line, top, "kp-line");
    el("b", odds(p.odds), top);
    el("small", cents(p.ask) + " + " + cents(p.fee) + " fee", td);
    if (p.thin) el("small", "Few contracts", td, "kp-thin");
  }

  function table(parent, g, kind, near, all) {
    const box = g.markets[kind],
      found = rows(box, kind, near);
    if (!found.length) {
      el("p", !box ? "Kalshi hasn’t listed this market yet." : "No price near even money right now.", parent, "kp-empty");
      return 0;
    }
    const shown = all || kind === "moneyline" ? found : closest(found, kind, FEW);
    const t = el("table", null, parent, "kp-table"),
      hr = el("tr", null, el("thead", null, t)),
      heads = kind === "total" ? ["Over", "Under"] : [g.away.abbr, g.home.abbr];
    for (const h of heads) el("th", h, hr).scope = "col";
    const body = el("tbody", null, t);
    for (const r of shown) {
      const tr = el("tr", null, body);
      SIDES[kind].forEach((s) => {
        const line = kind === "spread" ? signed(s === "home" ? r.line : -r.line) : kind === "total" ? String(r.line) : "";
        cell(tr, r[s], near, line);
      });
    }
    return found.length - shown.length;
  }

  function sourceLine(parent, box) {
    const p = el("p", null, parent, "kp-source"),
      at = new Date(box.retrieved_at),
      minutes = (Date.now() - at) / 60000;
    p.append("Source: ");
    const a = el("a", "Kalshi", p);
    a.href = box.url;
    a.target = "_blank";
    a.rel = "noopener";
    const day = at.toDateString() === new Date().toDateString() ? "" : at.toLocaleDateString([], { month: "short", day: "numeric" }) + ", ";
    p.append(" · Checked " + day + at.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    if (minutes > OLD_MINUTES) el("span", " · Over an hour old, so check Kalshi before betting", p, "kp-thin");
  }

  function nearToggle(parent, on, change) {
    const label = el("label", null, parent, "kp-near"),
      box = el("input", null, label);
    box.type = "checkbox";
    box.checked = on;
    label.append(` Near even money (−${NEAR} to +${NEAR})`);
    box.onchange = () => change(box.checked);
  }
  function kindButtons(parent, kind, change) {
    const bar = el("div", null, parent, "kp-kinds");
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Market");
    for (const [id, name] of KINDS) {
      const b = el("button", name, bar);
      b.type = "button";
      b.setAttribute("aria-pressed", String(id === kind));
      b.onclick = () => {
        for (const x of bar.children) x.setAttribute("aria-pressed", String(x === b));
        change(id);
      };
    }
  }
  const feeNote = (d) => `Odds include Kalshi’s fee, worked out for a ${d.fee_order_size}-contract order.`;

  function market(parent, g, kind, near) {
    const draw = (all) => {
      parent.replaceChildren();
      const hidden = table(parent, g, kind, near, all);
      if (hidden) {
        const b = el("button", `Show ${hidden} more lines`, parent, "kp-more");
        b.type = "button";
        b.onclick = () => draw(true);
      }
      if (g.markets[kind]) sourceLine(parent, g.markets[kind]);
    };
    draw(false);
  }

  root.JLPrices.forGame = (game, league) =>
    load().then((d) => d.games.find((x) => x.id === String(game.id) && x.sport === league) || null, () => null);

  root.JLPrices.render = async function (panel, game, league) {
    panel.classList.add("kp");
    panel.replaceChildren();
    el("p", "Loading Kalshi prices…", panel, "kp-empty");
    let d;
    try {
      d = await load();
    } catch {
      panel.replaceChildren();
      delete panel.dataset.loaded; // opening the panel again retries
      el("p", "Kalshi prices couldn’t be loaded. Close and reopen this to try again.", panel, "kp-empty");
      return;
    }
    panel.replaceChildren();
    const g = d.games.find((x) => x.id === String(game.id) && x.sport === league);
    if (game.state !== "pre" || Date.parse(game.date) <= Date.now())
      return void el("p", "This game has started, so pregame prices are closed.", panel, "kp-empty");
    if (!g || !Object.keys(g.markets).length)
      return void el("p", "Kalshi hasn’t listed this game yet.", panel, "kp-empty");
    let kind = KINDS.find(([k]) => g.markets[k])[0],
      near = false;
    const bar = el("div", null, panel, "kp-bar"),
      out = el("div", null, null);
    const draw = () => market(out, g, kind, near);
    kindButtons(bar, kind, (k) => ((kind = k), draw()));
    nearToggle(bar, near, (v) => ((near = v), draw()));
    panel.append(out);
    el("p", feeNote(d), panel, "kp-source");
    draw();
  };

  async function page(host) {
    const asked = new URLSearchParams(location.search).get("sport"),
      sport = ["NFL", "NBA", "NCAAF"].includes(asked) ? asked : "NFL";
    document.getElementById("kp-title").textContent = { NFL: "NFL", NBA: "NBA", NCAAF: "College football" }[sport] + " Kalshi prices";
    el("p", "Loading Kalshi prices…", host, "kp-empty");
    let d;
    try {
      d = await load();
    } catch {
      host.replaceChildren();
      return void el("p", "Kalshi prices couldn’t be loaded. Reload the page to try again.", host, "empty");
    }
    host.replaceChildren();
    let kind = "spread",
      near = false;
    const bar = el("div", null, host, "kp-bar kp-pagebar"),
      note = el("p", feeNote(d), host, "kp-source"),
      grid = el("div", null, host, "grid");
    note.setAttribute("role", "status");
    const draw = () => {
      grid.replaceChildren();
      const mine = d.games.filter((g) => g.sport === sport && !started(g, Date.now())),
        listed = mine.filter((g) => rows(g.markets[kind], kind, near).length);
      note.textContent = feeNote(d) + (near ? ` ${listed.length} of ${mine.length} games have a price near even money.` : "");
      // Games Kalshi hasn't priced for this market are counted, not drawn as empty cards.
      for (const g of listed) {
        const card = el("article", null, grid, "game kp"),
          meta = el("div", null, card, "meta");
        el("span", new Date(g.start).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }), meta);
        const body = el("div", null, card, "kp-body");
        el("h2", g.away.name + " at " + g.home.name, body);
        market(el("div", null, body), g, kind, near);
      }
      const rest = mine.filter((g) => !g.markets[kind]).length;
      if (!listed.length) el("p", !mine.length ? "No games in the next 7 days." : near ? "No game has a price near even money in this market right now." : "Kalshi hasn’t listed this market for the next 7 days yet.", grid, "empty");
      else if (rest && !near) el("p", `${rest} more ${rest === 1 ? "game isn’t" : "games aren’t"} listed on Kalshi for this market yet.`, grid, "kp-source kp-rest");
    };
    kindButtons(bar, kind, (k) => ((kind = k), draw()));
    nearToggle(bar, near, (v) => ((near = v), draw()));
    draw();
  }
  const host = document.getElementById("kalshi-prices");
  if (host) page(host);
})(typeof window !== "undefined" ? window : globalThis);
