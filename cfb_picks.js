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
  const BEST_PRICE = [0.4, 0.6]; // v0.21.22: top plays priced 40–60¢, about +150 to −150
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
      source: "Kalshi " + new Date(data.kalshi_retrieved_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + ". Our chance " + pct(best.model_prob) + " vs Kalshi " + pct(best.market_prob) + ".",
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
  function parlayText(p) {
    const lines = [p.name + " (" + data.date + ", Kalshi prices " + data.kalshi_retrieved_at + ")"];
    p.legs.forEach((l, i) =>
      lines.push((i + 1) + ". " + (l.side === "yes" ? "YES " : "NO ") + (l.market || l.label) + " | " + (l.game_names || l.game) + " | buy at " + cents(l.ask) + " | our chance " + pct(l.model_prob) + " | " + (l.url || "")),
    );
    lines.push("Our chance all hit: " + pct(p.combined_model_prob, 1) + " (Kalshi " + pct(p.combined_market_prob, 1) + "), pays about " + num(p.payout_multiple, 2) + "x. Not guaranteed.");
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

  function compactParlay(root, p) {
    const card = el("div", null, root, "dp-mini");
    const head = el("div", null, card, "dp-mini-head");
    el("strong", "College football parlay", head);
    el("span", p.legs.length + " legs · our chance " + pct(p.combined_model_prob, 0) + " to hit (Kalshi " + pct(p.combined_market_prob, 0) + ") · pays ≈" + num(p.payout_multiple, 2) + "x", head, "dp-mini-sum");
    const act = el("span", null, head, "dp-mini-act");
    const msg = el("span", "", card, "dp-mini-msg");
    actions(act, p, msg, ["Open all", "Copy"]);
    const ol = el("ol", null, card, "dp-mini-legs");
    for (const l of p.legs) {
      const li = el("li", null, ol);
      el("b", l.label, li);
      li.appendChild(document.createTextNode(" · " + (l.game_names || l.game) + " · " + (l.side === "yes" ? "YES" : "NO") + " " + cents(l.ask) + " · our chance " + pct(l.model_prob) + " vs Kalshi " + pct(l.market_prob) + " · edge " + signed(l.edge) + " "));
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
      const jump = el("a", "Best plays and Bet Builder →", foot, "dp-link");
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
      if (!(p.ask >= BEST_PRICE[0] && p.ask <= BEST_PRICE[1])) continue; // v0.21.22: about −150 to +150 only
      seen.add(p.game);
      rows.push(p);
      if (rows.length >= 5) break;
    }
    const box = el("div", null, root, "dp-best");
    const h = el("div", null, box, "picks-head");
    el("h2", "Best plays today", h);
    el("span", "Highest edge after Kalshi's fee, priced 40–60¢ (about +150 to −150), one per game", h);
    if (!rows.length) el("p", "Nothing priced 40–60¢ clears Kalshi's prices with clean data right now. That is a real answer: no bet is better than a bad one.", box, "picks-note");
    else {
      const ol = el("ol", null, box, "dp-bestlist");
      for (const p of rows) {
        const li = el("li", null, ol);
        el("strong", p.label, li);
        li.appendChild(document.createTextNode(" · " + p.game + " · buy " + (p.side === "yes" ? "YES" : "NO") + " at " + cents(p.ask) + " · our chance " + pct(p.model_prob) + " vs Kalshi " + pct(p.market_prob) + " · edge " + signed(p.edge) + " "));
        if (window.JLExtras && window.JLExtras.stakeCell) window.JLExtras.stakeCell(li, p.model_prob, p.cost != null ? p.cost : p.ask + (p.fee || 0), false, "span", p);
        link(li, p.url);
      }
    }
    el(
      "p",
      "Honest read: these edges are small. Kalshi's price has been more accurate than our college football model this season, and bowl games were the model's worst, so no play here is a sure thing and none should be bet big.",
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
          (dd.latest_completed_game ? " Model data through " + dd.latest_completed_game + "." : " No model data: run " + REFRESH + " on the Mac.") +
          (stale ? " These prices are " + Math.round(age) + " hours old. Run " + REFRESH + " before betting." : ""),
        body,
        "dp-banner" + (stale ? " dp-stale" : ""),
      );
      bestPlays(body);
      // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
      if (window.JLParlayBuilder) {
        const PB = window.JLParlayBuilder;
        PB.mount(body, { sport: "College football", legs: () => PB.fromPicksFile(data), empty: "No college football bets in the picks file. Run " + REFRESH + "." });
      }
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
