/* v0.21.8 Daily picks and Parlay of the day, priced on Kalshi.
   Self-contained: reads model/daily_picks_results.json (built by
   `bash refresh_all.command` or `bash refresh_picks.command`) and exposes
   window.JLMarket:
     JLMarket.ready()            -> Promise, resolves once the file is read
     JLMarket.nfl(game)          -> {odds, edge, edgeValue, modelProb, marketProb, price, url, source, label} for an ESPN slate game, or null
     JLMarket.cdl(match)         -> {odds, edge, source} for a CDL match, or null
     JLMarket.mountParlay(el)    -> renders the parlay, top picks and game analytics into el
   No model maths happens here: every number comes from the results file. */
(function () {
  "use strict";
  const ESPN_TO_NFLVERSE = { LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" };
  const STALE_HOURS = 6;
  let data = null,
    loading = null,
    failed = null;

  function load() {
    if (!loading)
      loading = fetch("model/daily_picks_results.json", { cache: "no-store" })
        .then((r) => {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then((d) => (data = d))
        .catch((e) => {
          failed = e.message;
          return null;
        });
    return loading;
  }

  const pct = (x, d = 0) => (x == null ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");
  const signed = (x) => {
    if (x == null) return "—";
    const v = Math.abs(x * 100).toFixed(1);
    return (v === "0.0" ? "" : x > 0 ? "+" : "−") + v + "¢";
  };
  // v0.21.12: the single-pick price band, from the picks file (PICK_PRICE in model/daily_picks.py).
  function priceBand() {
    const b = (data && data.settings && data.settings.pick_price) || [0.35, 0.60];
    return Math.round(b[0] * 100) + "–" + Math.round(b[1] * 100) + "¢ (about +" + Math.round((100 * (1 - b[0])) / b[0]) + " to −" + Math.round((100 * b[1]) / (1 - b[1])) + ")";
  }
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

  // ---------------------------------------------------------------- render
  function legsTable(parent, legs, withWhy, isParlay) {
    const wrap = el("div", null, parent, "picks-wrap");
    const t = el("table", null, wrap, "picks-table dp-table");
    const hr = el("tr", null, el("thead", null, t));
    for (const [x, c] of [
      ["Pick (Kalshi contract)", ""],
      ["Game", ""],
      ["Buy at", "num"],
      ["Model chance", "num"],
      ["Kalshi chance", "num"],
      ["Edge after fee", "num"],
      ["Open contracts", "num"],
      ["Kalshi", ""],
    ])
      el("th", x, hr, c);
    const X = isParlay ? null : window.JLExtras; // v0.21.10 stake + price move columns (singles only)
    if (X) X.headCells(hr);
    const body = el("tbody", null, t);
    for (const p of legs) {
      const tr = el("tr", null, body);
      const td = el("td", null, tr);
      el("strong", p.label, td);
      el("small", (p.side === "yes" ? "Buy YES on “" : "Buy NO on “") + (p.market || "").replace(/\?$/, "") + "”", td);
      el("td", p.game, tr, "dp-nowrap");
      el("td", cents(p.ask) + " + " + cents(p.fee) + " fee", tr, "num");
      el("td", pct(p.model_prob), tr, "num");
      el("td", pct(p.market_prob), tr, "num");
      el("td", signed(p.edge), tr, "num " + (p.edge >= 0 ? "dp-pos" : "dp-neg"));
      el("td", p.open_interest == null ? "—" : Math.round(p.open_interest).toLocaleString(), tr, "num");
      const lk = el("td", null, tr);
      if (p.url) {
        const a = el("a", "Open ↗", lk, "dp-link");
        a.href = p.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
      }
      if (X) X.legCells(tr, p);
      if (withWhy) {
        const w = el("tr", null, body, "dp-why");
        const c = el("td", null, w);
        c.colSpan = X ? 10 : 8;
        c.textContent = whyText(p);
      }
    }
    return t;
  }

  function whyText(p) {
    const w = p.why || {};
    if (p.kind === "prop")
      return [
        w.position ? w.position : null,
        "model projection " + num(w.estimate),
        "season average " + num(w.season_avg) + " over " + w.games + " games",
        "last 5: " + (w.last5 || []).map((v) => num(v, 0)).join(", "),
        "player model " + pct(w.player_model_prob) + " blended 30/70 with Kalshi " + pct(w.kalshi_mid),
        w.injury ? "injury report: " + w.injury : "not on the injury report",
      ]
        .filter(Boolean)
        .join(" · ");
    const parts = [];
    if (w.line_margin != null) parts.push("sportsbook line " + (w.line_margin > 0 ? "+" : "") + num(w.line_margin) + " for this team, team model alone " + (w.model_margin > 0 ? "+" : "") + num(w.model_margin));
    if (w.line_total != null) parts.push("sportsbook total " + num(w.line_total) + ", model-adjusted " + num(w.model_total));
    parts.push(w.similar_games + " past games with a similar line");
    parts.push("model weight " + num(w.weight_on_model, 2) + " (fitted on " + w.backtest_games + " games)");
    return parts.join(" · ");
  }

  function parlayBlock(parent, p, open) {
    const box = el(open ? "div" : "details", null, parent, "dp-parlay");
    const head = el(open ? "div" : "summary", null, box, "picks-head");
    el("h2", p.name, head);
    el("span", p.about, head);
    const sum = el("div", null, box, "dp-sum");
    const stat = (k, v, cls) => {
      const s = el("div", null, sum, "dp-stat " + (cls || ""));
      el("b", v, s);
      el("span", k, s);
    };
    stat("model chance all " + p.legs.length + " hit", pct(p.combined_model_prob, 1), "dp-big");
    stat("Kalshi's chance", pct(p.combined_market_prob, 1));
    stat("pays per $1 staked", "≈" + num(p.payout_multiple, 2) + "x");
    stat("cost per $1 payout, with fees", "$" + num(p.price_with_fees, 2));
    stat("expected return", signed(p.ev_per_dollar).replace("¢", "¢ per $"));
    if (window.JLExtras && window.JLExtras.parlayCost) window.JLExtras.parlayCost(box, p);
    const act = el("div", null, box, "dp-actions");
    const openAll = el("button", "Open all " + p.legs.length + " legs on Kalshi", act);
    openAll.type = "button";
    openAll.onclick = () => {
      let blocked = 0;
      for (const l of p.legs) if (l.url && !window.open(l.url, "_blank", "noopener")) blocked++;
      msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s). Allow pop-ups for this page, or use the Open links below." : "Opened " + p.legs.length + " Kalshi pages. Add each leg to a Combo there.";
    };
    const copy = el("button", "Copy parlay", act);
    copy.type = "button";
    copy.onclick = () => {
      const text = parlayText(p);
      const done = () => (msg.textContent = "Copied the legs to your clipboard.");
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
      else fallbackCopy(text, done);
    };
    const msg = el("span", "", act, "picks-note");
    legsTable(box, p.legs, true, true);
    if (window.JLExtras) window.JLExtras.parlayStake(box, p);
    el(
      "p",
      "Kalshi has no link that pre-fills a combo, so each leg opens its own Kalshi page. There, pick the same side (YES or NO) and add it to a Combo. Kalshi quotes its own combo price, so check it against the numbers here.",
      box,
      "picks-note",
    );
    el("p", "How the legs were chosen: " + p.rule + " " + p.note, box, "picks-note");
    el(
      "p",
      "This is not a lock. " + pct(p.combined_model_prob, 0) + " means it loses about " + Math.round((1 - p.combined_model_prob) * 10) + " times in 10.",
      box,
      "picks-note dp-warn",
    );
  }

  function parlayText(p) {
    const lines = [p.name + " (" + data.date + ", Kalshi prices " + data.kalshi_retrieved_at + ")"];
    p.legs.forEach((l, i) =>
      lines.push((i + 1) + ". " + (l.side === "yes" ? "YES " : "NO ") + (l.market || l.label) + " | " + l.game + " | buy at " + cents(l.ask) + " | model " + pct(l.model_prob) + " | " + (l.url || "")),
    );
    lines.push("Model chance all hit: " + pct(p.combined_model_prob, 1) + " (Kalshi " + pct(p.combined_market_prob, 1) + "), pays about " + num(p.payout_multiple, 2) + "x. Not guaranteed.");
    return lines.join("\n");
  }
  function fallbackCopy(text, done) {
    const t = el("textarea", text, document.body);
    t.select();
    try {
      document.execCommand("copy");
      done();
    } finally {
      t.remove();
    }
  }

  function gameBlock(parent, g) {
    const d = el("details", null, parent, "dp-game");
    const s = el("summary", null, d);
    el("strong", g.away + " @ " + g.home, s);
    const o = g.outlook;
    // v0.21.15: lead with our pick (line blended with the model); the raw team model is labelled.
    const P = window.JLPrediction,
      pred = P ? P.fromNFL(g, data) : null;
    el(
      "span",
      " · " +
        kickoff(g) +
        (pred ? " · " + P.summary(pred) + (pred.total != null ? " · total " + num(pred.total) : "") : o ? " · " + o.favourite + " " + pct(o.favourite_win) + " to win · total " + num(o.total_line) : "") +
        (g.best_leg ? " · best: " + g.best_leg.label + " " + signed(g.best_leg.edge) : " · no side/total edge") +
        (g.flags.length ? " · ⚠ " + g.flags.length + " flag" + (g.flags.length > 1 ? "s" : "") : ""),
      s,
    );
    if (pred) P.banner(d, pred);
    const grid = el("div", null, d, "dp-grid");
    const oc = el("div", null, grid, "dp-card dp-outlook");
    el("h4", "Model outlook", oc);
    if (window.JLConfidence) window.JLConfidence.mountFile(el("div", null, oc, "conf-slot conf-float"), "NFL", g, data); // v0.21.12 confidence tier
    if (o) {
      const lead = el("p", null, oc);
      lead.textContent =
        o.favourite + " wins " + pct(o.favourite_win) + " of the time in past games with this line (Kalshi " + pct(o.kalshi_win) + "). " +
        "The raw team model has " + (o.model_margin_home >= 0 ? g.home + " by " + num(o.model_margin_home) : g.away + " by " + num(-o.model_margin_home)) +
        " and " + num(o.total_model) + " points; after the backtest weighting the total is " + num(o.total_blend) + " vs the line " + num(o.total_line) + ".";
    }
    const bl = el("p", null, oc);
    bl.textContent = g.best_leg
      ? "Best side/total on Kalshi: " + g.best_leg.label + " at " + cents(g.best_leg.ask) + ", model " + pct(g.best_leg.model_prob) + ", edge " + signed(g.best_leg.edge) + "."
      : "No side or total clears Kalshi's price after fees" + (g.flags.length ? " (game flagged)." : ".");
    if (g.top_props && g.top_props.length) {
      el("b", "Best props:", oc);
      const ul = el("ul", null, oc, "dp-props");
      for (const p of g.top_props) {
        const li = el("li", p.label + " at " + cents(p.ask) + " · model " + pct(p.model_prob) + " · " + signed(p.edge) + " ", ul);
        if (p.url) {
          const a = el("a", "Open ↗", li, "dp-link");
          a.href = p.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
      }
    } else el("p", "No prop clears Kalshi's price with clean data.", oc);
    const card = (title) => {
      const c = el("div", null, grid, "dp-card");
      el("h4", title, c);
      return c;
    };
    const m = card("Model vs market");
    const kv = (c, k, v) => {
      const r = el("div", null, c, "dp-kv");
      el("span", k, r);
      el("b", v, r);
    };
    kv(m, "Sportsbook line (home)", g.line_spread_home == null ? "—" : (g.line_spread_home > 0 ? g.home + " −" : g.away + " −") + num(Math.abs(g.line_spread_home)));
    kv(m, "Team model alone, margin (home)", g.model ? num(g.model.home_margin) : "—");
    kv(m, "Sportsbook total", num(g.line_total));
    kv(m, "Model total", g.model ? num(g.model.total) : "—");
    for (const t of [g.away, g.home])
      if (g.kalshi_win && g.kalshi_win[t] != null) kv(m, t + " win: Kalshi / line history", pct(g.kalshi_win[t]) + " / " + pct(g.line_win_history[t]));
    const e = card("Efficiency (last 8 games, shrunk)");
    if (g.efficiency)
      for (const [k, lab] of [
        ["off_epa", "Offense EPA/play"],
        ["def_epa_allowed", "Defense EPA allowed"],
        ["off_success", "Offense success rate"],
        ["dropback_epa", "Dropback EPA"],
        ["games", "Games in sample"],
      ])
        kv(e, lab + " (" + g.away + " / " + g.home + ")", num(g.efficiency.away[k], k === "games" ? 0 : 3) + " / " + num(g.efficiency.home[k], k === "games" ? 0 : 3));
    else el("p", "No efficiency data.", e);
    const f = card("Recent form and QBs");
    for (const [t, form, qb] of [
      [g.away, g.away_form, g.away_qb],
      [g.home, g.home_form, g.home_qb],
    ])
      kv(f, t + " (QB " + (qb || "?") + ")", (form || []).map((x) => x.result + " " + x.score + (x.home ? " v " : " @ ") + x.opp).join(", ") || "—");
    kv(f, "Roof / temp / wind", [g.roof || "—", g.temp == null ? "—" : g.temp + "°F", g.wind == null ? "—" : g.wind + " mph"].join(" / "));
    const i = card("Injury report (Out, Doubtful, Questionable)");
    for (const [t, list] of [
      [g.away, g.away_injuries],
      [g.home, g.home_injuries],
    ]) {
      const r = el("div", null, i, "dp-inj");
      el("b", t + ": ", r);
      r.appendChild(document.createTextNode(list && list.length ? list.map((x) => x.player + " " + x.pos + " (" + x.status + ")").join(", ") : "none listed"));
    }
    if (g.flags.length) {
      const fl = el("ul", null, d, "dp-flags");
      for (const x of g.flags) el("li", x, fl);
    }
  }

  function kickoff(g) {
    if (g.kickoff_utc) return new Date(g.kickoff_utc).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    return (g.kickoff_et || "") + " ET";
  }

  function bestPlays(root) {
    const box = el("div", null, root, "dp-best");
    const h = el("div", null, box, "picks-head");
    el("h2", "Best plays today", h);
    el("span", "Highest edge after Kalshi's fee, one per player or game market", h);
    const bp = data.best_plays || [];
    if (!bp.length) {
      el("p", "Nothing clears Kalshi's prices with clean data right now. That is a real answer: no bet is better than a bad one.", box, "picks-note");
    } else {
      const ol = el("ol", null, box, "dp-bestlist");
      for (const p of bp) {
        const li = el("li", null, ol);
        el("strong", p.label, li);
        li.appendChild(document.createTextNode(" · " + p.game + " · buy " + (p.side === "yes" ? "YES" : "NO") + " at " + cents(p.ask) + " · model " + pct(p.model_prob) + " vs Kalshi " + pct(p.market_prob) + " · edge " + signed(p.edge) + " "));
        if (window.JLExtras) {
          window.JLExtras.stakeCell(li, p.model_prob, p.cost != null ? p.cost : p.ask + (p.fee || 0), false, "span", p);
        }
        if (p.url) {
          const a = el("a", "Open ↗", li, "dp-link");
          a.href = p.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
      }
    }
    if (data.parlay)
      el(
        "p",
        "Parlay of the day (below): " + data.parlay.legs.length + " legs, model " + pct(data.parlay.combined_model_prob, 1) + " to hit, pays about " + num(data.parlay.payout_multiple, 2) + "x.",
        box,
        "picks-note",
      );
    el(
      "p",
      "Honest read: these edges are a few cents. In backtests the sportsbook line was more accurate than the team model on spreads, so no play here is a sure thing and none should be bet big.",
      box,
      "picks-note dp-warn",
    );
  }

  function backtestBlock(parent) {
    const c = (data.calibration || {}).nfl_team;
    if (!c) return;
    const d = el("details", null, parent, "dp-game");
    el("summary", "How much to trust the NFL team model (backtest, " + c.games + " games, " + c.seasons[0] + "–" + c.seasons[c.seasons.length - 1] + ")", d);
    el(
      "p",
      "Each season was predicted only from earlier seasons, then compared with the closing sportsbook line. The weight is how far to move from the line toward the model; it is fitted, not chosen. Weight on margin " +
        num(c.weights.margin, 2) +
        ", on total " +
        num(c.weights.total, 2) +
        ".",
      d,
      "picks-note",
    );
    const wrap = el("div", null, d, "picks-wrap");
    const t = el("table", null, wrap, "picks-table");
    const hr = el("tr", null, el("thead", null, t));
    for (const x of ["Season", "Target", "Games", "Line miss", "Model miss", "Blend miss", "Weight"]) el("th", x, hr);
    const b = el("tbody", null, t);
    for (const f of c.folds) {
      const tr = el("tr", null, b);
      for (const v of [f.season, f.target, f.games, num(f.mae_line, 2), num(f.mae_model, 2), num(f.mae_blend, 2), num(f.w, 2)]) el("td", String(v), tr);
    }
    const lean = c.lean_spread.map((x) => "gap ≥" + x.min_gap + ": " + pct(x.hit_rate, 1) + " of " + x.bets).join(", ");
    const leant = c.lean_total.map((x) => "gap ≥" + x.min_gap + ": " + pct(x.hit_rate, 1) + " of " + x.bets).join(", ");
    el("p", "When the model disagreed with the line, its side covered: " + lean + ". Its total lean hit: " + leant + ". Break-even at −110 is 52.4%.", d, "picks-note");
  }

  function legLink(parent, url) {
    if (!url) return;
    const a = el("a", "Open ↗", parent, "dp-link");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
  }

  // v0.21.8: a small parlay card near the top. Everything else goes below the games.
  function compactParlay(root, p) {
    const card = el("div", null, root, "dp-mini");
    const head = el("div", null, card, "dp-mini-head");
    el("strong", "Parlay of the day", head);
    el(
      "span",
      p.legs.length + " legs · model " + pct(p.combined_model_prob, 0) + " to hit (Kalshi " + pct(p.combined_market_prob, 0) + ") · pays ≈" + num(p.payout_multiple, 2) + "x",
      head,
      "dp-mini-sum",
    );
    const act = el("span", null, head, "dp-mini-act");
    const msg = el("span", "", card, "dp-mini-msg");
    const openAll = el("button", "Open all", act);
    openAll.type = "button";
    openAll.onclick = () => {
      let blocked = 0;
      for (const l of p.legs) if (l.url && !window.open(l.url, "_blank", "noopener")) blocked++;
      msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s); allow pop-ups or use the Open links." : "Opened " + p.legs.length + " Kalshi pages.";
    };
    const copy = el("button", "Copy", act);
    copy.type = "button";
    copy.onclick = () => {
      const text = parlayText(p);
      const done = () => (msg.textContent = "Copied.");
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
      else fallbackCopy(text, done);
    };
    if (p.same_game) el("p", "Same game: only one game is left today, so these legs move together and the chance to hit is rough. Check Kalshi's combo price.", card, "dp-mini-warn");
    const ol = el("ol", null, card, "dp-mini-legs");
    for (const l of p.legs) {
      const li = el("li", null, ol);
      el("b", l.label, li);
      li.appendChild(document.createTextNode(" · " + l.game + " · " + (l.side === "yes" ? "YES" : "NO") + " " + cents(l.ask) + " · model " + pct(l.model_prob) + " "));
      legLink(li, l.url);
    }
    if (window.JLExtras) window.JLExtras.parlayStake(card, p);
    if (window.JLExtras && window.JLExtras.parlayCost) window.JLExtras.parlayCost(card, p);
    return card;
  }

  function mountParlay(root) {
    if (!root) return;
    root.replaceChildren();
    el("p", "Loading today's Kalshi picks…", root, "picks-note");
    load().then(() => {
      root.replaceChildren();
      if (!data) {
        el(
          "p",
          "Parlay of the day: no picks file yet (" + (failed || "not found") + "). Run bash refresh_picks.command to build today's picks.",
          root,
          "picks-note",
        );
        return;
      }
      const age = ageHours();
      const stale = age > STALE_HOURS || data.date !== localDate();
      const when = new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
      let card;
      if (data.parlay) card = compactParlay(root, data.parlay);
      else card = el("div", data.parlay_note || "Parlay of the day: no legs passed the filters today.", root, "dp-mini");
      const foot = el("div", null, card, "dp-mini-foot" + (stale ? " dp-stale-text" : ""));
      foot.appendChild(
        document.createTextNode(
          "Kalshi prices from " + when + (stale ? " (" + Math.round(age) + " h old: run bash refresh_picks.command)" : "") + ". Not a lock" +
            (data.parlay ? ": loses about " + Math.round((1 - data.parlay.combined_model_prob) * 10) + " times in 10" : "") + ". ",
        ),
      );
      const jump = el("a", "Best plays, bigger payout and every game’s analytics →", foot, "dp-link");
      jump.href = "kalshi_picks.html";
    });
  }

  // v0.21.8: full detail for the NFL "Kalshi picks & parlay" tab.
  function mountDetails(body) {
    if (!body) return;
    body.replaceChildren();
    el("p", "Loading today's Kalshi picks…", body, "picks-note");
    load().then(() => {
      body.replaceChildren();
      if (!data) {
        el("p", "No daily picks file yet (" + (failed || "not found") + "). Run bash refresh_picks.command to build today's picks.", body, "picks-note");
        return;
      }
      const age = ageHours();
      const stale = age > STALE_HOURS || data.date !== localDate();
      const when = new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
      el(
        "div",
        "Kalshi prices from " + when + " for games on " + data.date + ". " + data.markets_seen + " markets checked, " + data.legs_flagged + " contracts left out for data problems." +
          (stale ? " These prices are " + Math.round(age) + " hours old" + (data.date !== localDate() ? " and for a different day" : "") + ". Run bash refresh_picks.command before betting." : ""),
        body,
        "dp-banner" + (stale ? " dp-stale" : ""),
      );
      bestPlays(body);
      if (window.JLExtras) window.JLExtras.bankrollNote(body);
      if (data.parlay) parlayBlock(body, data.parlay, true);
      else if (data.parlay_note) el("p", data.parlay_note, body, "picks-note dp-warn");
      if (data.parlay_alt) parlayBlock(body, data.parlay_alt, false);
      const top = (data.picks || []).slice(0, 15);
      const ph = el("div", null, body, "picks-head");
      el("h2", "Top single picks by edge", ph);
      el("span", "Kalshi price " + priceBand() + ", 300+ contracts open, no data flags", ph);
      if (top.length) legsTable(body, top, true);
      el("p", "Edge = model chance − (Kalshi price + taker fee). Edges of a few cents are small. " + (data.fee_note || ""), body, "picks-note");
      const gh = el("div", null, body, "picks-head");
      el("h2", "Every game: model outlook and analytics", gh);
      el("span", "Data through " + ((data.calibration || {}).nfl_data || {}).latest_completed_game + ", injuries read " + ((data.calibration || {}).nfl_data || {}).injuries_updated, gh);
      for (const g of data.games || []) gameBlock(body, g);
      backtestBlock(body);
      for (const n of data.notes || []) el("p", n, body, "picks-note dp-warn");
      el("p", data.disclaimer, body, "picks-note");
    });
  }

  window.JLMarket = Object.assign(window.JLMarket || {}, { ready: load, nfl, cdl, mountParlay, mountDetails, data: () => data });
})();
