"use strict";
/* v0.21.12 confidence tiers: Strong / Lean / Pass next to each game's model outlook.
   Rules and backtest evidence come from model/confidence.json (python3 model/confidence.py).
   Only bets priced -150 to +400 (Kalshi ask 20c to 60c) are considered, game-level markets
   only (spread, total, moneyline). No model maths happens here: model chances, prices
   and edges come from the picks files, read through window.JLMarket (NFL) and
   window.JLKalshi (NBA, NCAAF).

   window.JLConfidence:
     ready()                    Promise, resolves once confidence.json is read
     tier(sport, kind, ask, edge, flagged) -> {tier, bucket, evidence}
     forGame(sport, espnGame)   -> {tier, leg, reason} or null (no picks file for the game)
     mount(slot, sport, espnGame)  fills slot with the badge (async; empty if no data)
     mountFile(slot, sport, fileGame, file)  the same for a game straight from a picks file
     mountCdl(slot, match, f)   the same for a CDL match card (f = CDLModel forecast)
*/
(function () {
  const ESPN_TO_NFLVERSE = { LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" };
  const LABEL = { strong: "Strong", lean: "Lean", pass: "Pass" };
  let conf = null,
    loading = null;
  function ready() {
    if (!loading)
      loading = fetch("model/confidence.json", { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => (conf = d))
        .catch(() => null);
    return loading;
  }
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  const cents = (x) => Math.round(x * 100) + "¢";
  const pct = (x) => Math.round(x * 100) + "%";
  const signed = (x) => (x >= 0 ? "+" : "−") + Math.abs(x * 100).toFixed(1) + "¢";
  const american = (p) => (p >= 0.5 ? "−" + Math.round((100 * p) / (1 - p)) : "+" + Math.round((100 * (1 - p)) / p));
  const kalshiFee = (p) => Math.ceil(0.07 * p * (1 - p) * 100 - 1e-9) / 100;

  function evidenceFor(sport, kind) {
    const list = (conf && conf.sports && conf.sports[sport]) || [];
    return list.find((e) => (e.kinds || []).includes(kind)) || null;
  }
  function bucketFor(ev, edge) {
    let best = null;
    for (const b of (ev && ev.buckets) || []) if (edge + 1e-9 >= b.min_edge && (!best || b.min_edge > best.min_edge)) best = b;
    return best;
  }
  // Mirror of model/confidence.py tier(); tests/test_confidence.py keeps the two in step.
  function tier(sport, kind, ask, edge, flagged) {
    const r = (conf && conf.rules) || { max_price: 0.6, min_edge: 0.01, strong_min_bets: 100 };
    const ev = evidenceFor(sport, kind);
    if (flagged || ask == null || edge == null || ask > r.max_price || ask < (r.min_price || 0) || edge < r.min_edge) return { tier: "pass", bucket: null, evidence: ev };
    const b = bucketFor(ev, edge);
    if (!b) return { tier: "lean", bucket: null, evidence: ev };
    if (b.hi < 0) return { tier: "pass", bucket: b, evidence: ev };
    if (b.lo > 0 && (b.bets || 0) >= r.strong_min_bets) return { tier: "strong", bucket: b, evidence: ev };
    return { tier: "lean", bucket: b, evidence: ev };
  }

  const isGameLeg = (l) => l && l.kind !== "prop" && Number.isFinite(+l.ask) && Number.isFinite(+l.edge);
  // Best game-level bet priced -150 or better (by edge), plus the best one at any price.
  function pickLeg(legs, maxPrice, minPrice) {
    const seen = new Set(),
      ok = [];
    for (const l of legs) {
      if (!isGameLeg(l)) continue;
      const k = l.ticker ? l.ticker + ":" + l.side : l.label;
      if (seen.has(k)) continue;
      seen.add(k);
      if (l.ask <= maxPrice && l.ask >= (minPrice || 0) && !(l.flags && l.flags.length)) ok.push(l);
    }
    ok.sort((a, b) => b.edge - a.edge);
    return ok[0] || null;
  }

  // The picks file's game for an ESPN slate game: {x, d} or null.
  function fileGame(sport, g) {
    if (!g || !g.away || !g.home) return null;
    if (sport === "NFL") {
      const M = window.JLMarket,
        d = M && M.data ? M.data() : null;
      if (!d) return null;
      const code = (a) => ESPN_TO_NFLVERSE[a] || a;
      const away = code(g.away.team.abbreviation),
        home = code(g.home.team.abbreviation);
      const x = (d.games || []).find((y) => y.away === away && y.home === home);
      return x ? { x, d } : null;
    }
    const kx = window.JLKalshi ? window.JLKalshi.get(sport) : null;
    if (!kx) return null;
    const x = kx.game(g),
      d = kx.data();
    return x && d ? { x, d } : null;
  }
  // Every game-level leg the picks file has for one of its games.
  function legsOf(x, d) {
    const key = x.away + " @ " + x.home;
    const legs = (d.picks || []).filter((l) => l.game === key || (x.key && l.game_key === x.key));
    for (const l of [x.best_leg, x.best_even_leg, ...(x.legs || [])]) if (l) legs.push(l);
    return { legs, flags: x.flags || [] };
  }
  function resultFor(sport, src) {
    const r = (conf && conf.rules) || {};
    const flagged = src.flags.length > 0;
    const leg = pickLeg(src.legs, r.max_price || 0.6, r.min_price || 0);
    const t = tier(sport, leg ? leg.kind : "spread", leg ? leg.ask : null, leg ? leg.edge : null, flagged);
    return Object.assign(t, { leg, flagged, flags: src.flags });
  }

  function forGame(sport, g) {
    const f = fileGame(sport, g);
    return f ? resultFor(sport, legsOf(f.x, f.d)) : null;
  }

  function reasonText(r) {
    const min = ((conf && conf.rules && conf.rules.min_edge) || 0.01) * 100;
    // Files written before v0.21.19 say "The team model does not know this."; the card only talks about our pick.
    if (r.flagged) return "Game flagged: " + r.flags.join(" ").replace(/The team model does not know this\./g, "Our pick may not reflect this yet.");
    if (!r.leg) return "No spread, total or moneyline priced −150 to +400 with a model estimate yet.";
    if (r.leg.edge < min / 100) return "Nothing priced −150 to +400 beats Kalshi by " + min + "¢ after fees.";
    if (r.tier === "pass" && r.bucket) return "Backtested bets with this edge lost " + Math.abs(r.bucket.roi * 100).toFixed(0) + "%" + (r.bucket.bets ? " over " + r.bucket.bets + " bets" : "") + ".";
    if (r.tier === "strong") return "Backtested bets with this edge made money (95% interval above zero).";
    return r.bucket ? "Beats Kalshi after fees, but the backtest can’t tell edges this size from luck." : "Beats Kalshi after fees, but there is no backtest for this sport yet.";
  }

  function render(slot, r, sport, opts) {
    slot.textContent = "";
    const box = el("div", null, slot, "conf conf-" + r.tier);
    const head = el("div", null, box, "conf-head");
    el("span", "Confidence", head, "conf-label");
    el("span", LABEL[r.tier], head, "conf-badge");
    // v0.21.19: game cards pass {noBet: true}: the box rates our pick's game, and naming a
    // different bet under the pick read like a second call.
    if (r.leg && !(opts && opts.noBet)) {
      const bet = el("div", null, box, "conf-bet");
      const name = r.leg.url ? el("a", r.leg.label, bet) : el("b", r.leg.label, bet);
      if (r.leg.url) {
        name.href = r.leg.url;
        name.target = "_blank";
        name.rel = "noopener noreferrer";
      }
      el("span", " " + cents(r.leg.ask) + " (" + american(r.leg.ask) + ") · model " + pct(r.leg.model_prob) + " · " + signed(r.leg.edge), bet, "conf-nums");
    }
    el("div", reasonText(r), box, "conf-why");
    const ev = r.evidence;
    box.title = (ev ? ev.summary + " Source: " + ev.source + ". " : "") + ((conf && conf.rules && conf.rules.text) || "");
    box.setAttribute("aria-label", "Confidence " + LABEL[r.tier] + ". " + reasonText(r));
    return box;
  }

  function waitFor(sport) {
    const waits = [ready()];
    if (sport === "NFL" && window.JLMarket && window.JLMarket.ready) waits.push(window.JLMarket.ready());
    const kx = sport !== "NFL" && window.JLKalshi ? window.JLKalshi.get(sport) : null;
    if (kx) waits.push(kx.ready());
    return Promise.all(waits);
  }
  function mount(slot, sport, g, opts) {
    return waitFor(sport).then(() => {
      const r = forGame(sport, g);
      // v0.21.28: a game card only shows the box when there is something to say; "Pass" is left out.
      if (r && !(opts && opts.noBet && r.tier === "pass")) render(slot, r, sport, opts);
      return r;
    });
  }
  // For the "Model outlook" cards on the Kalshi picks pages, which already hold the
  // picks file's own game (x) and file (d).
  function mountFile(slot, sport, x, d) {
    return ready().then(() => {
      if (!x || !d) return null;
      const r = resultFor(sport, legsOf(x, d));
      render(slot, r, sport);
      return r;
    });
  }

  // CDL: Kalshi's match-winner mid price from the daily picks file; the fee is added to
  // the mid (no ask in that file), so the edge is slightly flattering, never harsher.
  function cdlResult(m, f) {
    const d = window.JLMarket && window.JLMarket.data ? window.JLMarket.data() : null;
    if (!d || !m || !f) return null;
    const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z]/g, "");
    const t1 = norm(m.team1),
      t2 = norm(m.team2);
    const rows = (d.cdl_compare || []).filter((r) => [norm(r.team1), norm(r.team2)].sort().join() === [t1, t2].sort().join());
    const r = rows.find((x) => norm(x.team) === t1) || rows[0];
    if (!r || !Number.isFinite(+r.kalshi_mid)) return null;
    const q1 = norm(r.team) === t1 ? r.kalshi_mid : 1 - r.kalshi_mid;
    const max = (conf && conf.rules && conf.rules.max_price) || 0.6,
      min = (conf && conf.rules && conf.rules.min_price) || 0;
    const sides = [
      [m.team1, f.p_win, q1],
      [m.team2, 1 - f.p_win, 1 - q1],
    ]
      .filter(([, , q]) => q >= min && q > 0 && q <= max)
      .map(([team, p, q]) => ({ kind: "moneyline", label: team + " to win", ask: q, model_prob: p, edge: p - q - kalshiFee(q), url: r.url }))
      .sort((a, b) => b.edge - a.edge);
    const leg = sides[0] || null;
    return Object.assign(tier("CDL", "moneyline", leg ? leg.ask : null, leg ? leg.edge : null, false), { leg, flagged: false, flags: [] });
  }
  function mountCdl(slot, m, f) {
    const waits = [ready()];
    if (window.JLMarket && window.JLMarket.ready) waits.push(window.JLMarket.ready());
    return Promise.all(waits).then(() => {
      const r = cdlResult(m, f);
      if (r) render(slot, r, "CDL");
      return r;
    });
  }

  window.JLConfidence = { ready, tier, forGame, mount, mountFile, mountCdl, _pickLeg: pickLeg, _fee: kalshiFee };
})();
