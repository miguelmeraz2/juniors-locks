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
   api.mountParlay(el)            small parlay card (top of the Games tab)
   api.outlook(el, espnGame)      no-op since v0.21.21 (cards show one pick)
   api.mountDetails(el)           the full Kalshi picks & parlay tab
*/
(function () {
  const registry = {};
  const FILE = { NBA: "nba", NCAAF: "cfb" }; // names in recommendations_results.json
  const pct = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");
  const signed = (x) => {
    if (x == null) return "—";
    const v = Math.abs(x * 100).toFixed(1);
    return (v === "0.0" ? "" : x > 0 ? "+" : "−") + v + "¢";
  };
  // American odds from a Kalshi price: 50¢ = +100, 60¢ = −150, 40¢ = +150.
  const american = (p) => {
    if (!(p > 0 && p < 1)) return "";
    const v = p >= 0.5 ? -Math.round((100 * p) / (1 - p)) : Math.round((100 * (1 - p)) / p);
    return v > 0 ? "+" + v : "−" + Math.abs(v);
  };
  const STALE_HOURS = 6;
  // v0.21.21: top picks stay within −150 to +150 (40–60¢), whatever band an older picks file says.
  const BAND = [0.4, 0.6];
  const pickBand = (d) => {
    const b = ((d && d.settings) || {}).pick_price || BAND;
    return [Math.max(BAND[0], +b[0] || BAND[0]), Math.min(BAND[1], +b[1] || BAND[1])];
  };
  const inBand = (band) => (l) => l && Number.isFinite(l.ask) && l.ask >= band[0] && l.ask <= band[1];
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
  function link(parent, url, text) {
    if (!url) return null;
    const a = el("a", text || "Open ↗", parent, "dp-link");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }
  function copyText(text, done) {
    const fallback = () => {
      const t = document.createElement("textarea");
      t.value = text;
      document.body.appendChild(t);
      t.select();
      try {
        document.execCommand("copy");
        done();
      } catch {}
      t.remove();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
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
    // v0.21.41: our forecast for a game in the next few days, after the date the picks are for.
    function upcoming(g) {
      if (!data || !g || !g.away || !g.home || !g.date) return null;
      const away = o.code(g.away.team.abbreviation), home = o.code(g.home.team.abbreviation);
      const day = new Date(g.date).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
      return (data.upcoming || []).find((x) => x.away === away && x.home === home && x.date === day) || null;
    }
    const current = () => !!(data && (data.upcoming || []).length);
    // v0.21.21: each leg shows our chance (the same number the game card's Our pick uses).
    // The team model on its own is no longer shown anywhere.
    function legLine(parent, l) {
      el("b", l.label, parent);
      parent.appendChild(document.createTextNode(" · " + l.game + " · Kalshi " + cents(l.ask) + " · our chance " + pct(l.model_prob) + " "));
      link(parent, l.url);
    }
    function parlayText(p) {
      return (
        sport + " parlay (" + data.date + ", pays ≈" + (+p.payout_multiple).toFixed(2) + "x on Kalshi prices):\n" +
        p.legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ") Kalshi " + cents(l.ask) + ", our chance " + pct(l.model_prob) + " " + (l.url || "")).join("\n")
      );
    }
    function noFile(root, what) {
      el("p", what + ": " + sport + " picks are not available right now. Check back soon.", root, "picks-note");
    }
    // v0.21.38: the parlay's own Lean or Pass, from model/recommend.py.
    function parlayCall(card) {
      const JR = window.JLRecommend;
      if (!JR) return;
      JR.ready().then(() => {
        const c = JR.parlay(FILE[sport]);
        if (!c) return;
        const box = el("div", null, card, "dp-mini-foot call-parlay");
        JR.draw(box, c, "tag");
        el("span", " " + c.reason, box);
      });
    }
    function mountParlay(root) {
      if (!root) return;
      root.replaceChildren();
      el("p", "Loading today’s " + sport + " Kalshi picks…", root, "picks-note");
      ready().then(() => {
        root.replaceChildren();
        if (!data) return noFile(root, "Parlay of the day");
        const p = data.parlay;
        const card = el("div", null, root, "dp-mini");
        card.dataset.sport = sport;
        const head = el("div", null, card, "dp-mini-head");
        el("strong", sport + " parlay of the day", head);
        const consensus = p && p.mode === "consensus";
        if (p) {
          el(
            "span",
            consensus
              ? p.legs.length + " legs · pays ≈" + (+p.payout_multiple).toFixed(2) + "x · our chance " + pct(p.combined_market_prob) + " to hit"
              : p.legs.length + " legs · pays ≈" + (+p.payout_multiple).toFixed(2) + "x · our chance " + pct(p.combined_model_prob) + " to hit",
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
          copy.onclick = () => copyText(parlayText(p), () => (msg.textContent = "Copied."));
          const ol = el("ol", null, card, "dp-mini-legs");
          for (const l of p.legs) legLine(el("li", null, ol), l);
          parlayCall(card);
        } else el("span", data.parlay_note || "No combination of legs passed the parlay rules at about 2x today, so there is no parlay.", head, "dp-mini-sum");
        // v0.21.21: just the header, legs and payout. Only an old-prices warning and the link stay.
        const foot = el("div", null, card, "dp-mini-foot" + (stale() ? " dp-stale-text" : ""));
        if (stale())
          foot.appendChild(document.createTextNode("Kalshi prices are " + (data.date < today() ? "from an earlier day" : Math.round(ageHours()) + " h old") + ". "));
        if (o.details) {
          const a = el("a", "Best plays and Bet Builder →", foot, "dp-link");
          a.href = o.details;
        }
      });
    }
    // v0.21.21: game cards show one pick only (the Our pick box), so this draws nothing for any
    // sport. Kept so older callers do not break.
    function outlook() {
      return null;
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
        window.JLRecommend.list(body, window.JLRecommend.games(FILE[sport] || sport)); // v0.21.38: the same results as the game cards
        // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
        if (window.JLParlayBuilder) {
          const PB = window.JLParlayBuilder;
          PB.mount(body, { sport, legs: () => PB.fromPicksFile(data), empty: "No " + sport + " bets right now." });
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
    details: "nba_kalshi.html",
    code: (a) => NBA[String(a || "").toUpperCase()] || String(a || "").toUpperCase(),
  });
})();
