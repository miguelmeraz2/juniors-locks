"use strict";
/* v0.21.39 One result per game: Best Pick, Lean or Pass.
   model/recommend.py works the result out and saves it in model/recommendations_results.json. This file only
   finds and draws it, so every page shows the same call. Nothing is decided here.

   window.JLRecommend:
     ready(), reload()                 Promise, resolves once the file is read
     forGame(sport, g)                 NFL, NBA, NCAAF: g = the ESPN game (needs results.js)
     forSoccer(u), forCdl(m)           u, m = the match in its results file
     forKey(key)                       by the row's key
     games(sport), props(sport)        rows not started yet: "nfl", "nba", "cfb", "cdl", "laliga", "epl"
     parlay(name)                      {call, reason} for "mixed", "nfl", "nba" or "cfb", or null
     draw(parent, r)                   the result box: label, headline, our confidence against what we need, why
     draw(parent, r, "tag" | "line")   only the label; or the label, a small meter and the percent
     list(parent, rows, opts)          Best Picks, then Leans. opts: {open(row) -> href or click handler, props, limit}
     american(price)                   "−133"
   A row: see the top of model/recommend.py. forGame(), forSoccer() and forCdl() always return one: a game
   that isn't in the file yet has call null and says so. */
(function () {
  const LABEL = { best: "Best Pick", lean: "Lean", pass: "Pass" };
  let data = null,
    byKey = new Map(),
    loading = null;
  const fin = (x) => typeof x === "number" && Number.isFinite(x);
  const pct = (x) => Math.round(x * 100 + 1e-9) + "%";
  const letters = (s) => String(s || "").toLowerCase().replace(/[^a-z]/g, "");

  function use(d) {
    if (d && d.schema_version === 1 && Array.isArray(d.games)) {
      data = d;
      byKey = new Map(d.games.map((g) => [g.key, g]));
    }
    return data;
  }
  const read = () =>
    fetch("model/recommendations_results.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then(use)
      .catch(() => data);
  const ready = () => (loading ??= read());
  const reload = () => (loading = read());

  // A game that isn’t in the file has no result: call is null, which is not a Pass.
  const none = (reason) => ({ key: null, call: null, headline: "No result yet", reason, pick: null, win: null, projected: null, review: [], markets: [], started: false });
  const missing = () => none(data ? "We haven’t checked Kalshi’s price for this game yet. Our result appears once we have." : "Our picks can’t be loaded right now. Try again in a minute.");

  // ESPN lists some neutral-site games the other way round: the same row with home and away exchanged.
  function flip(r) {
    const turn = (s) => ({ home: "away", away: "home" })[s] || s;
    return Object.assign({}, r, {
      away: r.home, home: r.away, away_name: r.home_name, home_name: r.away_name,
      projected: r.projected && { away: r.projected.home, home: r.projected.away },
      win: r.win && Object.assign({}, r.win, { side: turn(r.win.side) }),
      pick: r.pick && Object.assign({}, r.pick, { team_side: turn(r.pick.team_side) }),
    });
  }
  function forGame(sport, g) {
    const rec = window.JLResults && window.JLResults.saved(sport, g);
    const r = rec && byKey.get(rec.key);
    if (!r) return missing();
    return r.away === rec.away ? r : flip(r);
  }
  const forSoccer = (u) => (u && (byKey.get(u.event_ticker) || (data && data.games.find((r) => r.home === u.home && r.away === u.away && Math.abs(Date.parse(r.start || r.date) - Date.parse(u.kickoff || u.date)) < 36 * 36e5)))) || missing();
  const forCdl = (m) => (m && m.date && byKey.get(new Date(m.date).toISOString().slice(0, 10) + "|" + [letters(m.team1), letters(m.team2)].sort().join("|"))) || missing();
  const forKey = (key) => byKey.get(key) || null;
  const upcoming = (r) => !r.started && !(Date.parse(r.start) <= Date.now());
  const games = (sport) => (data ? data.games.filter((r) => r.sport === sport && upcoming(r)) : []);
  const props = (sport) => (data ? (data.props || []).filter((r) => r.sport === sport && upcoming(r)) : []);
  const parlay = (name) => (data && data.parlays && data.parlays[name]) || null;

  // Fair American odds for a price: 0.57 -> "−133".
  function american(q) {
    if (!fin(q) || q <= 0 || q >= 1) return "—";
    return q > 0.5 ? "−" + Math.round((100 * q) / (1 - q)) : "+" + Math.round((100 * (1 - q)) / q);
  }

  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  const tag = (parent, r) => el("span", LABEL[r.call], parent, "call-tag call-" + r.call);
  function meter(parent, r, kind) {
    const m = el(kind, null, parent, "call-meter call-" + r.call);
    el("span", null, m).style.width = pct(r.pick.own);
    return m;
  }
  function draw(parent, r, how) {
    if (!r) return null;
    if (how === "tag") return tag(parent, r);
    const own = r.pick && fin(r.pick.own);
    if (how === "line") {
      const row = el("span", null, parent, "call-line");
      tag(row, r);
      if (own) {
        meter(row, r, "span");
        el("b", pct(r.pick.own), row);
      }
      row.title = r.reason;
      return row;
    }
    const box = el("div", null, parent, "call call-is-" + r.call);
    const top = el("div", null, box, "call-top");
    tag(top, r);
    el("strong", r.headline, top, "call-headline");
    if (r.pick) {
      const p = r.pick;
      const bet = [r.call === "pass" ? "Model lean: " + p.label : "", p.odds ? p.odds + " on Kalshi" : ""].filter(Boolean).join(" · ");
      if (bet) el("div", bet, box, "call-bet");
      if (own) {
        el("div", "Our confidence " + pct(p.own) + " · we need " + pct(p.required), box, "call-conf");
        el("i", null, meter(box, r, "div")).style.left = pct(p.required);
      }
    }
    el("div", r.reason, box, "call-why");
    return box;
  }

  // Soccer lists the home side first, CDL its first team, the others "away at home".
  const gameName = (r) => r.game || (["laliga", "epl"].includes(r.sport) ? r.home_name + " vs " + r.away_name : r.away_name + (r.sport === "cdl" ? " vs " : " at ") + r.home_name);
  // Best Picks first, then Leans. A page with neither says so.
  function list(parent, rows, opts) {
    const o = opts || {};
    const pick = (c) => rows.filter((r) => r.call === c).sort((a, b) => b.pick.own - a.pick.own);
    const best = pick("best"),
      leans = pick("lean"),
      box = el("div", null, parent, "dp-best call-list");
    const head = el("div", null, box, "picks-head");
    el("h2", "Best Picks", head);
    const n = (k, one) => k + " " + one + (k === 1 ? "" : "s");
    el("span", rows.length ? n(rows.length, "bet") + " checked: " + best.length + " Best, " + n(leans.length, "Lean") + ", " + (rows.length - best.length - leans.length) + " Pass" : "", head);
    if (!best.length) el("p", rows.length ? "No Best Pick right now. Nothing meets our tested rules, so we pass." : "We haven’t checked any Kalshi prices for these games yet.", box, "picks-note");
    const draw1 = (r, ol) => {
      const li = el("li", null, ol, "call-row"),
        go = o.open && o.open(r);
      tag(li, r);
      const a = el(go ? "a" : "strong", r.pick.label, li, "call-row-bet");
      if (typeof go === "string") a.href = go;
      else if (go) go(a);
      el("span", gameName(r) + " · " + r.pick.odds, li);
      if (fin(r.pick.own)) el("span", "our confidence " + pct(r.pick.own), li);
      if (/^https:\/\/kalshi\.com\//.test(r.pick.url || "")) Object.assign(el("a", "Kalshi ↗", li, "dp-link"), { href: r.pick.url, target: "_blank", rel: "noopener noreferrer" });
      el("small", r.reason, li);
    };
    if (best.length) {
      const ol = el("ol", null, box, "call-rows");
      best.forEach((r) => draw1(r, ol));
    }
    const shown = leans.slice(0, o.limit || 5);
    if (shown.length) {
      el("h3", "Leans", box);
      el("p", "Our model likes these, but they haven’t earned Best Pick.", box, "picks-note");
      const ol = el("ol", null, box, "call-rows");
      shown.forEach((r) => draw1(r, ol));
    }
    return box;
  }

  window.JLRecommend = { ready, reload, use, forGame, forSoccer, forCdl, forKey, games, props, parlay, draw, list, american, LABEL };
})();
