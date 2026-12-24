/* v0.21.1 NBA player projection math. Mirrors project()/prob_over() in
   model/nba_player_forecast.py; parity is checked by tests/test_nba_player_forecast.py.
   Projections are conditional on the player appearing. Not sportsbook lines. */
(function (root) {
  "use strict";
  const clip = (v, a, b) => Math.min(b, Math.max(a, v));
  const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

  function project(data, player, k, ctx = {}) {
    const m = data.models[k];
    if (!m) return null;
    if (m.kind === "Sum of components") {
      let s = 0;
      for (const part of m.parts) {
        const v = project(data, player, part, ctx);
        if (v === null) return null;
        s += v;
      }
      return s;
    }
    const team = ctx.opp ? data.teams[ctx.opp] : null;
    const factor = team ? num(team["allowed_" + k + "_factor"]) : null;
    const clipped = factor !== null ? clip(factor, 0.8, 1.25) : 1;
    const ewm = num(player.ewm?.[k]);
    const struct = num(player.struct?.[k]);
    if (m.kind === "EWMA") return ewm === null ? null : Math.max(0, ewm);
    if (m.kind === "Minutes x rate x opponent") {
      if (struct === null) return ewm === null ? null : Math.max(0, ewm);
      return Math.max(0, struct * clipped);
    }
    if (m.kind !== "Ridge") return null;
    const base = num(player.base?.[k]);
    if (base === null) return null;
    const rest = num(ctx.restDays) === null ? null : Math.min(10, ctx.restDays);
    const values = {
      home: num(ctx.home),
      rest_days: rest,
      b2b: rest === null ? null : Number(rest === 1),
      opp_pace_factor: team ? num(team.pace_factor) : null,
      ["opp_allowed_" + k + "_factor"]: factor,
      ["structural_" + k]: struct === null ? null : struct * clipped,
    };
    const c = m.context;
    let total = m.intercept + base;
    for (let i = 0; i < c.names.length; i++) {
      const v = values[c.names[i]];
      total += (c.coef[i] * ((v === null || v === undefined ? c.fill[i] : v) - c.mean[i])) / c.scale[i];
    }
    return Number.isFinite(total) ? Math.max(0, total) : null;
  }

  function bin(table, pred) {
    return table.bins.find((b) => b.upper === null || pred < b.upper) || table.bins[table.bins.length - 1];
  }
  function interp(x, xs, ys) {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    for (let i = 1; i < xs.length; i++)
      if (x <= xs[i]) return ys[i - 1] + ((ys[i] - ys[i - 1]) * (x - xs[i - 1])) / (xs[i] - xs[i - 1]);
    return ys[ys.length - 1];
  }
  // Empirical quantile of the outcome, from held-out residuals in the forecast's bin.
  function quantile(data, k, pred, level) {
    const t = data.models[k]?.residuals;
    if (!t || pred === null) return null;
    return Math.max(0, pred + interp(level, t.levels, bin(t, pred).q));
  }
  function probOver(data, k, pred, line) {
    const t = data.models[k]?.residuals;
    if (!t || pred === null || !Number.isFinite(line)) return null;
    const q = bin(t, pred).q.map((v) => v + pred);
    if (line < q[0]) return 0.975;
    if (line > q[q.length - 1]) return 0.025;
    const xs = [], ys = [];
    q.forEach((v, i) => {
      if (!xs.length || v > xs[xs.length - 1]) {
        xs.push(v);
        ys.push(t.levels[i]);
      }
    });
    return clip(1 - interp(line, xs, ys), 0.025, 0.975);
  }
  // Calendar date (US Eastern) of an ISO tip-off time, matching NBA log dates.
  function easternDate(iso) {
    const p = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(iso));
    const g = (t) => p.find((x) => x.type === t).value;
    return g("year") + "-" + g("month") + "-" + g("day");
  }
  function restDays(player, gameDay) {
    const d = (Date.parse(gameDay) - Date.parse(player.last_date)) / 86400000;
    return Number.isFinite(d) && d >= 1 ? d : null;
  }
  /* v0.21.42 next-game projections (model/nba_next_forecast.py): stats[k] = [mean, variance / mean].
     nextOver() mirrors chance() there; parity is checked by tests/test_nba_next_forecast.py. */
  const nameKey = (s) => s.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replaceAll("-", " ").replace(/[^a-z ]/g, "").replace(/\b(jr|sr|ii|iii|iv)\b/g, "").replaceAll(" ", "");
  function* outcomes([mu, phi]) {
    const r = mu / (phi - 1), q = 1 - 1 / phi;
    let p = Math.exp(-r * Math.log(phi)), total = p;
    for (let k = 0; ; k++) {
      yield total;
      p *= ((r + k) / (k + 1)) * q;
      total += p;
    }
  }
  function nextOver(stat, line) {
    if (!stat || !Number.isFinite(line)) return null;
    if (line < 0) return 1;
    let k = 0;
    for (const total of outcomes(stat)) if (k++ === Math.floor(line)) return clip(1 - total, 0.005, 0.995);
  }
  function nextQuantile(stat, level) {
    if (!stat) return null;
    let k = 0;
    for (const total of outcomes(stat)) {
      if (total >= level || k >= 200) return k;
      k++;
    }
  }
  // Give each player in the older file his next-game projection, matched by team and name.
  function attachNext(data, next) {
    if (!next || !Array.isArray(next.players)) return 0;
    const games = Object.fromEntries(next.games.map((g) => [g.id, g]));
    const byKey = new Map(next.players.map((p) => [p.team + "|" + nameKey(p.name), p]));
    let n = 0;
    for (const p of data.players) {
      let x = byKey.get(p.team + "|" + nameKey(p.name));
      if (!x) {
        // Traded since his last game: use his new team when only one player has the name.
        const same = next.players.filter((y) => nameKey(y.name) === nameKey(p.name));
        if (same.length === 1) x = same[0];
      }
      if (x && games[x.game]) {
        p.next = { ...x, date: games[x.game].date, starts: games[x.game].starts, injuries: games[x.game].injuries[x.team] };
        n++;
      }
    }
    return n;
  }
  const api = { project, quantile, probOver, easternDate, restDays, attachNext, nextOver, nextQuantile, nameKey };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.JLNbaPlayers = api;
})(typeof window !== "undefined" ? window : globalThis);
