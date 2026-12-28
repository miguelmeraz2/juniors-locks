/* v0.21.10 College football picks and parlay, priced on Kalshi.
   Self-contained: reads model/cfb_picks_results.json (built by
   model/cfb_picks.py) and exposes
   window.JLCfb:
     JLCfb.ready()            -> Promise, resolves once the file is read
     JLCfb.data()             -> the file, or null
     JLCfb.game(espnGame)     -> {edge, edgeValue, label, url, modelProb, marketProb, price, flagged, source, odds} or null
     JLCfb.mountDetails(el)   -> the full "Kalshi picks & parlay" page
   No model maths happens here: every number comes from the results file. */
(function () {
  "use strict";
  const STALE_HOURS = 6;
  let data = null,
    loading = null;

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
        .catch(() => null);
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
  function mountDetails(body) {
    if (!body) return;
    body.replaceChildren();
    el("p", "Loading college football Kalshi picks…", body, "picks-note");
    Promise.all([load(), window.JLRecommend.ready()]).then(() => {
      body.replaceChildren();
      if (!data) {
        el("p", "College football picks are not available right now. Check back soon.", body, "picks-note");
        return;
      }
      const age = ageHours();
      const stale = !(age <= STALE_HOURS);
      const dd = data.data || {};
      el(
        "div",
        "Kalshi prices from " + whenText() + " for games on " + (data.dates && data.dates.length ? data.dates.join(", ") : data.date) + ". " +
          data.markets_seen + " markets checked, " + data.legs_flagged + " contracts left out for data problems." +
          (dd.latest_completed_game ? " Model data through " + dd.latest_completed_game + "." : "") +
          (stale ? " These prices are " + Math.round(age) + " hours old. Check Kalshi before betting." : ""),
        body,
        "dp-banner" + (stale ? " dp-stale" : ""),
      );
      const top = el("div", null, body);
      window.JLParlayCard.fromFile(top, data, { title: "NCAAF parlay of the day", sport: "cfb" });
      window.JLRecommend.list(body, window.JLRecommend.games("cfb")); // v0.21.39: the same results as the game cards
      // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
      if (window.JLParlayBuilder) {
        const PB = window.JLParlayBuilder;
        PB.mount(body, { sport: "College football", legs: () => PB.fromPicksFile(data), menu: () => PB.loadMenu("model/cfb_menu_results.json", data), empty: "No college football bets right now." });
      }
    });
  }

  window.JLCfb = Object.assign(window.JLCfb || {}, { ready: load, game, mountDetails, data: () => data });

  // v0.21.10: the Games tab (parlay card, Model picks, outlook strip on each card) uses the
  // shared kalshi_sport.js. ESPN abbreviations -> Kalshi team codes where they differ.
  const ESPN_TO_KALSHI = { MTSU: "MTU", "M-OH": "MOH", UL: "ULL", "UL MON": "ULM", HAW: "HAW", "SJSU": "SJSU", "MIA (OH)": "MOH" };
  if (window.JLKalshi && window.JLKalshi.register && !window.JLKalshi.get("NCAAF"))
    window.JLKalshi.register("NCAAF", {
      file: "model/cfb_picks_results.json",
      details: "cfb_picks.html",
      code: (a) => ESPN_TO_KALSHI[String(a || "").toUpperCase()] || String(a || "").toUpperCase(),
    });
})();
