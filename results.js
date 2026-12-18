/* v0.21.12 Finished-game results on the slate cards.

   For a game that has started or finished, shows what the model said before kickoff
   (winner, spread and total) and whether each call was right, plus any Kalshi pick the
   site published for that game (from the Pick tracker).

   Where the pregame prediction comes from, best first:
     1. model/game_results.json  saved by the cloud refresh before kickoff (same for everyone)
     2. this browser's forecast journal (JLEval) and reference-line snapshots (JLReference),
        saved when the slate was opened before kickoff
   Final scores come from the ESPN scoreboard the slate already loads.
   The grading rules match model/game_results.py (tests/test_results.js checks both). */
(function (root) {
  "use strict";
  const MAX_PRICE = 0.6; // -150; same as model/game_results.py
  const HIT = "hit", MISS = "miss", PUSH = "push", PENDING = "pending";
  const SPORT = { NFL: "nfl", NBA: "nba", NCAAF: "cfb" };
  const CODE = {
    nfl: { LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" },
    nba: { GS: "GSW", NY: "NYK", NO: "NOP", SA: "SAS", UTAH: "UTA", WSH: "WAS", BK: "BKN", PHO: "PHX" },
    cfb: { MTSU: "MTU", "M-OH": "MOH", UL: "ULL", "UL MON": "ULM", "MIA (OH)": "MOH" },
  };
  const fin = (x) => typeof x === "number" && Number.isFinite(x);
  const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const code = (sport, abbr) => {
    const a = String(abbr || "").toUpperCase();
    return (CODE[sport] || {})[a] || a;
  };
  const lineText = (x) => (x === 0 ? "PK" : (x > 0 ? "+" : "−") + String(Math.abs(x)));
  const half = (v) => (Math.sign(v) * Math.round(Math.abs(v) * 2)) / 2;
  const american = (p) => {
    if (!(p > 0 && p < 1)) return "";
    const v = p >= 0.5 ? -Math.round((100 * p) / (1 - p)) : Math.round((100 * (1 - p)) / p);
    return v > 0 ? "+" + v : "−" + Math.abs(v);
  };

  // ------------------------------------------------------------ grading (same as game_results.py)
  function predictions(model, market, away, home) {
    const out = [];
    const m = model.home_margin, t = model.total, p = model.home_win;
    let side = null;
    if (fin(p) && p !== 0.5) side = p > 0.5 ? "home" : "away";
    else if (fin(m) && m !== 0) side = m > 0 ? "home" : "away";
    if (side) {
      const team = side === "home" ? home : away, kh = market.kalshi_home_win;
      out.push({
        market: "winner", side, pick: team, label: team + " to win",
        model_prob: fin(p) ? (side === "home" ? p : 1 - p) : null,
        price: fin(kh) ? (side === "home" ? kh : 1 - kh) : null,
      });
      const pr = out[out.length - 1];
      pr.playable = pr.price == null || pr.price <= MAX_PRICE;
    }
    const h = market.spread_home;
    if (fin(m) && fin(h) && m + h !== 0) {
      const s = m + h > 0 ? "home" : "away", team = s === "home" ? home : away, line = s === "home" ? h : -h;
      out.push({ market: "spread", side: s, pick: team, line, spread_home: h, label: team + " " + lineText(line), model_home_margin: m, playable: true });
    }
    const tl = market.total;
    if (fin(t) && fin(tl) && t !== tl) {
      const s = t > tl ? "over" : "under";
      out.push({ market: "total", side: s, pick: s, line: tl, label: (s === "over" ? "Over " : "Under ") + tl, model_total: t, playable: true });
    }
    return out;
  }
  function gradeOne(pr, away, home) {
    const margin = home - away;
    if (pr.market === "winner") return margin === 0 ? PUSH : (margin > 0) === (pr.side === "home") ? HIT : MISS;
    if (pr.market === "spread") {
      const c = margin + pr.spread_home;
      return c === 0 ? PUSH : (c > 0) === (pr.side === "home") ? HIT : MISS;
    }
    if (pr.market === "total") {
      const tot = away + home;
      return tot === pr.line ? PUSH : (tot > pr.line) === (pr.side === "over") ? HIT : MISS;
    }
    return PENDING;
  }
  function grade(rec, final) {
    return predictions(rec.model || {}, rec.market || {}, rec.away, rec.home).map((pr) =>
      Object.assign(pr, { result: final ? gradeOne(pr, final.away, final.home) : PENDING }),
    );
  }

  // ------------------------------------------------------------ data
  let data = null, tracker = null, loading = null;
  function load(fetchFn) {
    const f = fetchFn || (typeof fetch === "function" ? fetch : null);
    if (!f) return Promise.resolve(null);
    if (!loading) {
      const get = (u) =>
        f(u, { cache: "no-store" })
          .then((r) => (r.ok ? r.json() : null))
          .catch(() => null);
      loading = Promise.all([get("model/game_results.json"), get("model/tracker_results.json")]).then(([a, b]) => {
        data = a;
        tracker = b;
        return a;
      });
    }
    return loading;
  }
  function setData(a, b) {
    data = a;
    tracker = b || null;
    loading = Promise.resolve(a);
  }
  function sideMatch(sport, recCode, recName, t) {
    const team = t.team || {};
    return (
      recCode === code(sport, team.abbreviation) ||
      (!!recName && [team.displayName, team.location, team.shortDisplayName, team.name].some((n) => n && norm(n) === norm(recName)))
    );
  }
  // The saved pregame record for an ESPN slate game, or null.
  function saved(slateSport, g) {
    const sport = SPORT[slateSport];
    if (!data || !sport || !g || !g.away || !g.home) return null;
    const kick = Date.parse(g.date);
    return (
      (data.games || []).find(
        (r) =>
          r.sport === sport &&
          Math.abs(Date.parse(r.kickoff) - kick) < 36 * 36e5 &&
          sideMatch(sport, r.away, r.away_name, g.away) &&
          sideMatch(sport, r.home, r.home_name, g.home),
      ) || null
    );
  }
  // Fallback: this browser's own journal (model scores) and reference snapshot (ESPN line).
  function parseLine(s, g) {
    // ESPN "details": "SF -11.5", "EVEN" or "PK". Returns the home team's spread.
    const t = String(s || "").trim();
    if (/^(even|pk|pick'?em)$/i.test(t)) return 0;
    const m = t.match(/^(\S+)\s+([+-]?\d+(?:\.\d+)?)$/);
    if (!m) return null;
    const v = Number(m[2]), who = m[1].toUpperCase();
    if (who === String(g.home.team.abbreviation).toUpperCase()) return v;
    if (who === String(g.away.team.abbreviation).toUpperCase()) return -v;
    return null;
  }
  function local(slateSport, g, storage) {
    if (!storage || !root.JLEval) return null;
    let j = null, ref = null;
    try {
      j = root.JLEval.records(storage).find((r) => r.sport === slateSport && r.id === String(g.id));
      if (root.JLReference) ref = root.JLReference.records(storage).find((r) => r.sport === slateSport && String(r.id) === String(g.id));
    } catch {
      return null;
    }
    if (!j) return null;
    const p = j.prediction;
    const o = ref && (ref.references || []).find((x) => x.line || x.total != null);
    const market = {};
    if (o) {
      const h = parseLine(o.line, g);
      if (fin(h)) market.spread_home = h;
      if (fin(o.total)) market.total = o.total;
      market.spread_source = market.total_source = o.provider + " via ESPN (saved in this browser)";
    }
    const sp = SPORT[slateSport], a = code(sp, g.away.team.abbreviation), h = code(sp, g.home.team.abbreviation);
    return {
      away: a, home: h, kickoff: g.date, snapshot_at: j.recorded_at, source: j.model + " (saved in this browser)",
      model: { away_score: p.away, home_score: p.home, home_margin: p.home - p.away, total: p.home + p.away, home_win: p.p },
      market, local: true,
    };
  }
  // Kalshi picks the site published for this game (Pick tracker), single bets only.
  function trackedPicks(slateSport, g, rec) {
    const sport = SPORT[slateSport];
    if (!tracker || !sport) return [];
    const a = rec ? rec.away : code(sport, g.away.team.abbreviation),
      h = rec ? rec.home : code(sport, g.home.team.abbreviation);
    const kick = Date.parse(g.date);
    const seen = new Set();
    return (tracker.ledger || []).filter((x) => {
      if (x.sport !== sport || x.category === "parlay" || x.game !== a + " @ " + h) return false;
      const st = Date.parse(x.starts);
      if (Number.isFinite(st) && Math.abs(st - kick) > 36 * 36e5) return false;
      if (seen.has(x.ticker + x.side)) return false;
      seen.add(x.ticker + x.side);
      return true;
    });
  }

  // ------------------------------------------------------------ render
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  const MARK = { hit: "✓ Hit", miss: "✗ Miss", push: "Push", pending: "Pending", won: "✓ Won", lost: "✗ Lost", void: "Void" };
  function finalScore(g) {
    if (g.state !== "post" || g.completed === false) return null;
    const a = Number(g.away.score), h = Number(g.home.score);
    return /^\d+$/.test(String(g.away.score)) && /^\d+$/.test(String(g.home.score)) ? { away: a, home: h } : null;
  }
  function describe(pr, g, rec) {
    if (pr.market === "winner")
      return (
        "Team model alone: " + pr.pick + (fin(pr.model_prob) ? " (" + Math.round(pr.model_prob * 100) + "% to win)" : "") +
        (fin(pr.price) ? " · Kalshi " + Math.round(pr.price * 100) + "¢ " + american(pr.price) : "") +
        (pr.playable === false ? " · worse than −150, info only" : "")
      );
    if (pr.market === "spread") {
      const m = pr.model_home_margin, lead = m >= 0 ? rec.home : rec.away;
      return "Team model alone: " + pr.label + " (model " + (half(m) === 0 ? "even" : lead + " by " + Math.abs(half(m))) + ")";
    }
    return "Team model alone: " + pr.label + " (model total " + half(pr.model_total) + ")";
  }
  function outcome(pr, f, rec) {
    if (!f) return "";
    const margin = f.home - f.away, tot = f.home + f.away;
    if (pr.market === "winner") return margin === 0 ? "Tie" : (margin > 0 ? rec.home : rec.away) + " won";
    if (pr.market === "spread") return margin === 0 ? "Tied" : (margin > 0 ? rec.home : rec.away) + " by " + Math.abs(margin);
    return "Final total " + tot;
  }
  // Fills the card's summary panel for a started or finished game. Returns true if it drew anything.
  function panel(box, g, slateSport, storage) {
    const live = g.state === "in", f = finalScore(g);
    if (!live && !f && g.state !== "post") return false;
    const rec = saved(slateSport, g) || local(slateSport, g, storage);
    const away = g.away.team.abbreviation, home = g.home.team.abbreviation;
    const wrap = el("div", null, box, "gr");
    // Score line.
    const head = el("div", null, wrap, "gr-head");
    if (f) {
      const w = f.home === f.away ? null : f.home > f.away ? home : away;
      el("div", "FINAL", head, "sectionlabel");
      el("div", away + " " + f.away + " – " + f.home + " " + home, head, "gr-score");
      el("div", (w ? w + " won by " + Math.abs(f.home - f.away) : "Tie") + " · Total " + (f.home + f.away), head, "smallnote");
    } else {
      el("div", live ? "IN PROGRESS" : String(g.status || "").toUpperCase(), head, "sectionlabel");
      if (live) el("div", away + " " + (g.away.score ?? "—") + " – " + (g.home.score ?? "—") + " " + home, head, "gr-score");
    }
    // Pregame lines.
    const grid = el("div", null, wrap, "linegrid");
    const mk = el("div", null, grid);
    el("div", "Market line · pregame", mk, "sectionlabel");
    const mkt = (rec && rec.market) || {};
    const parts = [];
    if (fin(mkt.spread_home)) parts.push(mkt.spread_home === 0 ? "PK" : (mkt.spread_home < 0 ? home : away) + " −" + Math.abs(mkt.spread_home));
    if (fin(mkt.total)) parts.push("O/U " + mkt.total);
    el("div", parts.length ? parts.join(" · ") : "Not saved", mk, "linevalue");
    if (parts.length) el("div", mkt.spread_source || mkt.total_source || "", mk, "smallnote");
    const md = el("div", null, grid);
    el("div", "Model line · pregame", md, "sectionlabel");
    const mm = rec && rec.model;
    el(
      "div",
      mm && fin(mm.home_margin)
        ? (half(mm.home_margin) === 0 ? "Even" : (mm.home_margin > 0 ? home : away) + " −" + Math.abs(half(mm.home_margin))) +
            (fin(mm.total) ? " · " + half(mm.total) + " total" : "")
        : "Not saved",
      md,
      "linevalue",
    );
    if (mm) el("div", (rec.source || "Model") + " · saved " + new Date(rec.snapshot_at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }), md, "smallnote");
    if (!rec) {
      el("p", "No pregame model prediction was saved for this game, so it can’t be graded. Predictions are saved automatically for games that start after the site’s refresh picks them up.", wrap, "smallnote");
    } else {
      const preds = grade(rec, f);
      const done = preds.filter((p) => p.result === HIT || p.result === MISS);
      el(
        "div",
        f ? "TEAM MODEL CALLS · " + done.filter((p) => p.result === HIT).length + " of " + done.length + " right" + (preds.some((p) => p.result === PUSH) ? " (+ push)" : "") : "TEAM MODEL CALLS · pending",
        wrap,
        "sectionlabel outlooklabel",
      );
      const list = el("ul", null, wrap, "gr-list");
      for (const pr of preds) {
        const li = el("li", null, list, "gr-row gr-" + pr.result);
        el("span", { winner: "Moneyline", spread: "Spread", total: "Total" }[pr.market], li, "gr-kind");
        el("span", describe(pr, g, rec), li, "gr-what");
        el("span", outcome(pr, f, rec), li, "gr-out");
        el("b", MARK[pr.result], li, "gr-mark");
      }
      if (!preds.length) el("li", "The saved prediction had no line to compare against.", list, "smallnote");
    }
    // Published Kalshi picks for this game.
    const picks = trackedPicks(slateSport, g, rec);
    if (picks.length) {
      el("div", "SITE PICKS ON KALSHI", wrap, "sectionlabel outlooklabel");
      const list = el("ul", null, wrap, "gr-list");
      for (const x of picks) {
        const r = x.result === "won" ? "hit" : x.result === "lost" ? "miss" : x.result === "void" ? "push" : "pending";
        const li = el("li", null, list, "gr-row gr-" + r);
        el("span", { model_pick: "Model pick", best_play: "Best play" }[x.category] || "Pick", li, "gr-kind");
        el("span", x.label + " · " + Math.round(x.ask * 100) + "¢ " + american(x.ask) + (fin(x.model_prob) ? " · model " + Math.round(x.model_prob * 100) + "%" : ""), li, "gr-what");
        el("span", "", li, "gr-out");
        el("b", MARK[x.result] || "Pending", li, "gr-mark");
      }
      el("div", "Kalshi picks are graded from Kalshi’s own settlement on the Pick tracker.", wrap, "smallnote");
    }
    return true;
  }

  // Upcoming games: the model's winner, spread and total calls against the market line,
  // so the outlook covers the point total too. Model numbers are the card's own forecast (f);
  // lines come from the saved snapshot, else ESPN's reference line on the slate.
  function pregame(box, g, slateSport, f) {
    if (!f || !g || g.state !== "pre") return false;
    const rec = saved(slateSport, g);
    const sp = SPORT[slateSport];
    const away = rec ? rec.away : code(sp, g.away.team.abbreviation), home = rec ? rec.home : code(sp, g.home.team.abbreviation);
    const market = Object.assign({}, rec && rec.market);
    const ref = !g.cached ? g.reference : null;
    if (!fin(market.spread_home) && ref && ref.line) {
      const h = parseLine(ref.line, g);
      if (fin(h)) {
        market.spread_home = h;
        market.spread_source = ref.provider + " via ESPN";
      }
    }
    if (!fin(market.total) && ref && fin(ref.total)) {
      market.total = ref.total;
      market.total_source = ref.provider + " via ESPN";
    }
    const model = {
      home_margin: f.home_score - f.away_score,
      total: f.home_score + f.away_score,
      home_win: fin(f.home_win_probability) ? f.home_win_probability : null,
    };
    const preds = predictions(model, market, away, home);
    if (!preds.length) return false;
    const r = { away, home };
    el("div", "TEAM MODEL ALONE CALLS · winner, spread, total (graded after the game; not our pick)", box, "sectionlabel outlooklabel");
    const list = el("ul", null, box, "gr-list");
    for (const pr of preds) {
      const li = el("li", null, list, "gr-row gr-pending");
      el("span", { winner: "Moneyline", spread: "Spread", total: "Total" }[pr.market], li, "gr-kind");
      el("span", describe(pr, g, r), li, "gr-what");
      el("span", pr.market === "spread" ? market.spread_source || "" : pr.market === "total" ? market.total_source || "" : "", li, "gr-out");
      el("b", "", li, "gr-mark");
    }
    if (!preds.some((p) => p.market === "total"))
      el("div", "Total call appears once a market total is posted.", box, "smallnote");
    return true;
  }

  const api = { pregame, load, setData, saved, local, predictions, gradeOne, grade, trackedPicks, panel, parseLine, finalScore };
  root.JLResults = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
