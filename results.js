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
  // v0.21.22: the board grades OUR PICK (the site's blend), winner only. Same as model/game_results.py.
  // toFixed rounds the exact value, like Python's round(), so both files agree a hair off the line.
  const r2 = (x) => (fin(x) ? +x.toFixed(2) : null);
  const r4 = (x) => (fin(x) ? +x.toFixed(4) : null);
  function blend(model, market, wMargin, wTotal) {
    const m = model.home_margin, t = model.total, p = model.home_win;
    const h = market.spread_home, tl = market.total, kh = market.kalshi_home_win;
    const wm = wMargin || 0, wt = wTotal || 0;
    const margin = !fin(h) ? m : !fin(m) ? -h : wm * m + (1 - wm) * -h;
    const total = !fin(tl) ? t : !fin(t) ? tl : wt * t + (1 - wt) * tl;
    return { home_win: r4(fin(kh) ? kh : p), home_margin: r2(margin), total: r2(total) };
  }
  // The saved pick, or (games saved before v0.21.22) one rebuilt from the saved market prices.
  function ourPick(rec) {
    return rec.pick || blend(rec.model || {}, rec.market || {});
  }
  // lean: the team model's own numbers. v0.21.24: where our number equals the line, the spread or
  // total is graded on the side the model leaned to before blending, so every row is Hit or Miss.
  function predictions(pick, market, away, home, lean) {
    const out = [];
    const m = pick.home_margin, p = pick.home_win;
    let side = null;
    if (fin(p) && p !== 0.5) side = p > 0.5 ? "home" : "away";
    else if (fin(m) && m !== 0) side = m > 0 ? "home" : "away";
    if (side) {
      const team = side === "home" ? home : away, kh = market.kalshi_home_win;
      const price = fin(kh) ? r4(side === "home" ? kh : 1 - kh) : null;
      out.push({
        market: "winner", side, pick: team, label: team + " to win",
        model_prob: fin(p) ? r4(side === "home" ? p : 1 - p) : null,
        price, playable: price == null || price <= MAX_PRICE,
      });
    }
    const h = market.spread_home, lm = lean ? lean.home_margin : null;
    if (fin(m) && fin(h)) {
      const byLean = r2(m + h) === 0;
      const edge = byLean && fin(lm) ? lm + h : m + h;
      if (r2(edge) !== 0) {
        const s = edge > 0 ? "home" : "away", team = s === "home" ? home : away, line = s === "home" ? h : -h;
        out.push({ market: "spread", side: s, pick: team, line, spread_home: h, label: team + " " + lineText(line), model_home_margin: r2(m), lean: byLean, playable: true });
      }
    }
    const t = pick.total, tl = market.total, lt = lean ? lean.total : null;
    if (fin(t) && fin(tl)) {
      const byLean = r2(t - tl) === 0;
      const edge = byLean && fin(lt) ? lt - tl : t - tl;
      if (r2(edge) !== 0) {
        const s = edge > 0 ? "over" : "under";
        out.push({ market: "total", side: s, pick: s, line: tl, label: (s === "over" ? "Over " : "Under ") + tl, model_total: r2(t), lean: byLean, playable: true });
      }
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
  // v0.21.29: the saved sides are the ones graded; they are only worked out here when none were saved.
  function grade(rec, final) {
    return (rec.predictions || predictions(ourPick(rec), rec.market || {}, rec.away, rec.home, rec.model)).map((pr) =>
      Object.assign({}, pr, { result: final ? gradeOne(pr, final.away, final.home) : PENDING }),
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
  // Re-read both files (a game just started or ended). Keeps what we have if a read fails.
  async function reload(fetchFn) {
    const a = data, b = tracker;
    loading = null;
    await load(fetchFn);
    data = data || a;
    tracker = tracker || b;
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
    const find = (away, home) =>
      (data.games || []).find(
        (r) =>
          r.sport === sport &&
          Math.abs(Date.parse(r.kickoff) - kick) < 36 * 36e5 &&
          sideMatch(sport, r.away, r.away_name, away) &&
          sideMatch(sport, r.home, r.home_name, home),
      );
    const rec = find(g.away, g.home);
    if (rec) return rec;
    const swapped = find(g.home, g.away); // a neutral-site game ESPN lists the other way round
    return swapped ? flip(swapped) : null;
  }
  // The same record with home and away exchanged: same teams, same sides, same grades.
  function flip(r) {
    const neg = (x) => (fin(x) && x !== 0 ? -x : x), other = (x) => (fin(x) ? r4(1 - x) : x);
    const turn = (s) => (s === "home" ? "away" : s === "away" ? "home" : s);
    const nums = (m) => m && Object.assign({}, m, { home_margin: neg(m.home_margin), home_win: other(m.home_win), away_score: m.home_score, home_score: m.away_score });
    const mk = r.market || {};
    return Object.assign({}, r, {
      away: r.home, home: r.away, away_name: r.home_name, home_name: r.away_name,
      model: nums(r.model), pick: nums(r.pick),
      market: Object.assign({}, mk, { spread_home: neg(mk.spread_home), kalshi_home_win: other(mk.kalshi_home_win), home_ml: mk.away_ml, away_ml: mk.home_ml }),
      final: r.final && Object.assign({}, r.final, { away: r.final.home, home: r.final.away }),
      main: r.main && Object.assign({}, r.main, { side: turn(r.main.side) }),
      predictions: (r.predictions || grade(r, null)).map((p) =>
        Object.assign({}, p, { side: turn(p.side) }, p.market === "spread" ? { spread_home: neg(p.spread_home), model_home_margin: neg(p.model_home_margin) } : {})),
    });
  }
  // v0.21.27: the exact spread and total this game will be graded on, for the card before kickoff.
  // {spread: "NE +10.5", total: "Over 36.5"}; a side with no saved line is left out. Null if nothing is saved.
  function graded(slateSport, g) {
    const rec = saved(slateSport, g);
    if (!rec) return null;
    const out = {};
    for (const pr of grade(rec, null)) if (pr.market === "spread" || pr.market === "total") out[pr.market] = pr.label;
    return out.spread || out.total ? out : null;
  }
  // Our side of the real posted line for a game that hasn't started: {spread, total}, plus
  // even: ["spread"] for a line our number sits on with no lean either way.
  // v0.21.29: once a game is saved, the card shows only what was saved, because that is what gets
  // graded. Before that, the same rule runs on the picks file's line, else ESPN's sportsbook line.
  const posted = (x) => (fin(x) && Number.isInteger(x * 2) ? +x : null); // real lines come in whole or half points
  function lines(slateSport, g, fileLine, pick, lean) {
    const rec = saved(slateSport, g), out = {}, even = [];
    let market, sides;
    if (rec) {
      market = rec.market || {};
      sides = grade(rec, null);
    } else {
      const f = fileLine || {}, ref = (!g.cached && g.reference) || {}, p = pick || {};
      const fh = posted(f.spread_home), ft = posted(f.total);
      const h = fh != null ? fh : posted(parseLine(ref.line, g)), t = ft != null ? ft : posted(ref.total);
      market = { spread_home: h, total: t };
      // Our number was built on the file's own line; against ESPN's line the model's lean picks the side.
      const own = { home_margin: fh != null && fin(p.home_margin) ? r2(p.home_margin) : h == null ? null : -h, total: ft != null && fin(p.total) ? r2(p.total) : t };
      sides = predictions(own, market, p.away || g.away.team.abbreviation, p.home || g.home.team.abbreviation, lean ? { home_margin: r4(lean.home_margin), total: r4(lean.total) } : p);
    }
    for (const pr of sides) if (pr.market !== "winner") out[pr.market] = pr.label;
    if (fin(market.spread_home) && !out.spread) even.push("spread");
    if (fin(market.total) && !out.total) even.push("total");
    if (even.length) out.even = even;
    return out;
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
    if (pr.main) return pr.label + " at " + american(pr.ask) + " · main pick" + (fin(pr.own) ? " (we had " + Math.round(pr.own * 100) + "%)" : "");
    if (pr.market === "winner")
      return (
        pr.pick + (fin(pr.model_prob) ? " (we had " + Math.round(pr.model_prob * 100) + "% to win)" : "") +
        (fin(pr.price) ? " · Kalshi " + Math.round(pr.price * 100) + "¢ " + american(pr.price) : "") +
        (pr.playable === false ? " · worse than −150, info only" : "")
      );
    // Our number sat on the line, so the side came from the model's lean before blending.
    if (pr.lean) return pr.label + " (our lean)";
    if (pr.market === "spread") {
      const m = pr.model_home_margin, lead = m >= 0 ? rec.home : rec.away;
      return pr.label + " (we had " + (Math.abs(m) < 0.05 ? "even" : lead + " by " + Math.abs(Math.round(m * 10) / 10)) + ")";
    }
    return pr.label + " (we had " + Math.round(pr.model_total * 10) / 10 + ")";
  }
  function outcome(pr, f, rec) {
    if (!f) return "";
    const margin = f.home - f.away, tot = f.home + f.away;
    if (pr.market === "winner") return margin === 0 ? "Tie" : (margin > 0 ? rec.home : rec.away) + " won";
    if (pr.market === "spread") return margin === 0 ? "Tied" : (margin > 0 ? rec.home : rec.away) + " by " + Math.abs(margin);
    return "Final total " + tot;
  }
  // Who covered the market spread (for a "no lean" row, so the recap still says what happened).
  function covered(h, f, rec) {
    if (!f || !fin(h)) return "";
    const c = f.home - f.away + h;
    return c === 0 ? "Landed on the line" : (c > 0 ? rec.home : rec.away) + " covered";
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
    // v0.21.19: the recap of our pregame calls (moneyline, spread, total), graded once final.
    // grade() reads the saved pregame pick; the team model's own numbers are not shown.
    if (!rec) {
      if (f) el("p", "No pregame pick was saved for this game, so it can’t be graded.", wrap, "smallnote");
    } else {
      const preds = grade(rec, f);
      const done = preds.filter((p) => p.result === HIT || p.result === MISS);
      el(
        "div",
        f ? "OUR PICK · " + done.filter((p) => p.result === HIT).length + " of " + done.length + " right" + (preds.some((p) => p.result === PUSH) ? " (+ push)" : "") : "OUR PICK · pending",
        wrap,
        "sectionlabel outlooklabel",
      );
      const list = el("ul", null, wrap, "gr-list");
      const row = (kind, what, out, cls, mark) => {
        const li = el("li", null, list, "gr-row " + cls);
        el("span", kind, li, "gr-kind");
        el("span", what, li, "gr-what");
        el("span", out, li, "gr-out");
        el("b", mark, li, "gr-mark");
      };
      // Moneyline, spread, total, in that order. Where our number matched the market line there
      // is no side to grade; say so rather than leaving the row out.
      const mk = rec.market || {};
      for (const kind of ["winner", "spread", "total"]) {
        const pr = preds.find((p) => p.market === kind);
        if (pr) row({ winner: "Moneyline", spread: "Spread", total: "Total" }[kind], describe(pr, g, rec), outcome(pr, f, rec), "gr-" + pr.result, MARK[pr.result]);
        else if (kind === "spread" && fin(mk.spread_home))
          row("Spread", "No call: our numbers matched the line (" + (mk.spread_home === 0 ? "PK" : (mk.spread_home < 0 ? rec.home : rec.away) + " −" + Math.abs(mk.spread_home)) + ")", covered(mk.spread_home, f, rec), "gr-push", "—");
        else if (kind === "total" && fin(mk.total))
          row("Total", "No call: our numbers matched the total (" + mk.total + ")", f ? "Final total " + (f.away + f.home) : "", "gr-push", "—");
      }
      if (!preds.length && !fin(mk.spread_home) && !fin(mk.total)) el("li", "The saved pick had no line to compare against.", list, "smallnote");
    }
    // Published Kalshi picks for this game.
    const picks = trackedPicks(slateSport, g, rec);
    if (picks.length) {
      // v0.21.28: one short line per pick, with the tally in the heading. Every result is still listed.
      const won = picks.filter((x) => x.result === "won").length, done = won + picks.filter((x) => x.result === "lost").length;
      el("div", "KALSHI PICKS · " + (done ? won + " of " + done + " won" : "pending"), wrap, "sectionlabel outlooklabel");
      const list = el("ul", null, wrap, "gr-mini");
      for (const x of picks) {
        const r = x.result === "won" ? "hit" : x.result === "lost" ? "miss" : x.result === "void" ? "push" : "pending";
        const li = el("li", null, list, "gr-" + r);
        el("b", { won: "✓", lost: "✗", void: "–" }[x.result] || "·", li, "gr-mark").setAttribute("aria-label", MARK[x.result] || "Pending");
        el("span", x.label, li, "gr-what");
        el("span", american(x.ask), li, "gr-out");
      }
    }
    return true;
  }

  // Upcoming games: our pick (winner graded after the game; our margin and total shown). Model numbers are the card's own forecast (f);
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
    const pick = rec ? ourPick(rec) : blend(model, market);
    const preds = predictions(pick, market, away, home);
    if (!preds.length) return false;
    const r = { away, home, pick };
    el("div", "OUR PICK · graded after the game", box, "sectionlabel outlooklabel");
    const list = el("ul", null, box, "gr-list");
    for (const pr of preds) {
      const li = el("li", null, list, "gr-row gr-pending");
      el("span", { winner: "Moneyline", spread: "Spread", total: "Total" }[pr.market], li, "gr-kind");
      el("span", describe(pr, g, r), li, "gr-what");
      el("span", pr.market === "spread" ? market.spread_source || "" : pr.market === "total" ? market.total_source || "" : "", li, "gr-out");
      el("b", "", li, "gr-mark");
    }
    return true;
  }

  const api = { pregame, load, reload, setData, saved, flip, graded, lines, local, blend, ourPick, predictions, gradeOne, grade, trackedPicks, panel, parseLine, finalScore };
  root.JLResults = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
