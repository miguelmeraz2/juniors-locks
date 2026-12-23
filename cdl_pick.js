"use strict";
/* v0.21.30 "Our pick" for a CDL match, moved out of cdl.js so the CDL page and the
   Today page show the same pick. Needs cdl_model.js, and daily_picks.js for Kalshi's price.
     JLCdlPick.ourPick(match, ratingsForecast) -> {f, kalshi, even, fav, dog, pFav, own, cover, spread, total} */
(function () {
  // v0.21.22: one pick per match. Every number on a card comes from one forecast ("our pick"):
  // the series win chance follows Kalshi's price when the daily picks file has one (a backtest of
  // 277 CDL matches found Kalshi more accurate than our ratings, and the best blend gave the
  // ratings 0% weight), otherwise our ratings. Our ratings then spread that win chance across
  // the maps, which gives the map spread, total maps and exact scores that Kalshi doesn't trade.
  const american = (p) => (!Number.isFinite(p) || p <= 0 || p >= 1 ? "—" : p >= 0.5 ? "−" + Math.round((100 * p) / (1 - p)) : "+" + Math.round((100 * (1 - p)) / p));
  const nick = (name) => String(name).split(" ").pop();
  function kalshiFor(m) {
    const d = window.JLMarket && typeof window.JLMarket.data === "function" ? window.JLMarket.data() : null;
    if (!d || !m.team1 || !m.team2) return null;
    const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z]/g, "");
    const t1 = norm(m.team1), t2 = norm(m.team2);
    const rows = (d.cdl_compare || []).filter((r) => [norm(r.team1), norm(r.team2)].sort().join() === [t1, t2].sort().join());
    const r = rows.find((x) => norm(x.team) === t1) || rows[0];
    const mid = r ? +r.kalshi_mid : NaN;
    if (!r || !(mid > 0 && mid < 1)) return null;
    return { p1: norm(r.team) === t1 ? mid : 1 - mid, url: r.url || null, asOf: d.kalshi_retrieved_at || null };
  }
  // Shift every map's win chance by the same amount (in log-odds) until the series win chance
  // equals the target. Keeps the ratings' map-by-map shape and makes the whole card agree.
  function shiftTo(f, bestOf, target) {
    if (!(target > 0 && target < 1) || Math.abs(f.p_win - target) < 1e-9) return f;
    const lg = (p) => Math.log(p / (1 - p)), sg = (x) => 1 / (1 + Math.exp(-x));
    const at = (d) => f.map_probs.map((p) => sg(lg(Math.min(Math.max(p, 1e-6), 1 - 1e-6)) + d));
    let lo = -20, hi = 20;
    for (let i = 0; i < 80; i++) {
      const mid = (lo + hi) / 2;
      if (CDLModel.seriesDist(at(mid), bestOf).p_win < target) lo = mid; else hi = mid;
    }
    const probs = at((lo + hi) / 2);
    return Object.assign({}, f, { map_probs: probs }, CDLModel.seriesDist(probs, bestOf));
  }
  function ourPick(m, ratingsForecast) {
    const k = kalshiFor(m);
    const f = k ? shiftTo(ratingsForecast, m.best_of, k.p1) : ratingsForecast;
    const t1 = f.p_win >= 0.5, own = t1 ? ratingsForecast.p_win : 1 - ratingsForecast.p_win, fav = t1 ? m.team1 : m.team2, dog = t1 ? m.team2 : m.team1;
    const pFav = t1 ? f.p_win : 1 - f.p_win;
    const need = (m.best_of + 1) / 2;
    let cover = 0; // favourite wins by two or more maps
    for (const [key, v] of Object.entries(f.scores)) {
      const [a, b] = key.split("-").map(Number), fw = t1 ? a : b, dw = t1 ? b : a;
      if (fw === need && fw - dw >= 2) cover += v;
    }
    // Total maps: the line (x.5) whose over chance is closest to even.
    let total = null;
    for (let n = need; n < m.best_of; n++) {
      let over = 0;
      for (const [key, v] of Object.entries(f.scores)) { const [a, b] = key.split("-").map(Number); if (a + b > n) over += v; }
      if (!total || Math.abs(over - 0.5) < Math.abs(total.over - 0.5)) total = { line: n + 0.5, over };
    }
    // Map spread: the side of the ±1.5 maps line we think is more likely.
    const spread = cover >= 0.5 ? { label: nick(fav) + " −1.5", p: cover } : { label: nick(dog) + " +1.5", p: 1 - cover };
    return { f, kalshi: k, even: Math.abs(f.p_win - 0.5) < 1e-9, fav, dog, pFav, own, cover, spread, total };
  }

  window.JLCdlPick = { ourPick, american, nick };
})();
