/* v0.21.10 College football picks and parlay, priced on Kalshi.
   Self-contained: reads model/cfb_picks_results.json (built by
   `bash refresh_cfb_picks.command` on the Mac; it needs the CFBD key) and exposes
   window.JLCfb:
     JLCfb.ready()            -> Promise, resolves once the file is read
     JLCfb.data()             -> the file, or null
     JLCfb.game(espnGame)     -> {edge, edgeValue, label, url, modelProb, marketProb, price, flagged, source, odds} or null
     JLCfb.mountParlay(el)    -> small parlay card for the top of the college football games
     JLCfb.mountDetails(el)   -> the full "Kalshi picks & parlay" page
   No model maths happens here: every number comes from the results file. */
(function () {
  "use strict";
  const STALE_HOURS = 6;
  const REFRESH = "bash refresh_cfb_picks.command";
  let data = null,
    loading = null,
    failed = null;

  function load() {
    if (!loading)
      loading = fetch("model/cfb_picks_results.json", { cache: "no-store" })
        .then((r) => {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
        .then((d) => {
          if (!d || d.sport !== "cfb" || !Array.isArray(d.games)) throw new Error("not a college football picks file");
          return (data = d);
        })
        .catch((e) => {
          failed = e.message;
          return null;
        });
    return loading;
  }

  const pct = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");
  const signed = (x) => {
    if (x == null) return "—";
    const v = Math.abs(x * 100).toFixed(1);
    return (v === "0.0" ? "" : x > 0 ? "+" : "−") + v + "¢";
  };
  const num = (x, d = 1) => (x == null || !Number.isFinite(+x) ? "—" : (+x).toFixed(d));
  const sgn = (x, d = 1) => (x == null || !Number.isFinite(+x) ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(+x).toFixed(d));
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
  const whenText = () =>
    new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });

  // ------------------------------------------------------------ name matching
  const ALIAS = {
    miamifl: "miami",
    miamiflorida: "miami",
    appalachianstate: "appstate",
    uconn: "connecticut",
    umass: "massachusetts",
    olemiss: "mississippi",
    ul: "louisiana",
    louisianalafayette: "louisiana",
    ulmonroe: "louisianamonroe",
    hawaii: "hawaii",
    sanjosestate: "sanjosestate",
    utsa: "utsa",
    texasamuniversity: "texasam",
    pitt: "pittsburgh",
    southernmiss: "southernmississippi",
    fiu: "floridainternational",
    fau: "floridaatlantic",
    smu: "smu",
    tcu: "tcu",
    byu: "byu",
    lsu: "lsu",
    ucf: "ucf",
    usc: "usc",
    ucla: "ucla",
    unlv: "unlv",
    utep: "utep",
    ncstate: "ncstate",
    northcarolinastate: "ncstate",
  };
  function key(s) {
    let x = String(s || "")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/[‘’'`]/g, "")
      .toLowerCase()
      .replace(/\bst\.?$/, "state")
      .replace(/\bst\.?\s/g, "state ")
      .replace(/\(fl\)|\(florida\)/g, "fl")
      .replace(/[^a-z0-9]/g, "");
    return ALIAS[x] || x;
  }
  function namesOf(game, side) {
    const i = side === "away" ? 0 : 1;
    return [game[side + "_name"], game[side], (game.espn_names || [])[i]].filter(Boolean).map(key);
  }
  function espnNames(t) {
    const tm = (t && t.team) || {};
    return [tm.location, tm.displayName, tm.shortDisplayName, tm.name && tm.location ? tm.location : null]
      .filter(Boolean)
      .map(key);
  }
  function sideMatch(fileNames, espn) {
    return fileNames.some((f) => espn.includes(f));
  }
  const dayDiff = (a, b) => Math.abs(Date.parse(a + "T12:00:00Z") - Date.parse(b + "T12:00:00Z")) / 864e5;
  function find(g) {
    if (!data || !g || !g.away || !g.home) return null;
    const utc = new Date(g.date).toISOString().slice(0, 10);
    const a = espnNames(g.away),
      h = espnNames(g.home);
    const hits = data.games.filter((x) => {
      if (x.date && dayDiff(x.date, utc) > 1) return false;
      // Neutral-site games can list the teams either way round.
      return (sideMatch(namesOf(x, "away"), a) && sideMatch(namesOf(x, "home"), h)) || (sideMatch(namesOf(x, "away"), h) && sideMatch(namesOf(x, "home"), a));
    });
    return hits.length === 1 ? hits[0] : null;
  }

  function game(g) {
    const x = find(g);
    if (!x) return null;
    const best = x.best_leg;
    if (!best) {
      if (x.flags && x.flags.length) return { odds: "—", edge: "Flagged", source: x.flags.join(" "), flagged: true, game: x };
      return { odds: "—", edge: x.fcs ? "—" : "None", source: x.fcs ? "FCS game: Kalshi price only, not modelled." : "No side or total clears Kalshi's price after fees.", game: x };
    }
    return {
      odds: best.label + " " + cents(best.ask),
      edge: signed(best.edge),
      label: best.label,
      edgeValue: best.edge,
      modelProb: best.model_prob,
      marketProb: best.market_prob,
      price: best.ask,
      url: best.url,
      flagged: false,
      game: x,
      source: "Kalshi " + new Date(data.kalshi_retrieved_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + ". Model " + pct(best.model_prob) + " vs Kalshi " + pct(best.market_prob) + ".",
    };
  }

  // ---------------------------------------------------------------- render
  function link(parent, url, text) {
    if (!url) return null;
    const a = el("a", text || "Open ↗", parent, "dp-link");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }
  function whyText(p) {
    const w = p.why || {};
    const parts = [];
    if (w.source === "model only") parts.push("no sportsbook line: team model only (less reliable)");
    if (p.kind !== "total") {
      // v0.21.15: every margin names its team, and the blend is called our pick.
      const t = p.team || "this team";
      if (w.line_margin != null) parts.push("sportsbook margin " + sgn(w.line_margin) + " for " + t);
      if (w.blend_margin != null) parts.push("our pick " + sgn(w.blend_margin) + " for " + t);
      if (w.model_margin != null) parts.push("team model alone " + sgn(w.model_margin) + " for " + t);
    } else {
      if (w.line_total != null) parts.push("sportsbook total " + num(w.line_total));
      if (w.blend_total != null) parts.push("our pick " + num(w.blend_total));
      if (w.model_total != null) parts.push("team model alone " + num(w.model_total));
    }
    if (w.weight_on_model != null) parts.push("model weight " + num(w.weight_on_model, 2) + (w.backtest_games ? " (fitted on " + w.backtest_games + " games)" : ""));
    return parts.join(" · ");
  }
  function legsTable(parent, legs, withWhy) {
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
    const body = el("tbody", null, t);
    for (const p of legs) {
      const tr = el("tr", null, body);
      const td = el("td", null, tr);
      el("strong", p.label, td);
      el("small", (p.side === "yes" ? "Buy YES on “" : "Buy NO on “") + String(p.market || "").replace(/\?$/, "") + "”", td);
      el("td", p.game_names || p.game, tr, "dp-nowrap");
      el("td", cents(p.ask) + " + " + cents(p.fee) + " fee", tr, "num");
      el("td", pct(p.model_prob), tr, "num");
      el("td", pct(p.market_prob), tr, "num");
      el("td", signed(p.edge), tr, "num " + (p.edge >= 0 ? "dp-pos" : "dp-neg"));
      el("td", p.open_interest == null ? "—" : Math.round(p.open_interest).toLocaleString(), tr, "num");
      link(el("td", null, tr), p.url);
      if (withWhy) {
        const c = el("td", null, el("tr", null, body, "dp-why"));
        c.colSpan = 8;
        c.textContent = whyText(p);
      }
    }
    return t;
  }
  function parlayText(p) {
    const lines = [p.name + " (" + data.date + ", Kalshi prices " + data.kalshi_retrieved_at + ")"];
    p.legs.forEach((l, i) =>
      lines.push((i + 1) + ". " + (l.side === "yes" ? "YES " : "NO ") + (l.market || l.label) + " | " + (l.game_names || l.game) + " | buy at " + cents(l.ask) + " | model " + pct(l.model_prob) + " | " + (l.url || "")),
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
  function actions(parent, p, msg, labels) {
    const openAll = el("button", labels[0], parent);
    openAll.type = "button";
    openAll.onclick = () => {
      let blocked = 0;
      for (const l of p.legs) if (l.url && !window.open(l.url, "_blank", "noopener")) blocked++;
      msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s). Allow pop-ups for this page, or use the Open links." : "Opened " + p.legs.length + " Kalshi pages. Add each leg to a Combo there.";
    };
    const copy = el("button", labels[1], parent);
    copy.type = "button";
    copy.onclick = () => {
      const text = parlayText(p);
      const done = () => (msg.textContent = "Copied the legs to your clipboard.");
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
      else fallbackCopy(text, done);
    };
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
    const msg = el("span", "", null, "picks-note");
    actions(act, p, msg, ["Open all " + p.legs.length + " legs on Kalshi", "Copy parlay"]);
    act.appendChild(msg);
    legsTable(box, p.legs, true);
    el("p", "Kalshi has no link that pre-fills a combo, so each leg opens its own Kalshi page. There, pick the same side (YES or NO) and add it to a Combo. Kalshi quotes its own combo price, so check it against the numbers here.", box, "picks-note");
    el("p", "How the legs were chosen: " + (p.rule || "") + " " + (p.note || ""), box, "picks-note");
    el("p", "This is not a lock. " + pct(p.combined_model_prob, 0) + " means it loses about " + Math.round((1 - p.combined_model_prob) * 10) + " times in 10.", box, "picks-note dp-warn");
  }
  function kickoff(g) {
    if (g.kickoff_utc) return new Date(g.kickoff_utc).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    return g.date || "";
  }
  function gameBlock(parent, g) {
    const d = el("details", null, parent, "dp-game");
    const s = el("summary", null, d);
    el("strong", g.away_name + (g.neutral ? " vs " : " @ ") + g.home_name, s);
    const o = g.outlook;
    // v0.21.15: lead with our pick (line blended with the team model); the raw team model is labelled.
    const P = window.JLPrediction,
      pred = P ? P.fromCFB(g, data) : null;
    el(
      "span",
      " · " +
        kickoff(g) +
        (g.notes ? " · " + g.notes : "") +
        (pred ? " · " + P.summary(pred) + (pred.total != null ? " · total " + num(pred.total) : "") : o ? " · " + o.favourite + " " + pct(o.favourite_win) + " to win" + (o.total != null ? " · total " + num(o.total) : "") : g.fcs ? " · FCS: Kalshi price only" : " · no model") +
        (g.best_leg ? " · best: " + g.best_leg.label + " " + signed(g.best_leg.edge) : g.fcs ? "" : " · no edge") +
        (g.flags && g.flags.length ? " · ⚠ " + g.flags.length + " flag" + (g.flags.length > 1 ? "s" : "") : ""),
      s,
    );
    if (pred) P.banner(d, pred);
    const grid = el("div", null, d, "dp-grid");
    const oc = el("div", null, grid, "dp-card dp-outlook");
    el("h4", "Model outlook", oc);
    if (window.JLConfidence) window.JLConfidence.mountFile(el("div", null, oc, "conf-slot conf-float"), "NCAAF", g, data); // v0.21.12 confidence tier
    if (o && o.text) el("p", o.text, oc);
    else if (o) el("p", o.favourite + " wins " + pct(o.favourite_win) + " of the time by our numbers (Kalshi " + pct(o.kalshi_win) + ").", oc);
    else el("p", g.fcs ? "FCS game. The team model covers FBS only, so only Kalshi's price is shown." : "No model estimate for this game (run " + REFRESH + " on the Mac).", oc);
    el(
      "p",
      g.best_leg
        ? "Best bet on Kalshi: " + g.best_leg.label + " at " + cents(g.best_leg.ask) + ", model " + pct(g.best_leg.model_prob) + ", edge " + signed(g.best_leg.edge) + "."
        : g.fcs
          ? ""
          : "No side or total clears Kalshi's price after fees" + (g.flags && g.flags.length ? " (game flagged)." : "."),
      oc,
    );
    if (g.legs && g.legs.length > 1) {
      el("b", "Other bets with an edge:", oc);
      const ul = el("ul", null, oc, "dp-props");
      for (const p of g.legs.slice(0, 3)) {
        if (g.best_leg && p.ticker === g.best_leg.ticker && p.side === g.best_leg.side) continue;
        const li = el("li", p.label + " at " + cents(p.ask) + " · model " + pct(p.model_prob) + " · " + signed(p.edge) + " ", ul);
        link(li, p.url);
      }
    }
    if (g.url) link(oc, g.url, "Kalshi game page ↗");
    const card = (title) => {
      const c = el("div", null, grid, "dp-card");
      el("h4", title, c);
      return c;
    };
    const kv = (c, k, v) => {
      const r = el("div", null, c, "dp-kv");
      el("span", k, r);
      el("b", v, r);
    };
    const m = card("Model vs line vs Kalshi");
    const homeLine = (v) => (v == null ? "—" : v === 0 ? "Even" : (v > 0 ? g.home_name : g.away_name) + " by " + num(Math.abs(v)));
    kv(m, "Sportsbook margin" + (g.line && g.line.provider ? " (" + g.line.provider + ")" : ""), homeLine(g.line ? g.line.spread_home : null));
    kv(m, "Team model alone, margin", homeLine(g.team_model ? g.team_model.home_margin : null));
    kv(m, "Our pick, margin (blend)", homeLine(g.blend ? g.blend.home_margin : null));
    kv(m, "Sportsbook total", num(g.line ? g.line.total : null));
    kv(m, "Team model alone, total", num(g.team_model ? g.team_model.total : null));
    kv(m, "Our pick, total (blend)", num(g.blend ? g.blend.total : null));
    for (const t of [g.away_name, g.home_name]) kv(m, t + " win: ours / Kalshi", pct(g.win ? g.win[t] : null) + " / " + pct(g.kalshi_win ? g.kalshi_win[t] : null));
    const v = card("Game");
    kv(v, "Kickoff", kickoff(g));
    kv(v, "Venue", (g.venue || "—") + (g.neutral === true ? " (neutral)" : g.neutral === false ? " (" + g.home_name + " home)" : ""));
    kv(v, "Event", g.notes || (g.postseason ? "Postseason" : "Regular season"));
    if (g.flags && g.flags.length) {
      const fl = el("ul", null, d, "dp-flags");
      for (const x of g.flags) el("li", x, fl);
    }
  }
  function backtestBlock(parent) {
    const c = data.calibration;
    if (!c || !c.folds) return;
    const d = el("details", null, parent, "dp-game");
    el("summary", "How much to trust the college football team model (backtest, " + c.games + " games" + (c.seasons && c.seasons.length ? ", " + c.seasons[0] + "–" + c.seasons[c.seasons.length - 1] : "") + ")", d);
    el(
      "p",
      "Each season was predicted only from earlier seasons, then compared with the closing sportsbook line. The weight is how far to move from the line toward the model; it is fitted, not chosen. Weight on margin " +
        num(c.weights && c.weights.margin, 2) +
        ", on total " +
        num(c.weights && c.weights.total, 2) +
        (c.resid_sd ? ". Typical miss (SD) after blending: margin " + num(c.resid_sd.margin) + ", total " + num(c.resid_sd.total) + " points." : "."),
      d,
      "picks-note",
    );
    const t = el("table", null, el("div", null, d, "picks-wrap"), "picks-table");
    const hr = el("tr", null, el("thead", null, t));
    for (const x of ["Season", "Target", "Games", "Line miss", "Model miss", "Blend miss", "Weight"]) el("th", x, hr);
    const b = el("tbody", null, t);
    for (const f of c.folds) {
      const tr = el("tr", null, b);
      for (const x of [f.season, f.target, f.games, num(f.mae_line, 2), num(f.mae_model, 2), num(f.mae_blend, 2), num(f.w, 2)]) el("td", String(x), tr);
    }
  }

  function compactParlay(root, p) {
    const card = el("div", null, root, "dp-mini");
    const head = el("div", null, card, "dp-mini-head");
    el("strong", "College football parlay", head);
    el("span", p.legs.length + " legs · model " + pct(p.combined_model_prob, 0) + " to hit (Kalshi " + pct(p.combined_market_prob, 0) + ") · pays ≈" + num(p.payout_multiple, 2) + "x", head, "dp-mini-sum");
    const act = el("span", null, head, "dp-mini-act");
    const msg = el("span", "", card, "dp-mini-msg");
    actions(act, p, msg, ["Open all", "Copy"]);
    const ol = el("ol", null, card, "dp-mini-legs");
    for (const l of p.legs) {
      const li = el("li", null, ol);
      el("b", l.label, li);
      li.appendChild(document.createTextNode(" · " + (l.game_names || l.game) + " · " + (l.side === "yes" ? "YES" : "NO") + " " + cents(l.ask) + " · model " + pct(l.model_prob) + " vs Kalshi " + pct(l.market_prob) + " · edge " + signed(l.edge) + " "));
      link(li, l.url);
    }
    if (window.JLExtras && window.JLExtras.parlayCost) window.JLExtras.parlayCost(card, p);
    return card;
  }

  function mountParlay(root) {
    if (!root) return;
    root.replaceChildren();
    el("p", "Loading college football Kalshi picks…", root, "picks-note");
    load().then(() => {
      root.replaceChildren();
      if (!data) {
        el("p", "College football parlay: no picks file yet (" + (failed || "not found") + "). On the Mac, run " + REFRESH + " (it needs your CFBD key) to build it.", root, "dp-mini");
        return;
      }
      const age = ageHours();
      const stale = !(age <= STALE_HOURS);
      let card;
      if (data.parlay) card = compactParlay(root, data.parlay);
      else
        card = el(
          "div",
          data.calibration || data.games.some((g) => g.model)
            ? "College football parlay: no legs passed the filters for " + data.date + ". No bet is better than a bad one."
            : "College football parlay: Kalshi prices are loaded but the model data is missing. On the Mac, run " + REFRESH + " (it needs your CFBD key).",
          root,
          "dp-mini",
        );
      const foot = el("div", null, card, "dp-mini-foot" + (stale ? " dp-stale-text dp-warn" : ""));
      foot.appendChild(
        document.createTextNode(
          "Kalshi prices from " + whenText() + (stale ? " (" + Math.round(age) + " h old: run " + REFRESH + ")" : "") + ". Not a lock" +
            (data.parlay ? ": loses about " + Math.round((1 - data.parlay.combined_model_prob) * 10) + " times in 10" : "") + ". ",
        ),
      );
      const jump = el("a", "Every game’s outlook, bigger payout and all picks →", foot, "dp-link");
      jump.href = "cfb_picks.html";
    });
  }

  // v0.21.14: the NFL-style "Best plays today" box that leads the page: the highest edges after
  // Kalshi's fee with clean data, one per game, each with its stake and Open link.
  function bestPlays(root) {
    const seen = new Set(),
      rows = [];
    for (const p of (data.picks || []).slice().sort((a, b) => b.edge - a.edge)) {
      if (!(p.edge > 0) || (p.flags && p.flags.length) || seen.has(p.game)) continue;
      seen.add(p.game);
      rows.push(p);
      if (rows.length >= 5) break;
    }
    const box = el("div", null, root, "dp-best");
    const h = el("div", null, box, "picks-head");
    el("h2", "Best plays today", h);
    el("span", "Highest edge after Kalshi's fee, one per game", h);
    if (!rows.length) el("p", "Nothing clears Kalshi's prices with clean data right now. That is a real answer: no bet is better than a bad one.", box, "picks-note");
    else {
      const ol = el("ol", null, box, "dp-bestlist");
      for (const p of rows) {
        const li = el("li", null, ol);
        el("strong", p.label, li);
        li.appendChild(document.createTextNode(" · " + p.game + " · buy " + (p.side === "yes" ? "YES" : "NO") + " at " + cents(p.ask) + " · model " + pct(p.model_prob) + " vs Kalshi " + pct(p.market_prob) + " · edge " + signed(p.edge) + " "));
        if (window.JLExtras && window.JLExtras.stakeCell) window.JLExtras.stakeCell(li, p.model_prob, p.cost != null ? p.cost : p.ask + (p.fee || 0), false, "span", p);
        link(li, p.url);
      }
    }
    if (data.parlay)
      el("p", "College football parlay (below): " + data.parlay.legs.length + " legs, model " + pct(data.parlay.combined_model_prob, 1) + " to hit, pays about " + num(data.parlay.payout_multiple, 2) + "x.", box, "picks-note");
    el(
      "p",
      "Honest read: these edges are small. Kalshi's price has been more accurate than the college football model this season, and bowl games were the model's worst, so no play here is a sure thing and none should be bet big.",
      box,
      "picks-note dp-warn",
    );
  }

  function mountDetails(body) {
    if (!body) return;
    body.replaceChildren();
    el("p", "Loading college football Kalshi picks…", body, "picks-note");
    load().then(() => {
      body.replaceChildren();
      if (!data) {
        el("p", "No college football picks file yet (" + (failed || "not found") + "). On the Mac, run " + REFRESH + " (it needs your CFBD key) to build it.", body, "picks-note");
        return;
      }
      const age = ageHours();
      const stale = !(age <= STALE_HOURS);
      const dd = data.data || {};
      el(
        "div",
        "Kalshi prices from " + whenText() + " for games on " + (data.dates && data.dates.length ? data.dates.join(", ") : data.date) + ". " +
          data.markets_seen + " markets checked, " + data.legs_flagged + " contracts left out for data problems." +
          (dd.latest_completed_game ? " Team model data through " + dd.latest_completed_game + "." : " No team model data: run " + REFRESH + " on the Mac.") +
          (stale ? " These prices are " + Math.round(age) + " hours old. Run " + REFRESH + " before betting." : ""),
        body,
        "dp-banner" + (stale ? " dp-stale" : ""),
      );
      bestPlays(body);
      if (window.JLExtras && window.JLExtras.bankrollNote) window.JLExtras.bankrollNote(body);
      if (data.parlay) parlayBlock(body, data.parlay, true);
      else el("p", "No parlay: no legs passed the filters" + (dd.model ? "." : " (team model data missing).") + " No bet is better than a bad one.", body, "picks-note dp-warn");
      if (data.parlay_alt) parlayBlock(body, data.parlay_alt, false);
      const ph = el("div", null, body, "picks-head");
      el("h2", "Model picks", ph);
      el("span", "Kalshi price " + Math.round(((data.settings || {}).top_price || [0.35, 0.60])[0] * 100) + "–" + Math.round(((data.settings || {}).top_price || [0.35, 0.60])[1] * 100) + "¢ (about +185 to −150), one per game, best edge first, no data flags", ph);
      const top = data.top_picks || [];
      if (top.length) legsTable(body, top, true);
      else el("p", "No single bet clears Kalshi's price after fees with clean data.", body, "picks-note");
      const more = (data.picks || []).filter((p) => !top.some((t) => t.ticker === p.ticker && t.side === p.side)).slice(0, 15);
      if (more.length) {
        const d = el("details", null, body, "dp-game");
        el("summary", "More bets with a positive edge (" + more.length + ")", d);
        legsTable(d, more, true);
      }
      el("p", "Edge = model chance − (Kalshi price + taker fee). Edges of a few cents are small. " + (data.fee_note || ""), body, "picks-note");
      const gh = el("div", null, body, "picks-head");
      el("h2", "Every game: model outlook", gh);
      el("span", data.games.length + " games with Kalshi markets", gh);
      for (const g of data.games) gameBlock(body, g);
      backtestBlock(body);
      for (const n of data.notes || []) el("p", n, body, "picks-note dp-warn");
      if (data.disclaimer) el("p", data.disclaimer, body, "picks-note");
    });
  }

  window.JLCfb = Object.assign(window.JLCfb || {}, { ready: load, game, mountParlay, mountDetails, data: () => data });

  // v0.21.10: the Games tab (parlay card, Model picks, outlook strip on each card) uses the
  // shared kalshi_sport.js. ESPN abbreviations -> Kalshi team codes where they differ.
  const ESPN_TO_KALSHI = { MTSU: "MTU", "M-OH": "MOH", UL: "ULL", "UL MON": "ULM", HAW: "HAW", "SJSU": "SJSU", "MIA (OH)": "MOH" };
  if (window.JLKalshi && window.JLKalshi.register && !window.JLKalshi.get("NCAAF"))
    window.JLKalshi.register("NCAAF", {
      file: "model/cfb_picks_results.json",
      refresh: REFRESH,
      details: "cfb_picks.html",
      code: (a) => ESPN_TO_KALSHI[String(a || "").toUpperCase()] || String(a || "").toUpperCase(),
    });
})();
