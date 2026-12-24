"use strict";
// v0.21.10 Pick tracker page (v0.21.11: closing-line value and a daily recap; v0.21.13: skill-or-luck check). Reads model/tracker_results.json (bash refresh_tracker.command,
// or any picks refresh through refresh_all). No maths beyond formatting: the file has the totals.
(function () {
  const X = () => window.JLExtras;
  const CAT = { best_pick: "Best Picks", model_pick: "Model picks", best_play: "Best plays", parlay: "Parlays" };
  const SPORT = { nfl: "NFL", nba: "NBA", cfb: "College football", cdl: "CDL", laliga: "La Liga", epl: "Premier League", mixed: "Today’s parlay" };
  const pct = (x, d = 0) => (x == null ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");
  const usd = (x) => (x == null ? "—" : (x < 0 ? "−$" : x > 0 ? "+$" : "$") + Math.abs(x).toFixed(2));
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function stat(box, big, label, cls) {
    const s = el("div", null, box, "dp-stat" + (cls ? " " + cls : ""));
    el("b", big, s);
    el("span", label, s);
  }
  function record(t) {
    return t.won + "–" + t.lost + (t.void ? "–" + t.void : "");
  }
  function table(parent, heads, rows) {
    const wrap = el("div", null, parent, "picks-wrap");
    const t = el("table", null, wrap, "picks-table jl-tracker-table");
    const hr = el("tr", null, el("thead", null, t));
    for (const [h, c] of heads) el("th", h, hr, c || "");
    const b = el("tbody", null, t);
    for (const r of rows) {
      const tr = el("tr", null, b);
      r.forEach((v, i) => {
        const td = el("td", null, tr, heads[i][1] || "");
        if (v instanceof Node) td.appendChild(v);
        else td.textContent = v == null ? "—" : String(v);
      });
    }
    return t;
  }
  function profitSpan(v) {
    const s = document.createElement("span");
    s.textContent = usd(v);
    s.className = v > 0 ? "dp-pos" : v < 0 ? "dp-neg" : "";
    return s;
  }
  function result(e) {
    const s = document.createElement("span");
    s.textContent = { won: "Won", lost: "Lost", void: "Void", pending: "Pending" }[e.result] || e.result;
    s.className = "jl-res jl-res-" + e.result;
    return s;
  }
  function summaryRows(t, label) {
    return [label, t.picks, record(t), t.pending, pct(t.win_rate), pct(t.expected_win_rate), profitSpan(t.flat_profit), pct(t.flat_roi, 1), profitSpan(t.kelly_profit)];
  }
  // v0.21.11 closing-line value: close = Kalshi's price for the same side in the last minute before the start.
  const signedCents = (x) => {
    if (x == null) return "—";
    const c = Math.round(x * 100);
    return (c > 0 ? "+" : c < 0 ? "−" : "") + Math.abs(c) + "¢";
  };
  function clvSpan(e) {
    const s = document.createElement("span");
    if (e.clv == null) {
      const parlay = e.category === "parlay" || Array.isArray(e.legs);
      s.textContent = parlay ? "—" : e.close_source === "unavailable" ? "n/a" : "at start";
      s.className = "muted";
      if (e.close_source === "unavailable") s.title = "Kalshi had no price history for the minutes before the start.";
      else if (parlay) s.title = "Parlays are graded as one bet; closing-line value is tracked on single picks.";
      else s.title = "The closing price is filled in on the first refresh after the game starts.";
      return s;
    }
    s.textContent = cents(e.ask) + " → " + cents(e.close_price) + " (" + signedCents(e.clv) + ")";
    s.className = e.beat_close === "beat" ? "dp-pos" : e.beat_close === "worse" ? "dp-neg" : "";
    s.title =
      "Took " + cents(e.ask) + ", closed " + cents(e.close_price) + (e.close_at ? " at " + new Date(e.close_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "") + ". " +
      (e.beat_close === "beat" ? "Beat the close: the market moved toward this pick." : e.beat_close === "worse" ? "Worse than the close: the market moved away from this pick." : "Even with the close.") +
      (e.close_source === "last_refresh" ? " (Close from the site's last pregame price check; Kalshi had no minute-level history.)" : "");
    return s;
  }
  // Averages move by fractions of a cent, so they get two decimals.
  const avgCents = (x) => (x == null ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(2) + "¢");
  function clvRate(t) {
    return t && t.clv_picks ? pct(t.beat_close_rate) + " of " + t.clv_picks : "—";
  }
  function resultWord(r) {
    return { won: "Hit", lost: "Miss", void: "Void", pending: "Pending" }[r] || r;
  }
  function recapSection(root, rc) {
    const h = el("div", null, root, "picks-head");
    const dt = new Date(rc.date + "T12:00:00");
    const day = dt.toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" });
    el("h2", (rc.is_yesterday ? "Yesterday's recap" : "Latest recap") + " · " + day, h);
    const o = rc.overall || {};
    el("span", record(o) + (o.pending ? ", " + o.pending + " open" : "") + " · " + usd(o.flat_profit) + " at $1 per pick", h);
    if (!rc.is_yesterday) el("p", "No picks were recorded for yesterday. This is the most recent earlier day with picks.", root, "picks-note");
    for (const [sp, r] of Object.entries(rc.by_sport || {})) {
      const t = r.singles;
      const sh = el("div", null, root, "jl-recap-head");
      el("h3", SPORT[sp] || sp.toUpperCase(), sh);
      el(
        "p",
        record(t) + " on single picks" + (t.pending ? " (" + t.pending + " still open)" : "") + ", " + usd(t.flat_profit) + " at $1 per pick" +
          (t.clv_picks ? ". Beat the closing price on " + t.beat_close + " of " + t.clv_picks + " (average " + avgCents(t.avg_clv) + ")" : "") +
          (r.parlays ? ". Parlays " + record(r.parlays) + ", " + usd(r.parlays.flat_profit) : "") + ".",
        root,
        "picks-note",
      );
      const rows = r.picks.map((e) => {
        const pick = document.createElement("div");
        el("strong", e.label, pick);
        el("small", (e.side === "yes" ? "YES" : "NO") + " · " + (e.game || "") + " · " + e.categories.map((c) => (CAT[c] || c).replace(/s$/, "")).join(" + "), pick);
        const res = result(e);
        res.textContent = resultWord(e.result);
        return [pick, cents(e.cost), pct(e.model_prob), res, e.profit == null ? "—" : profitSpan(e.profit), clvSpan(e)];
      });
      for (const e of r.parlay_picks || []) {
        const pick = document.createElement("div");
        el("strong", e.label, pick);
        el("small", (e.legs || []).map((x) => x.label + " (" + resultWord(x.result).toLowerCase() + ")").join(" · "), pick);
        if (e.versions > 1) el("small", "First version shown. The card was re-picked " + (e.versions - 1) + " more time" + (e.versions > 2 ? "s" : "") + " that day as prices moved; only this one counts.", pick);
        const res = result(e);
        res.textContent = resultWord(e.result);
        rows.push([pick, cents(e.cost), pct(e.model_prob), res, e.profit == null ? "—" : profitSpan(e.profit), clvSpan(e)]);
      }
      table(root, [["Pick", ""], ["Price", "num"], ["Model", "num"], ["Result", ""], ["$1 profit", "num"], ["Took → close (CLV)", "num"]], rows);
    }
  }
  function clvSection(root, s) {
    const h = el("div", null, root, "picks-head");
    el("h2", "Beat the closing line?", h);
    el("span", "Single picks, by sport", h);
    const rows = [];
    const add = (label, t) => t && rows.push([label, t.clv_picks || 0, t.beat_close ?? "—", t.even_close ?? "—", t.worse_close ?? "—", clvRate(t), avgCents(t.avg_clv)]);
    for (const [sp, cats] of Object.entries(s.by_sport || {})) {
      for (const c of ["best_pick", "model_pick", "best_play"]) if (cats[c]) add((SPORT[sp] || sp.toUpperCase()) + " · " + CAT[c], cats[c]);
    }
    add("All sports · every single pick", s.overall);
    table(root, [["", ""], ["Closed", "num"], ["Beat", "num"], ["Even", "num"], ["Worse", "num"], ["Beat rate", "num"], ["Avg CLV", "num"]], rows);
    el(
      "p",
      "Took = Kalshi's price when the pick was recorded, before the fee (the Price column includes the fee). Closing-line value (CLV) compares the price the site took with Kalshi's price for the same side in the last minute before the game. If the market keeps moving toward our picks before the start (beat rate well above 50%, average CLV above 0¢), that is the earliest honest sign the picks have an edge, long before the win rate means anything. Beating the close by 1–2¢ on average is good; a negative average says the market knows something the model doesn't.",
      root,
      "picks-note",
    );
  }
  // v0.21.13 luck check: is the record more than luck yet? One-sided t-test; t ≥ 2.33 is about a 1-in-100 chance of luck.
  const VERDICT = {
    confirmed: ["Real so far", "jl-luck-good", "t is past 2.33: luck alone would do this about 1 time in 100."],
    losing: ["Losing for real", "jl-luck-bad", "t is below −2.33: this is very unlikely to be bad luck."],
    not_yet: ["Could be luck", "", "Ahead so far, but not by enough to rule out luck."],
    no_edge: ["No edge yet", "", "At or below break-even so far."],
    too_few: ["Too few", "muted", "Needs at least 2 results."],
  };
  function verdictSpan(l) {
    const s = document.createElement("span");
    const v = VERDICT[(l && l.verdict) || "too_few"];
    s.textContent = v[0];
    s.className = v[1];
    s.title = v[2];
    return s;
  }
  const tNum = (l) => (l && l.t != null ? (l.t >= 0 ? "+" : "−") + Math.abs(l.t).toFixed(2) : "—");
  const count = (x) => (x == null ? "—" : x.toLocaleString());
  function neededText(l) {
    if (!l || l.verdict === "too_few") return "—";
    if (l.verdict === "confirmed") return "done";
    if (l.mean == null || l.mean <= 0) return "never at this rate";
    return "about " + count(l.needed);
  }
  function luckSection(root, s) {
    const h = el("div", null, root, "picks-head");
    el("h2", "Skill or luck?", h);
    el("span", "One-sided t-test, 2.33 to count", h);
    const rows = [];
    const add = (label, t, what) => {
      const l = t && t.luck && t.luck[what];
      if (!l) return;
      const avg = what === "clv" ? avgCents(l.mean) : l.mean == null ? "—" : (l.mean >= 0 ? "+" : "−") + Math.abs(l.mean * 100).toFixed(1) + "%";
      rows.push([label, l.n, avg, tNum(l), verdictSpan(l), neededText(l), l.needed_at_ref == null ? "—" : "about " + count(l.needed_at_ref)]);
    };
    add("Profit · every single pick", s.overall, "profit");
    for (const [sp, cats] of Object.entries(s.by_sport || {})) for (const c of ["best_pick", "model_pick"]) if (cats[c]) add("Profit · " + (SPORT[sp] || sp.toUpperCase()) + " " + CAT[c].toLowerCase(), cats[c], "profit");
    if (s.parlays && s.parlays.settled) add("Profit · parlays", s.parlays, "profit");
    add("Closing price · every single pick", s.overall, "clv");
    table(root, [["", ""], ["Picks", "num"], ["Average", "num"], ["t", "num"], ["Verdict", ""], ["Picks to confirm this average", "num"], ["Picks to confirm a 2% (2¢) edge", "num"]], rows);
    el(
      "p",
      "Average = profit per $1 after fees, or the average move of Kalshi's price toward our picks before the start. t = average ÷ (spread of results ÷ √picks). A run of good days proves very little: luck alone pushes t past 2.33 only about 1 time in 100, and until then the record could be noise. Picks to confirm = (2.33 × spread ÷ average)², the sample this average would need. Small edges need thousands of picks, which is why the closing-price row matters: prices move much less than results, so it can show an edge far sooner.",
      root,
      "picks-note",
    );
  }
  // v0.21.36 NBA opening prices: a paper test (model/nba_open_paper.py). Not real bets, and not in the record above.
  function openSection(root, d) {
    if (!d || !d.summary) return;
    const s = d.summary, r = d.rule;
    const signed = (x) => (x == null ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + "¢");
    const h = el("div", null, root, "picks-head");
    el("h2", "NBA opening prices (paper test)", h);
    el("span", s.picks + " picks from " + s.games + " games", h);
    el("p", "Can we get a better price by picking when Kalshi first opens an NBA game, about 4 days early? No money is bet, and these don't count in the record above. A pick is made when our chance beats the price plus fee by more than " + Math.round(r.min_edge * 100) + "¢.", root, "picks-note");
    const verdict = s.verdict === "passed" ? "Passed: on average the price moved our way by more than the fee." : s.verdict === "failed" ? "Failed: on average we paid more than the later price." : "Decided after " + s.judge_after + " picks (" + s.priced + " so far).";
    el("p", verdict + (s.avg_gain == null ? "" : " Average gain " + signed(s.avg_gain) + (s.gain_low == null ? "" : ", likely between " + signed(s.gain_low) + " and " + signed(s.gain_high)) + ". Picks are " + record(s) + ", " + usd(s.profit) + " at $1 each.") + (s.typical_offered == null ? "" : " Kalshi typically had " + Math.round(s.typical_offered) + " contracts for sale at our price."), root, "picks-note");
    const rows = d.ledger.filter((e) => e.pick).sort((a, b) => (a.starts < b.starts ? 1 : -1)).slice(0, 30).map((e) => {
      const pick = document.createElement("div");
      const a = el("a", e.pick.label, pick, "dp-link");
      a.href = e.pick.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      el("small", e.game + " · picked " + Math.round(e.hours_before) + " hours early", pick);
      const g = document.createElement("span");
      g.textContent = e.gain == null ? (e.later_missing ? "n/a" : "at tip-off") : signed(e.gain);
      g.className = e.gain == null ? "muted" : e.gain > 0 ? "dp-pos" : e.gain < 0 ? "dp-neg" : "";
      return [e.date, pick, cents(e.pick.cost), pct(e.pick.chance), e.pick.offered == null ? "—" : Math.round(e.pick.offered), cents(e.later_price), g, result(e)];
    });
    if (rows.length) table(root, [["Date", ""], ["Pick", ""], ["Cost", "num"], ["Our chance", "num"], ["For sale", "num"], ["Later price", "num"], ["Gain", "num"], ["Result", ""]], rows);
    else el("p", "No picks yet. The first ones appear when Kalshi opens new games.", root, "picks-note");
    if (rows.length) el("p", "Cost includes Kalshi's fee. Later price = the middle of Kalshi's bid and ask 1 hour before tip-off. Gain = later price minus cost." + (s.picks > 30 ? " Latest 30 picks shown." : ""), root, "picks-note");
  }
  // v0.21.42 NBA player bets 8 hours early: a paper test (model/nba_early_paper.py). Not real bets, and not in the record above.
  function earlySection(root, d) {
    if (!d || !d.summary) return;
    const s = d.summary, C = Object.fromEntries(d.columns.map((k, i) => [k, i]));
    const STAT = { pts: "points", reb: "rebounds", ast: "assists", fg3m: "threes", pra: "points + rebounds + assists" };
    const signedPct = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + "%";
    const h = el("div", null, root, "picks-head");
    el("h2", "NBA player bets, 8 hours early (paper test)", h);
    el("span", s.picks + " picks from " + s.games + " games", h);
    el("p", "Our player model doesn't beat Kalshi near tip-off. On past games it made a small profit 8 hours early, which could have been luck, so this checks it on new games. No money is bet, and these don't count in the record above.", root, "picks-note");
    const verdict = s.verdict === "passed" ? "Passed: it made money after fees, by more than luck would explain." : s.verdict === "failed" ? "Failed: the profit isn't clearly above zero after fees." : "Decided after " + s.judge_games + " games (" + s.games + " so far).";
    el("p", verdict + (s.ret == null ? "" : " Return after fees so far: " + signedPct(s.ret) + (s.ret_low == null ? "" : ", likely between " + signedPct(s.ret_low) + " and " + signedPct(s.ret_high)) + " on " + s.graded + " graded picks (" + record(s) + ")."), root, "picks-note");
    const rows = d.ledger.flatMap((e) => e.picks.map((p) => ({ e, p }))).reverse().slice(0, 20).map(({ e, p }) => {
      const pick = document.createElement("div"), n = p[C.line] + 0.5, pay = p[C.payout];
      el("div", p[C.player] + (p[C.side] === "yes" ? ": " + n + "+ " : ": under " + n + " ") + STAT[p[C.stat]], pick);
      el("small", e.game, pick);
      return [e.date, pick, cents(p[C.cost]), pct(p[C.chance]), cents(p[C.later]), pay == null ? "Open" : pay === 1 ? "Won" : pay === 0 ? "Lost" : "Void"];
    });
    if (rows.length) table(root, [["Date", ""], ["Pick", ""], ["Cost", "num"], ["Our chance", "num"], ["At tip-off", "num"], ["Result", ""]], rows);
    else el("p", "No picks yet. The first ones appear 8 hours before the next games.", root, "picks-note");
    if (rows.length) el("p", "Cost includes Kalshi's fee. At tip-off = the middle of Kalshi's bid and ask when the game starts. Void = the player didn't play and Kalshi settled at a fair price." + (s.picks > 20 ? " Latest 20 picks shown." : ""), root, "picks-note");
  }
  const SUMHEAD = [["", ""], ["Picks", "num"], ["W–L", "num"], ["Open", "num"], ["Win rate", "num"], ["Model said", "num"], ["$1 per pick", "num"], ["ROI", "num"], ["Suggested stakes", "num"]];

  function render(root, d, open, early) {
    root.replaceChildren();
    if (!d) {
      el("div", "The pick tracker is not available right now. Check back soon.", root, "dp-banner dp-stale");
      return;
    }
    const s = d.summary,
      o = s.overall;
    el(
      "div",
      "Updated " + new Date(d.generated_at).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + ". " + d.ledger.length + " picks recorded since " + (d.ledger[0] ? d.ledger[0].date : "—") + "." +
        (s.parlay_repeats ? " " + s.parlay_repeats + " of them are later re-picks of a parlay card, kept for the record but not counted: each card counts once a day, its first version." : "") +
        (s.saved_late ? " " + s.saved_late + " more were saved after their games had started, on the tracker’s first night, so they don’t count either." : "") +
        (d.notes && d.notes.length ? " " + d.notes.join(" ") : ""),
      root,
      "dp-banner" + (d.notes && d.notes.length ? " dp-stale" : ""),
    );
    const top = el("div", null, root, "dp-sum");
    stat(top, record(o), "Single picks won–lost", "dp-big");
    stat(top, pct(o.win_rate), "Win rate (model expected " + pct(o.expected_win_rate) + ")");
    stat(top, usd(o.flat_profit), "Profit at $1 per pick (" + pct(o.flat_roi, 1) + " ROI)");
    stat(top, usd(o.kelly_profit), "Profit at suggested stakes, $100 bankroll");
    if (s.parlays && s.parlays.picks) stat(top, record(s.parlays), "Parlays won–lost (" + usd(s.parlays.flat_profit) + " at $1)");
    const lp = o.luck && o.luck.profit;
    if (lp && lp.verdict !== "too_few") stat(top, VERDICT[lp.verdict][0], "Skill or luck? (t = " + tNum(lp) + "; 2.33 to count)");
    if (o.clv_picks) stat(top, pct(o.beat_close_rate), "Beat the closing price (" + o.beat_close + " of " + o.clv_picks + ", avg " + avgCents(o.avg_clv) + ")");
    if (o.settled < 100)
      el("p", "Small sample: " + o.settled + " settled single picks. Win rates swing a lot until there are a few hundred; judge the model on ROI against the model's own expected win rate, not on one weekend.", root, "picks-note dp-warn");

    if (d.recap) recapSection(root, d.recap);

    const h1 = el("div", null, root, "picks-head");
    el("h2", "By sport", h1);
    el("span", "A pick in two lists counts in each list", h1);
    const rows = [];
    for (const [sp, cats] of Object.entries(s.by_sport || {})) for (const [c, t] of Object.entries(cats)) rows.push(summaryRows(t, (SPORT[sp] || sp.toUpperCase()) + " · " + (CAT[c] || c)));
    if (Object.keys(s.by_sport || {}).length > 1) for (const [c, t] of Object.entries(s.by_category || {})) rows.push(summaryRows(t, "All sports · " + (CAT[c] || c)));
    table(root, SUMHEAD, rows);
    el("p", "Model said = the average model chance of the settled picks; if the win rate keeps landing below it, the model is overconfident. $1 per pick = profit if you spent $1 on every pick at the shown price plus Kalshi's fee. Suggested stakes = the site's stake rule on a fixed $100 bankroll.", root, "picks-note");

    clvSection(root, s);
    luckSection(root, s);

    const moves = (d.line_moves || []).filter((m) => m.direction);
    const h2 = el("div", null, root, "picks-head");
    el("h2", "Line movement on open picks", h2);
    el("span", (d.line_moves || []).length + " open contracts checked", h2);
    if (!moves.length) el("p", "No open pick has moved 3¢ or more on Kalshi.", root, "picks-note");
    else
      table(
        root,
        [["Pick", ""], ["Game", ""], ["Then", "num"], ["Now", "num"], ["Move", ""], ["Model", "num"]],
        moves.map((m) => {
          const t = X().moveText(m);
          const sp = document.createElement("span");
          sp.textContent = t.short;
          sp.className = t.cls;
          sp.title = t.long;
          return [m.label, m.game, cents(m.since === "pick" ? m.price_first : m.price_24h), cents(m.price_now), sp, pct(m.model_prob)];
        }),
      );

    openSection(root, open);
    earlySection(root, early);

    const h3 = el("div", null, root, "picks-head");
    el("h2", "Day by day", h3);
    table(
      root,
      [["Date", ""], ["Picks", "num"], ["W–L", "num"], ["Open", "num"], ["$1 per pick", "num"]],
      (s.by_day || []).map((x) => [x.date, x.picks, record(x), x.pending, x.settled ? profitSpan(x.flat_profit) : "—"]),
    );

    const h4 = el("div", null, root, "picks-head");
    el("h2", "Every pick", h4);
    el("span", "Newest first", h4);
    const filt = el("div", null, root, "jl-filter");
    const sel = el("select", null, filt);
    sel.setAttribute("aria-label", "Filter picks");
    for (const [v, l] of [["", "All picks"], ["best_pick", "Best Picks"], ["model_pick", "Model picks"], ["best_play", "Best plays"], ["parlay", "Parlays"], ["pending", "Open only"], ["all", "Everything, with the ones not counted"]]) {
      const op = el("option", l, sel);
      op.value = v;
    }
    const slot = el("div", null, root);
    const draw = () => {
      slot.replaceChildren();
      const list = d.ledger
        .filter((e) => sel.value === "all" || !(e.repeat_of || e.late))
        .filter((e) => !sel.value || sel.value === "all" || (sel.value === "pending" ? e.result === "pending" : e.category === sel.value))
        .slice()
        .reverse();
      table(
        slot,
        [["Date", ""], ["Type", ""], ["Pick", ""], ["Price", "num"], ["Model", "num"], ["Result", ""], ["$1 profit", "num"], ["Took → close (CLV)", "num"]],
        list.map((e) => {
          const pick = document.createElement("div");
          if (e.url) {
            const a = el("a", e.label, pick, "dp-link");
            a.href = e.url;
            a.target = "_blank";
            a.rel = "noopener noreferrer";
          } else el("strong", e.label, pick);
          el("small", e.category === "parlay" ? e.legs.map((x) => x.label + (x.result !== "pending" ? " (" + x.result + ")" : "")).join(" · ") : (e.side === "yes" ? "YES" : "NO") + " · " + (e.game || ""), pick);
          return [
            e.date,
            (SPORT[e.sport] || e.sport) + " " + (CAT[e.category] || e.category).replace(/s$/, "").toLowerCase() + (e.repeat_of ? " (re-pick, not counted)" : e.late ? " (saved late, not counted)" : ""),
            pick,
            cents(e.cost),
            pct(e.model_prob),
            result(e),
            e.result === "pending" ? "—" : profitSpan(e.payout / e.cost - 1),
            clvSpan(e),
          ];
        }),
      );
    };
    sel.onchange = draw;
    draw();

    const h5 = el("div", null, root, "picks-head");
    el("h2", "Stake sizing", h5);
    X().bankrollNote(root);
    el(
      "p",
      "The stake rule: Kelly says to bet (model chance − cost) ÷ (1 − cost) of your bankroll, where cost is the Kalshi price plus fee. The site suggests a quarter of that, never more than 2% on one pick, and 1/8 Kelly capped at 0.5% on a parlay. Since Dec 18, single picks on the same game also share one 2% cap: they win or lose together, so they count as one bet. A pick added later only gets the room its game has left. Quarter Kelly gives up a little growth to cut swings a lot, which matters because the model's edges are small and uncertain.",
      root,
      "picks-note",
    );
    el("p", d.rules, root, "picks-note");
  }

  document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("tracker");
    el("p", "Loading the pick record…", root, "picks-note");
    const optional = (f) => fetch("model/" + f, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    Promise.all([X().tracker(), optional("nba_open_results.json"), optional("nba_early_results.json")]).then(([d, o, e]) => render(root, d, o, e));
  });
})();
