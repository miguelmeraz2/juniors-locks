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
    el(
      "p",
      "Honest read: these edges are a few cents. In backtests the sportsbook line was more accurate than the team model on spreads, so no play here is a sure thing and none should be bet big.",
      box,
      "picks-note dp-warn",
    );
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
      const jump = el("a", "Best plays and Bet Builder →", foot, "dp-link");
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
      // v0.21.18: everything else on this tab was replaced by the Bet Builder (v0.21.20 name).
      if (window.JLParlayBuilder) {
        const PB = window.JLParlayBuilder;
        PB.mount(body, { sport: "NFL", legs: () => PB.fromPicksFile(data), empty: "No NFL bets in today’s picks file. Run bash refresh_picks.command." });
      }
    });
  }

  window.JLMarket = Object.assign(window.JLMarket || {}, { ready: load, nfl, cdl, mountParlay, mountDetails, data: () => data });
})();
