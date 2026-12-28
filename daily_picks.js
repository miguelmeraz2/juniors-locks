/* v0.21.8 Daily picks and Parlay of the day, priced on Kalshi.
   Self-contained: reads model/daily_picks_results.json (built by
   `bash refresh_all.command` or `bash refresh_picks.command`) and exposes
   window.JLMarket:
     JLMarket.ready()            -> Promise, resolves once the file is read
     JLMarket.nfl(game)          -> {odds, edge, edgeValue, modelProb, marketProb, price, url, source, label} for an ESPN slate game, or null
     JLMarket.cdl(match)         -> {odds, edge, source} for a CDL match, or null
     JLMarket.mountParlay(el)    -> the NFL parlay of the day card (parlay_card.js)
   No model maths happens here: every number comes from the results file. */
(function () {
  "use strict";
  const ESPN_TO_NFLVERSE = { LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" };
  const STALE_HOURS = 6;
  let data = null,
    loading = null;

  function load() {
    if (!loading)
      loading = fetch("model/daily_picks_results.json", { cache: "no-store" })
        .then((r) => {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then((d) => (data = d))
        .catch(() => null);
    return loading;
  }

  const pct = (x, d = 0) => (x == null ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");
  const signed = (x) => {
    if (x == null) return "—";
    const v = Math.abs(x * 100).toFixed(1);
    return (v === "0.0" ? "" : x > 0 ? "+" : "−") + v + "¢";
  };
  const num = (x, d = 1) => (x == null || !Number.isFinite(x) ? "—" : (+x).toFixed(d));
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function ageHours() {
    if (!data) return null;
    return (Date.now() - Date.parse(data.kalshi_retrieved_at)) / 36e5;
  }
  function localDate() {
    const d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  const code = (abbr) => ESPN_TO_NFLVERSE[abbr] || abbr;

  function nfl(g) {
    if (!data || !g || !g.away || !g.home) return null;
    const away = code(g.away.team.abbreviation),
      home = code(g.home.team.abbreviation);
    const key = away + " @ " + home;
    const game = (data.games || []).find((x) => x.away === away && x.home === home);
    const best = game ? game.best_leg : null;
    if (!best) {
      if (game && game.flags && game.flags.length) return { odds: "—", edge: "Flagged", source: game.flags.join(" "), flagged: true };
      return game ? { odds: "—", edge: "None", source: "No side or total clears Kalshi's price after fees." } : null;
    }
    return {
      odds: best.label + " " + cents(best.ask),
      edge: signed(best.edge),
      label: best.label,
      leg: best,
      edgeValue: best.edge,
      modelProb: best.model_prob,
      marketProb: best.market_prob,
      price: best.ask,
      url: best.url,
      source: "Kalshi " + new Date(data.kalshi_retrieved_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + ". Model " + pct(best.model_prob) + " vs Kalshi " + pct(best.market_prob) + ".",
    };
  }

  // CDL: Kalshi's price is shown next to the model, never as an edge. The project's
  // CDL backtest (277 matches) found Kalshi more accurate than the model.
  function cdl(m) {
    if (!data || !m) return null;
    const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z]/g, "");
    const t1 = norm(m.team1),
      t2 = norm(m.team2);
    const rows = (data.cdl_compare || []).filter((r) => [norm(r.team1), norm(r.team2)].sort().join() === [t1, t2].sort().join());
    const r = rows.find((x) => norm(x.team) === t1) || rows[0];
    if (!r) return null;
    const p1 = norm(r.team) === t1 ? r.kalshi_mid : 1 - r.kalshi_mid;
    return {
      odds: "Kalshi " + m.team1 + " " + pct(p1),
      edge: "Not an edge",
      source: "as of " + new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }),
      url: r.url,
    };
  }




  function mountParlay(root) {
    if (!root) return;
    load().then(() => window.JLParlayCard.fromFile(root, data, { title: "NFL parlay of the day", sport: "nfl", more: root.dataset.plain ? null : { href: "kalshi_picks.html", text: "Bet Builder →" } }));
  }

  // v0.21.8: full detail for the NFL "Kalshi picks & parlay" tab.
  function mountDetails(body) {
    if (!body) return;
    body.replaceChildren();
    el("p", "Loading today's Kalshi picks…", body, "picks-note");
    Promise.all([load(), window.JLRecommend.ready()]).then(() => {
      body.replaceChildren();
      if (!data) {
        el("p", "NFL picks are not available right now. Check back soon.", body, "picks-note");
        return;
      }
      const age = ageHours();
      const stale = age > STALE_HOURS || data.date < localDate(); // a later day’s games are fine
      const when = new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
      el(
        "div",
        "Kalshi prices from " + when + " for games on " + data.date + ". " + data.markets_seen + " markets checked, " + data.legs_flagged + " contracts left out for data problems." +
          (stale ? " These prices are " + (data.date < localDate() ? "from an earlier day" : Math.round(age) + " hours old") + ". Check Kalshi before betting." : ""),
        body,
        "dp-banner" + (stale ? " dp-stale" : ""),
      );
      const top = el("div", null, body);
      top.dataset.plain = "1"; // the Bet Builder is on this page
      mountParlay(top);
      window.JLRecommend.list(body, [...window.JLRecommend.games("nfl"), ...window.JLRecommend.props("nfl")]); // v0.21.39: the same results as the game cards
      // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
      if (window.JLParlayBuilder) {
        const PB = window.JLParlayBuilder;
        PB.mount(body, { sport: "NFL", legs: () => PB.fromPicksFile(data), menu: () => PB.loadMenu("model/nfl_menu_results.json", data), empty: "No NFL bets right now." });
      }
    });
  }

  window.JLMarket = Object.assign(window.JLMarket || {}, { ready: load, nfl, cdl, mountParlay, mountDetails, data: () => data });
})();
