/* v0.21.2 CDL browser math. Mirrors model/cdl.py (map_prob, series_dist, pregame, format_for).
   Parity with Python is checked by tests/test_cdl.py. */
(function (root) {
  "use strict";
  function mapProb(params, a, b, mode) {
    const d = a.overall - b.overall + ((a.modes || {})[mode] || 0) - ((b.modes || {})[mode] || 0);
    return 1 / (1 + Math.pow(10, (-params.scale * d) / 400));
  }
  function seriesDist(probs, bestOf) {
    const need = Math.floor((bestOf + 1) / 2);
    probs = probs.slice();
    while (probs.length < bestOf) probs.push(probs[probs.length - 1]);
    const dist = new Map();
    let frontier = new Map([["0-0", 1]]);
    while (frontier.size) {
      const next = new Map();
      for (const [k, pr] of frontier) {
        const [i, j] = k.split("-").map(Number), p = probs[i + j];
        for (const [ii, jj, q] of [[i + 1, j, p], [i, j + 1, 1 - p]]) {
          const key = ii + "-" + jj, target = ii === need || jj === need ? dist : next;
          target.set(key, (target.get(key) || 0) + pr * q);
        }
      }
      frontier = next;
    }
    let win = 0, full = 0, cover = 0;
    const scores = {};
    const keys = [...dist.keys()].sort((x, y) => {
      const [a1, a2] = x.split("-").map(Number), [b1, b2] = y.split("-").map(Number);
      return b1 - a1 || a2 - b2;
    });
    for (const k of keys) {
      const [i, j] = k.split("-").map(Number), v = dist.get(k);
      scores[k] = v;
      if (i === need) win += v;
      if (i + j === bestOf) full += v;
      if (i === need && i - j >= 2) cover += v;
    }
    return { p_win: win, p_full: full, p_cover15: cover, scores };
  }
  function pregame(ratings, params, team, season) {
    const r = ratings[team];
    if (!r) return { overall: 0, modes: {}, season, new: true };
    if (r.season < season) {
      const f = 1 - params.regress, modes = {};
      for (const [m, v] of Object.entries(r.modes)) modes[m] = v * f;
      return { overall: r.overall * f, modes, season };
    }
    return r;
  }
  function formatFor(formats, season, bestOf) {
    const ss = Object.keys(formats).map(Number);
    const order = [season, ...ss.filter((x) => x < season).sort((a, b) => b - a), ...ss.filter((x) => x > season).sort((a, b) => a - b)];
    for (const s of order) {
      const f = formats[String(s)] || {};
      if (f[String(bestOf)]) return { modes: f[String(bestOf)], exact: s === season };
      const keys = Object.keys(f).map(Number);
      if (keys.length) {
        const base = f[String(Math.max(...keys))];
        return { modes: Array.from({ length: bestOf }, (_, i) => base[i % base.length]), exact: false };
      }
    }
    return { modes: Array(bestOf).fill("Map"), exact: false };
  }
  function forecast(results, team1, team2, season, bestOf, modes) {
    const p = results.params, a = pregame(results.ratings, p, team1, season), b = pregame(results.ratings, p, team2, season);
    modes = modes || formatFor(results.formats, season, bestOf).modes;
    const probs = modes.map((m) => mapProb(p, a, b, m));
    return Object.assign({ map_probs: probs, modes }, seriesDist(probs, bestOf));
  }
  const api = { mapProb, seriesDist, pregame, formatFor, forecast };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CDLModel = api;
})(this);
