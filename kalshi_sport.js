"use strict";
/* v0.21.10: Kalshi picks for a sport other than NFL (NBA first; college football can
   register the same way). Reads one results file, written by model/<sport>_picks.py,
   in this schema:
     { date, kalshi_retrieved_at, data_through, parlay:{legs, payout_multiple,
       combined_model_prob, combined_market_prob}, top_picks:[leg], picks:[leg],
       games:[{away, home, away_name, home_name, start, model:{home_win, home_margin,
       total}, kalshi_home_win, kalshi_spread:{team, points}, kalshi_total, best_leg,
       best_even_leg, back_to_back:[codes], flags_soft:[text]}], backtest, model, notes }
   A leg: {label, game, side, ask, fee, cost, model_prob, model_raw, market_prob, edge, url}.

   window.JLKalshi.register(sport, {file, details, code(espnAbbr)}) -> api
   window.JLKalshi.get(sport) -> api or null
   api.ready()                    Promise, resolves once the file is read
   api.game(espnGame)             the file's game for an ESPN slate game, or null
   api.upcoming(espnGame)         our forecast for a game in the next few days, or null
   api.current()                  true when the file comes from the current NBA model
   api.mountParlay(el)            the parlay of the day card (parlay_card.js)
   api.outlook(el, espnGame)      no-op since v0.21.21 (cards show one pick)
   api.mountDetails(el)           the full Kalshi picks & parlay tab
*/
(function () {
  const registry = {};
  const FILE = { NBA: "nba", NCAAF: "cfb" }; // names in recommendations_results.json
  const pct = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "—" : (x * 100).toFixed(d) + "%");
  const STALE_HOURS = 6;
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function today() {
    const d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function register(sport, opts) {
    let data = null,
      loading = null;
    const o = Object.assign({ code: (x) => x, details: "" }, opts);
    function ready() {
      if (!loading)
        loading = fetch(o.file, { cache: "no-store" })
          .then((r) => {
            if (!r.ok) throw new Error("HTTP " + r.status);
            return r.json();
          })
          .then((d) => (data = d))
          .catch(() => null);
      return loading;
    }
    const ageHours = () => (data ? (Date.now() - Date.parse(data.kalshi_retrieved_at)) / 36e5 : null);
    const when = () => new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    const stale = () => ageHours() > STALE_HOURS || data.date < today(); // tomorrow’s slate the night before is fine
    function game(g) {
      if (!data || !g || !g.away || !g.home) return null;
      const away = o.code(g.away.team.abbreviation),
        home = o.code(g.home.team.abbreviation);
      return (data.games || []).find((x) => x.away === away && x.home === home && (!x.date || !g.date || Math.abs(Date.parse(x.start || x.date) - Date.parse(g.date)) < 36 * 36e5)) || null;
    }
    // v0.21.46: our forecast for a game in the next few days, after the date the picks are for.
    function upcoming(g) {
      if (!data || !g || !g.away || !g.home || !g.date) return null;
      const away = o.code(g.away.team.abbreviation), home = o.code(g.home.team.abbreviation);
      const day = new Date(g.date).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
      return (data.upcoming || []).find((x) => x.away === away && x.home === home && x.date === day) || null;
    }
    const current = () => !!(data && (data.upcoming || []).length);
    function mountParlay(root) {
      if (!root) return;
      ready().then(() => window.JLParlayCard.fromFile(root, data, { title: sport + " parlay of the day", sport: FILE[sport], more: o.details && !root.dataset.plain ? { href: o.details, text: "Bet Builder →" } : null }));
    }
    // v0.21.21: game cards show one pick only (the Our pick box), so this draws nothing for any
    // sport. Kept so older callers do not break.
    function outlook() {
      return null;
    }
    function noFile(root, what) {
      el("p", what + ": " + sport + " picks are not available right now. Check back soon.", root, "picks-note");
    }
    function mountDetails(body) {
      if (!body) return;
      body.replaceChildren();
      el("p", "Loading today’s " + sport + " Kalshi picks…", body, "picks-note");
      Promise.all([ready(), window.JLRecommend.ready()]).then(() => {
        body.replaceChildren();
        if (!data) return noFile(body, "Kalshi picks");
        el(
          "div",
          "Kalshi prices from " + when() + " for games on " + data.date + ". Team data through " + data.data_through + ". " + data.markets_seen + " Kalshi markets, " + data.legs_priced + " bets priced, " + data.legs_flagged + " left out (thin or wide books, or started)." +
            (stale() ? " These prices are " + (data.date < today() ? "from an earlier day" : Math.round(ageHours()) + " hours old") + ". Check Kalshi before betting." : ""),
          body,
          "dp-banner" + (stale() ? " dp-stale" : ""),
        );
        const top = el("div", null, body);
        top.dataset.plain = "1"; // the Bet Builder is on this page
        mountParlay(top);
        window.JLRecommend.list(body, window.JLRecommend.games(FILE[sport] || sport)); // v0.21.39: the same results as the game cards
        // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
        if (window.JLParlayBuilder) {
          const PB = window.JLParlayBuilder;
          PB.mount(body, { sport, legs: () => PB.fromPicksFile(data), menu: o.menu ? () => PB.loadMenu(o.menu, data) : null, empty: "No " + sport + " bets right now." });
        }
      });
    }
    const api = { ready, game, upcoming, current, mountParlay, outlook, mountDetails, data: () => data, sport };
    registry[sport] = api;
    return api;
  }
  window.JLKalshi = { register, get: (s) => registry[s] || null };

  // NBA: ESPN abbreviations -> the codes in nba_picks_results.json.
  const NBA = { GS: "GSW", NY: "NYK", NO: "NOP", SA: "SAS", UTAH: "UTA", WSH: "WAS", BK: "BKN", PHO: "PHX" };
  register("NBA", {
    file: "model/nba_picks_results.json",
    menu: "model/nba_menu_results.json", // v0.21.52: every open bet, for Rate my bet
    details: "nba_kalshi.html",
    code: (a) => NBA[String(a || "").toUpperCase()] || String(a || "").toUpperCase(),
  });
})();
