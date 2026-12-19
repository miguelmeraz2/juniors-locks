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
   api.mountTop(el, games, jump)  "Model picks": top even-money edges only
   api.outlook(el, espnGame)      one-line model vs Kalshi outlook for a game card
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
    // Each leg shows the same chance the parlay's headline multiplies: the blended model chance,
    // or for a consensus parlay (where the blend is Kalshi's own price) the model on its own, labelled so.
    function legLine(parent, l, consensus) {
      el("b", l.label, parent);
      const chance = consensus && l.model_raw != null ? "model alone " + pct(l.model_raw) : "model " + pct(l.model_prob);
      parent.appendChild(document.createTextNode(" · " + l.game + " · Kalshi " + cents(l.ask) + " · " + chance + " "));
      link(parent, l.url);
    }
    function parlayText(p) {
      return (
        sport + " parlay (" + data.date + ", pays ≈" + (+p.payout_multiple).toFixed(2) + "x on Kalshi prices):\n" +
        p.legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ") Kalshi " + cents(l.ask) + ", model " + pct(l.model_prob) + " " + (l.url || "")).join("\n")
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
              ? p.legs.length + " legs · pays ≈" + (+p.payout_multiple).toFixed(2) + "x · Kalshi " + pct(p.combined_market_prob) + " to hit (model alone " + pct(p.combined_raw_model_prob) + ")"
              : p.legs.length + " legs · pays ≈" + (+p.payout_multiple).toFixed(2) + "x · model " + pct(p.combined_model_prob) + " to hit (Kalshi " + pct(p.combined_market_prob) + ")",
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
          for (const l of p.legs) legLine(el("li", null, ol), l, consensus);
          if (window.JLExtras && window.JLExtras.parlayCost) window.JLExtras.parlayCost(card, p);
        } else el("span", data.parlay_note || "No combination of legs passed the parlay rules at about 2x today, so there is no parlay.", head, "dp-mini-sum");
        const foot = el("div", null, card, "dp-mini-foot" + (stale() ? " dp-stale-text" : ""));
        foot.appendChild(
          document.createTextNode(
            "Kalshi prices from " + when() + " for games on " + new Date(data.date + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) +
              (stale() ? " (" + (data.date < today() ? "an earlier day" : Math.round(ageHours()) + " h old") + ": run " + o.refresh + ")" : "") +
              (consensus
                ? ". No proven edge: the " + sport + " model has been less accurate than Kalshi, so these are the sides both Kalshi and the model favour, priced for about 2x. Expect to lose the fees on average. Not a lock: it loses about " +
                  Math.round((1 - p.combined_market_prob) * 10) + " times in 10. "
                : ". Each leg’s model chance beats its Kalshi price after the fee. Not a lock" +
                  (p ? ": by the model it loses about " + Math.round((1 - p.combined_model_prob) * 10) + " times in 10" : "") + ". "),
          ),
        );
        if (o.details) {
          const a = el("a", "Every game, all bets and the backtest →", foot, "dp-link");
          a.href = o.details;
        }
      });
    }
    function mountTop(box, games, jump) {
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
        for (const [x, c] of [["#", "num"], ["Game", ""], ["Bet on Kalshi", ""], ["Kalshi price", "num"], ["Pays", "num"], ["Kalshi chance", "num"], ["Model alone", "num"], ["Model vs price", "num"]]) el("th", x, hr, c);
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
          const lean = F ? F.leanOf(l) : l.edge;
          el("td", pct(lean + l.cost), tr, "num");
          const ec = el("td", signed(lean), tr, "num");
          ec.title = "Model alone " + pct(lean + l.cost, 1) + " minus Kalshi " + cents(l.ask) + " + fee " + cents(l.fee) + ". A plus number is the model’s opinion, not a proven edge.";
          if (window.JLExtras && window.JLExtras.legCells) window.JLExtras.legCells(tr, l);
        });
        el(
          "p",
          "Up to " + ((data.settings || {}).top_picks || 4) + " sides or totals priced " + lo + "–" + hi + "¢ (about " + american(lo / 100).replace("−", "+") + " to " + american(hi / 100) + "), one per game, where the model on its own likes the bet most relative to Kalshi’s price. Kalshi chance is the fair price (the middle of the bid and ask). Pays is the return per $1 if it wins, before fees. Tap a game to jump to its card.",
          body,
          "picks-note",
        );
      });
    }
    function outlook(box, g) {
      const x = game(g);
      if (!x || !x.model) return null;
      const m = x.model,
        div = el("div", null, box, "kx-outlook");
      el("div", "MODEL VS KALSHI", div, "sectionlabel");
      const fav = m.home_win >= 0.5 ? x.home : x.away,
        fp = m.home_win >= 0.5 ? m.home_win : 1 - m.home_win,
        kp = x.kalshi_home_win == null ? null : m.home_win >= 0.5 ? x.kalshi_home_win : 1 - x.kalshi_home_win;
      const grid = el("div", null, div, "kx-grid");
      const kv = (k, v) => {
        const d = el("div", null, grid, "dp-kv");
        el("span", k, d);
        el("b", v, d);
      };
      // v0.21.15: say which number this is. NBA files hold the model alone; college football files hold the blend (our pick).
      const who = sport === "NCAAF" ? "our pick " : "model alone ";
      kv(fav + " to win", who + pct(fp) + " · Kalshi " + pct(kp));
      const lead = m.home_margin >= 0 ? x.home : x.away;
      kv("Line", who + lead + " −" + Math.abs(m.home_margin).toFixed(1) + (x.kalshi_spread ? " · Kalshi " + x.kalshi_spread.team + " −" + x.kalshi_spread.points : ""));
      kv("Total", who + (+m.total).toFixed(1) + (x.kalshi_total != null ? " · Kalshi " + x.kalshi_total : ""));
      const b = x.best_even_leg || x.best_leg;
      const best = el("div", null, div, "kx-best");
      if (b) {
        best.appendChild(document.createTextNode("Best bet: "));
        link(best, b.url, b.label);
        best.appendChild(document.createTextNode(" · Kalshi " + cents(b.ask) + " · model " + pct(b.model_prob) + " · edge " + signed(b.edge)));
      } else best.textContent = "No bet in this game beats Kalshi’s price after fees.";
      const notes = [];
      if (x.back_to_back && x.back_to_back.length) notes.push("Second night of a back-to-back: " + x.back_to_back.join(", ") + ".");
      for (const s of x.flags_soft || []) notes.push(s);
      if (notes.length) el("div", notes.join(" "), div, "smallnote dp-warn");
      return div;
    }
    function legsTable(parent, legs) {
      const wrap = el("div", null, parent, "picks-wrap");
      const t = el("table", null, wrap, "picks-table dp-table");
      const hr = el("tr", null, el("thead", null, t));
      for (const [x, c] of [["Bet on Kalshi", ""], ["Game", ""], ["Price", "num"], ["Model", "num"], ["Model alone", "num"], ["Edge", "num"]]) el("th", x, hr, c);
      const tb = el("tbody", null, t);
      for (const l of legs) {
        const tr = el("tr", null, tb);
        const td = el("td", null, tr);
        link(td, l.url, l.label) || (td.textContent = l.label);
        el("td", l.game, tr);
        el("td", cents(l.ask) + " " + american(l.ask), tr, "num dp-nowrap");
        el("td", pct(l.model_prob), tr, "num");
        el("td", pct(l.model_raw), tr, "num");
        el("td", signed(l.edge), tr, "num " + (l.edge > 0 ? "dp-pos" : "dp-neg"));
      }
    }
    function backtest(parent) {
      const b = data.backtest;
      const h = el("div", null, parent, "picks-head");
      el("h2", "Track record: model vs Kalshi", h);
      if (!b || !b.games) {
        el("p", "No backtest file yet. Until there is one, the model gets no weight and no edge is claimed.", parent, "picks-note");
        return;
      }
      el("span", b.games + " games, " + (b.first || "") + " to " + (b.last || ""), h);
      const t = el("table", null, el("div", null, parent, "picks-wrap"), "picks-table");
      const hr = el("tr", null, el("thead", null, t));
      for (const x of ["", "Brier (lower is better)", "Log loss", "Favourite won"]) el("th", x, hr);
      const tb = el("tbody", null, t);
      for (const [n, s] of [["Model alone", b.model], ["Kalshi 11 AM ET price", b.kalshi], ["Blend used for picks", b.blend]]) {
        if (!s) continue;
        const tr = el("tr", null, tb);
        el("td", n, tr);
        el("td", (+s.brier).toFixed(4), tr, "num");
        el("td", (+s.log_loss).toFixed(4), tr, "num");
        el("td", pct(s.hit_rate, 1), tr, "num");
      }
      el(
        "p",
        "Model weight in the blend: " + b.w + " (fitted " + b.w_fitted + " ± " + b.w_se + "; the weight is used only when it is more than 2 standard errors above 0). " +
          (b.flat_bets && b.flat_bets.bets ? "Flat $1 bets where the blend beat the price: " + b.flat_bets.bets + " bets, ROI " + pct(b.flat_bets.roi, 1) + ". " : "") +
          (b.price_note || "") + " " + (b.note || ""),
        parent,
        "picks-note",
      );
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
      el("span", "The model’s top leans priced " + lo + "–" + hi + "¢, one per game", h);
      if (!rows.length) el("p", "Nothing is priced " + lo + "–" + hi + "¢ with clean data right now. That is a real answer: no bet is better than a bad one.", box, "picks-note");
      else {
        const ol = el("ol", null, box, "dp-bestlist");
        for (const l of rows) {
          const li = el("li", null, ol);
          el("strong", l.label, li);
          const lean = F ? F.leanOf(l) : l.edge;
          li.appendChild(
            document.createTextNode(
              " · " + l.game + " · buy " + (l.side === "yes" ? "YES" : "NO") + " at " + cents(l.ask) + " · model alone " + pct(lean + l.cost) + " vs Kalshi " + pct(l.market_prob) + " · model vs price " + signed(lean) + " ",
            ),
          );
          if (window.JLExtras && window.JLExtras.stakeCell) window.JLExtras.stakeCell(li, l.model_prob, l.cost, false, "span", l);
          link(li, l.url);
        }
      }
      if (data.parlay) el("p", sport + " parlay of the day (below): " + data.parlay.legs.length + " legs, pays about " + (+data.parlay.payout_multiple).toFixed(2) + "x.", box, "picks-note");
      el(
        "p",
        "Honest read: Kalshi’s price has been more accurate than the " + sport + " model this season, so these are the model’s leans next to Kalshi’s fair price, not proven edges. None is a sure thing and none should be bet big.",
        box,
        "picks-note dp-warn",
      );
    }
    // v0.21.14: one collapsible row per game (same look as the NFL page) instead of a card grid.
    function gameRow(parent, x) {
      const d = el("details", null, parent, "dp-game");
      const s = el("summary", null, d);
      el("strong", x.away_name + " @ " + x.home_name, s);
      const m = x.model,
        b = x.best_even_leg || x.best_leg;
      // v0.21.15: the row leads with our pick (blend), not the model alone.
      const P = window.JLPrediction,
        pred = P && m ? (sport === "NBA" ? P.fromNBA(x, data) : null) : null;
      const fav = m ? (m.home_win >= 0.5 ? x.home : x.away) : null;
      el(
        "span",
        (x.start ? " · " + new Date(x.start).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "") +
          (pred ? " · " + P.summary(pred) + (pred.total != null ? " · total " + pred.total.toFixed(1) : "") : m ? " · model alone " + fav + " " + pct(m.home_win >= 0.5 ? m.home_win : 1 - m.home_win) + " · total " + (+m.total).toFixed(1) : " · no model") +
          (b ? " · best: " + b.label + " " + signed(b.edge) : " · no edge") +
          ((x.flags || []).length ? " · ⚠ " + x.flags.length + " flag" + (x.flags.length > 1 ? "s" : "") : ""),
        s,
      );
      if (pred) P.banner(d, pred);
      const c = el("div", null, d, "dp-card dp-outlook");
      if (window.JLConfidence) window.JLConfidence.mountFile(el("div", null, c, "conf-slot conf-float"), sport, x, data); // v0.21.12 confidence tier
      outlook(c, { away: { team: { abbreviation: x.away } }, home: { team: { abbreviation: x.home } }, date: x.start });
      for (const f of x.flags || []) el("div", f, c, "smallnote dp-warn");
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
        if (window.JLExtras && window.JLExtras.bankrollNote) window.JLExtras.bankrollNote(body);
        const pbox = el("div", null, body);
        mountParlay(pbox);
        const th = el("div", null, body);
        mountTop(th, [], null);
        const ph = el("div", null, body, "picks-head");
        el("h2", "All bets that beat Kalshi, by edge", ph);
        el("span", "Any price; thin and wide books left out", ph);
        const pos = (data.picks || []).filter((l) => l.edge > 0);
        if (pos.length) legsTable(body, pos.slice(0, 20));
        else el("p", "None today.", body, "picks-note");
        const leans = (data.picks || []).filter((l) => l.model_raw - l.cost > 0).sort((a, b) => b.model_raw - b.cost - (a.model_raw - a.cost));
        if (leans.length && data.model && data.model.w === 0) {
          const d = el("details", null, body, "dp-more");
          el("summary", "Model leans: where the model alone beats Kalshi (" + leans.length + "). These lost money this season.", d);
          legsTable(d, leans.slice(0, 20));
        }
        const gh = el("div", null, body, "picks-head");
        el("h2", "Every game: model vs Kalshi", gh);
        el("span", (data.games || []).length + " games", gh);
        for (const x of data.games || []) gameRow(body, x);
        backtest(body);
        for (const n of data.notes || []) el("p", n, body, "picks-note dp-warn");
        el("p", data.disclaimer, body, "picks-note");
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
