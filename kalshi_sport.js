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

   window.JLKalshi.register(sport, {file, refresh, details, code(espnAbbr)}) -> api
   window.JLKalshi.get(sport) -> api or null
   api.ready()                    Promise, resolves once the file is read
   api.game(espnGame)             the file's game for an ESPN slate game, or null
   api.mountParlay(el)            small parlay card (top of the Games tab)
   api.mountTop(el, games, jump)  NBA: "Our picks" (one per game); others: top even-money plays
   api.outlook(el, espnGame)      no-op since v0.21.21 (cards show one pick)
   api.mountDetails(el)           the full Kalshi picks & parlay tab
*/
(function () {
  const registry = {};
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
      loading = null,
      failed = null;
    const o = Object.assign({ code: (x) => x, refresh: "bash refresh_picks.command", details: "" }, opts);
    function ready() {
      if (!loading)
        loading = fetch(o.file, { cache: "no-store" })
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
    const ageHours = () => (data ? (Date.now() - Date.parse(data.kalshi_retrieved_at)) / 36e5 : null);
    const when = () => new Date(data.kalshi_retrieved_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
    const stale = () => ageHours() > STALE_HOURS || data.date < today(); // tomorrow’s slate the night before is fine
    function game(g) {
      if (!data || !g || !g.away || !g.home) return null;
      const away = o.code(g.away.team.abbreviation),
        home = o.code(g.home.team.abbreviation);
      return (data.games || []).find((x) => x.away === away && x.home === home && (!x.date || !g.date || Math.abs(Date.parse(x.start || x.date) - Date.parse(g.date)) < 36 * 36e5)) || null;
    }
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
      el("p", what + ": no " + sport + " picks file yet (" + (failed || "not found") + "). Run " + o.refresh + " to build today’s picks.", root, "picks-note");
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
              : p.legs.length + " legs · pays ≈" + (+p.payout_multiple).toFixed(2) + "x · our chance " + pct(p.combined_model_prob) + " to hit (Kalshi " + pct(p.combined_market_prob) + ")",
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
          if (window.JLExtras && window.JLExtras.parlayCost) window.JLExtras.parlayCost(card, p);
        } else el("span", data.parlay_note || "No combination of legs passed the parlay rules at about 2x today, so there is no parlay.", head, "dp-mini-sum");
        const foot = el("div", null, card, "dp-mini-foot" + (stale() ? " dp-stale-text" : ""));
        foot.appendChild(
          document.createTextNode(
            "Kalshi prices from " + when() + " for games on " + new Date(data.date + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) +
              (stale() ? " (" + (data.date < today() ? "an earlier day" : Math.round(ageHours()) + " h old") + ": run " + o.refresh + ")" : "") +
              (consensus
                ? ". No proven edge: these are sides our pick favours, priced for about 2x. Our chance is Kalshi’s price, so expect to lose the fees on average. Not a lock: it loses about " +
                  Math.round((1 - p.combined_market_prob) * 10) + " times in 10. "
                : ". Each leg’s chance beats its Kalshi price after the fee. Not a lock" +
                  (p ? ": by our chance it loses about " + Math.round((1 - p.combined_model_prob) * 10) + " times in 10" : "") + ". "),
          ),
        );
        if (o.details) {
          const a = el("a", "Best plays and Bet Builder →", foot, "dp-link");
          a.href = o.details;
        }
      });
    }
    // v0.21.21 (NBA): the same Our pick as the game card (winner, chance, fair moneyline, spread,
    // total), listed only for games whose pick is priced −150 to +150 (40–60% chance), so the
    // top of the tab never leads with a heavy favourite.
    const OUR_PICKS_BAND = [0.4, 0.6];
    function ourPicks(box, games, jump) {
      const head = el("div", null, box, "picks-head");
      el("h2", "Our picks", head);
      const span = el("span", "Waiting for Kalshi prices", head);
      const body = el("div", null, box);
      ready().then(() => {
        if (!data) {
          span.textContent = "No picks file";
          return noFile(body, "Our picks");
        }
        const P = window.JLPrediction;
        const priced = (games || [])
          .filter((g) => g.state === "pre" && Date.parse(g.date) > Date.now())
          .map((g) => [g, P && game(g) ? P.fromNBA(game(g), data) : null])
          .filter(([, p]) => p && p.source === "blend" && Number.isFinite(p.prob));
        const rows = priced.filter(([, p]) => p.prob >= OUR_PICKS_BAND[0] && p.prob <= OUR_PICKS_BAND[1]);
        span.textContent = priced.length ? rows.length + " of " + priced.length + " games priced −150 to +150" : "No upcoming game has a Kalshi price yet";
        if (!rows.length) {
          el(
            "p",
            priced.length
              ? "No pick today is priced between −150 and +150. Every game’s pick is still on its card below."
              : "Our picks appear once Kalshi prices are loaded for upcoming games (run " + o.refresh + ").",
            body,
            "picks-note",
          );
          return;
        }
        const wrap = el("div", null, body, "picks-wrap");
        const t = el("table", null, wrap, "picks-table our-picks");
        const hr = el("tr", null, el("thead", null, t));
        for (const [x, c] of [["Game", ""], ["Our pick", ""], ["Chance", "num"], ["Moneyline", "num"], ["Spread", "num"], ["Total", "num"]]) el("th", x, hr, c);
        const tb = el("tbody", null, t);
        for (const [g, p] of rows) {
          const tr = el("tr", null, tb);
          const gtd = el("td", null, tr);
          const label = g.away.team.abbreviation + " @ " + g.home.team.abbreviation;
          if (jump) jump(g, el("a", label, gtd, "picks-game"));
          else el("span", label, gtd, "picks-game");
          el("small", new Date(g.date).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }), gtd);
          const t = (p.homeFav ? g.home : g.away).team;
          el("td", t.displayName, tr, "picks-side");
          el("td", pct(p.prob), tr, "num");
          el("td", american(p.prob) || "—", tr, "num");
          el("td", p.margin == null ? "—" : p.margin < 0.05 ? "Pick’em" : t.abbreviation + " −" + p.margin.toFixed(1), tr, "num");
          el("td", p.total == null ? "—" : p.total.toFixed(1), tr, "num");
        }
        el(
          "p",
          "Only picks priced −150 to +150 are listed here; every game’s pick is on its card below, the same as this table. Chance is how often we expect the pick to win; Moneyline is the fair price for that chance (bet it only at better odds). Spread and total are what we think they should be. They follow Kalshi’s prices, because Kalshi has been more accurate than our team stats this season. Tap a game to jump to its card.",
          body,
          "picks-note",
        );
      });
    }
    function mountTop(box, games, jump) {
      if (sport === "NBA") return ourPicks(box, games, jump);
      const head = el("div", null, box, "picks-head");
      el("h2", "Model picks", head);
      const span = el("span", "Waiting for Kalshi prices", head);
      const body = el("div", null, box);
      ready().then(() => {
        if (!data) {
          span.textContent = "No picks file";
          return noFile(body, "Model picks");
        }
        // v0.21.13 fair-price view: Kalshi was more accurate than the model in the season check, so
        // these are the model's best-priced leans next to Kalshi's fair price, not claimed edges.
        const F = window.JLFair;
        const band = (data.settings || {}).pick_price || [0.35, 0.60];
        const lo = Math.round(band[0] * 100),
          hi = Math.round(band[1] * 100);
        const rows = F ? F.leans(data, band, (data.settings || {}).top_picks || 4) : data.top_picks || [];
        span.textContent = rows.length ? (rows.length === 1 ? "The model’s top lean priced " : "The model’s top " + rows.length + " leans priced ") + lo + "–" + hi + "¢, with Kalshi’s fair price" : "No side or total priced " + lo + "–" + hi + "¢ today";
        if (F) F.record(body, sport);
        if (!rows.length) {
          el("p", "No unflagged side or total is priced " + lo + "–" + hi + "¢ for these games. Each game’s model outlook is still on its card below.", body, "picks-note");
          return;
        }
        const wrap = el("div", null, body, "picks-wrap");
        const t = el("table", null, wrap, "picks-table top-edges");
        const hr = el("tr", null, el("thead", null, t));
        for (const [x, c] of [["#", "num"], ["Game", ""], ["Bet on Kalshi", ""], ["Kalshi price", "num"], ["Pays", "num"], ["Kalshi chance", "num"], ["Our chance", "num"], ["Edge", "num"]]) el("th", x, hr, c);
        if (window.JLExtras && window.JLExtras.headCells) window.JLExtras.headCells(hr);
        const tb = el("tbody", null, t);
        rows.forEach((l, i) => {
          const tr = el("tr", null, tb);
          el("td", String(i + 1), tr, "num");
          const gtd = el("td", null, tr);
          const g = (games || []).find((x) => {
            const f = game(x);
            return f && l.game === f.away + " @ " + f.home;
          });
          if (g && jump) jump(g, el("a", l.game, gtd, "picks-game"));
          else el("span", l.game, gtd, "picks-game");
          if (l.occurs) el("small", new Date(Date.parse(l.occurs) - 3 * 36e5).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }), gtd);
          const bet = el("td", null, tr, "picks-side");
          link(bet, l.url, l.label) || (bet.textContent = l.label);
          const pc = el("td", cents(l.ask), tr, "num");
          el("small", american(l.ask), pc);
          el("td", F ? F.payout(l.ask) : "—", tr, "num");
          el("td", pct(l.market_prob), tr, "num");
          el("td", pct(l.model_prob), tr, "num");
          const ec = el("td", signed(l.edge), tr, "num");
          ec.title = "Our chance " + pct(l.model_prob, 1) + " minus Kalshi " + cents(l.ask) + " + fee " + cents(l.fee) + ". Not a proven edge.";
          if (window.JLExtras && window.JLExtras.legCells) window.JLExtras.legCells(tr, l);
        });
        el(
          "p",
          "Up to " + ((data.settings || {}).top_picks || 4) + " sides or totals priced " + lo + "–" + hi + "¢ (about " + american(lo / 100).replace("−", "+") + " to " + american(hi / 100) + "), one per game. Kalshi chance is the fair price (the middle of the bid and ask). Pays is the return per $1 if it wins, before fees. Tap a game to jump to its card.",
          body,
          "picks-note",
        );
      });
    }
    // v0.21.21: game cards show one pick only (the Our pick box), so this draws nothing for any
    // sport. Kept so older callers do not break.
    function outlook() {
      return null;
    }
    // v0.21.14: the NFL-style "Best plays today" box that leads the Kalshi picks page.
    // The model's top leans (fair-price view), one per game, each with its stake and Open link.
    function bestPlays(root) {
      const F = window.JLFair;
      const band = (data.settings || {}).pick_price || [0.35, 0.60];
      const lo = Math.round(band[0] * 100),
        hi = Math.round(band[1] * 100);
      const rows = F ? F.leans(data, band, 5) : (data.top_picks || []).slice(0, 5);
      const box = el("div", null, root, "dp-best");
      const h = el("div", null, box, "picks-head");
      el("h2", "Best plays today", h);
      el("span", "Top plays priced " + lo + "–" + hi + "¢, one per game", h);
      if (!rows.length) el("p", "Nothing is priced " + lo + "–" + hi + "¢ with clean data right now. That is a real answer: no bet is better than a bad one.", box, "picks-note");
      else {
        const ol = el("ol", null, box, "dp-bestlist");
        for (const l of rows) {
          const li = el("li", null, ol);
          el("strong", l.label, li);
          li.appendChild(
            document.createTextNode(
              " · " + l.game + " · buy " + (l.side === "yes" ? "YES" : "NO") + " at " + cents(l.ask) + " · our chance " + pct(l.model_prob) + (pct(l.model_prob) !== pct(l.market_prob) ? " · Kalshi " + pct(l.market_prob) : "") + " ",
            ),
          );
          if (window.JLExtras && window.JLExtras.stakeCell) window.JLExtras.stakeCell(li, l.model_prob, l.cost, false, "span", l);
          link(li, l.url);
        }
      }
      el(
        "p",
        "Honest read: none of these is a proven edge. Our chance has not beaten Kalshi’s price this season, so none is a sure thing and none should be bet big.",
        box,
        "picks-note dp-warn",
      );
    }
    function mountDetails(body) {
      if (!body) return;
      body.replaceChildren();
      el("p", "Loading today’s " + sport + " Kalshi picks…", body, "picks-note");
      ready().then(() => {
        body.replaceChildren();
        if (!data) return noFile(body, "Kalshi picks");
        el(
          "div",
          "Kalshi prices from " + when() + " for games on " + data.date + ". Team data through " + data.data_through + ". " + data.markets_seen + " Kalshi markets, " + data.legs_priced + " bets priced, " + data.legs_flagged + " left out (thin or wide books, or started)." +
            (stale() ? " These prices are old or for another day: run " + o.refresh + " before betting." : ""),
          body,
          "dp-banner" + (stale() ? " dp-stale" : ""),
        );
        bestPlays(body);
        // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
        if (window.JLParlayBuilder) {
          const PB = window.JLParlayBuilder;
          PB.mount(body, { sport, legs: () => PB.fromPicksFile(data), empty: "No " + sport + " bets in today’s picks file. Run " + o.refresh + "." });
        }
      });
    }
    const api = { ready, game, mountParlay, mountTop, outlook, mountDetails, data: () => data, sport };
    registry[sport] = api;
    return api;
  }
  window.JLKalshi = { register, get: (s) => registry[s] || null };

  // NBA: ESPN abbreviations -> the codes in nba_picks_results.json.
  const NBA = { GS: "GSW", NY: "NYK", NO: "NOP", SA: "SAS", UTAH: "UTA", WSH: "WAS", BK: "BKN", PHO: "PHX" };
  register("NBA", {
    file: "model/nba_picks_results.json",
    refresh: "bash refresh_nba_picks.command",
    details: "nba_kalshi.html",
    code: (a) => NBA[String(a || "").toUpperCase()] || String(a || "").toUpperCase(),
  });
})();
