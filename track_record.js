"use strict";
// v0.21.41 Performance page. Shows model/performance_results.json (built by model/performance.py on every
// refresh) and does no maths of its own. Live results, paper tests and past-game tests stay in separate parts.
(function () {
  const SPORT = { all: "All sports", nfl: "NFL", nba: "NBA", cfb: "College football", cdl: "CDL", epl: "Premier League", laliga: "La Liga", mixed: "Today’s parlay" };
  const PAGE_SPORT = { NFL: "nfl", NBA: "nba", NCAAF: "cfb" };
  const FEW = "Grey numbers rest on fewer than 30 results, too few to judge.";
  const sign = (x) => (x > 0 ? "+" : x < 0 ? "−" : "");
  const fixed = (x, d, unit) => (x == null ? "—" : (+Math.abs(x).toFixed(d) ? sign(x) : "") + Math.abs(x).toFixed(d) + unit);
  const units = (x) => fixed(x, 2, " u");
  const cents = (x) => fixed(x == null ? null : x * 100, 2, "¢");
  const roi = (x) => fixed(x == null ? null : x * 100, 1, "%");
  const pct = (x, d = 0) => (x == null ? "—" : (x * 100).toFixed(d) + "%");
  const num = (x, d) => (x == null ? "—" : x.toFixed(d));
  const record = (c) => (c.graded ? c.won + "–" + c.lost + (c.push ? "–" + c.push : "") : "—");
  const range = (c) => (c.low == null ? "—" : Math.round(c.low * 100) + "–" + pct(c.high));
  const noon = (d) => new Date(d + "T12:00:00");
  const day = (d) => noon(d).toLocaleDateString([], { month: "short", day: "numeric" });
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function money(x, text, few) {
    return { text, cls: x == null ? "" : few ? "tr-few" : x > 0 ? "tr-up" : x < 0 ? "tr-down" : "" };
  }
  // rows: {cells, now} or a list of cells; a cell is text or {text, cls, small}.
  function table(parent, heads, rows) {
    const t = el("table", null, el("div", null, parent, "tr-scroll"));
    const hr = el("tr", null, el("thead", null, t));
    for (const h of heads) el("th", h, hr).scope = "col";
    const body = el("tbody", null, t);
    for (const r of rows) {
      const tr = el("tr", null, body, r.now ? "tr-now" : "");
      for (const c of r.cells || r) {
        const o = c && typeof c === "object" ? c : { text: c };
        const td = el("td", null, tr);
        el("span", String(o.text ?? "—"), td, o.cls || "");
        if (o.small) el("small", o.small, td);
      }
    }
    return t;
  }
  function panel(parent, title, note) {
    const p = el("section", null, parent, "tr-panel");
    el("h3", title, p);
    if (note) el("p", note, p, "tr-lead");
    return p;
  }
  function tile(parent, label, big, small, cls) {
    const t = el("div", null, parent, "tr-tile");
    el("span", label, t);
    el("strong", big, t, cls);
    if (small) el("span", small, t);
  }
  const results = (c, clv) => [
    c.graded,
    record(c),
    c.graded ? money(c.units, units(c.units), c.few) : "—",
    c.graded ? money(c.roi, roi(c.roi), c.few) : "—",
    clv ? { text: cents(clv.avg), cls: clv.few ? "tr-few" : "" } : "—",
  ];
  const RESULT_HEADS = ["Graded", "Won–lost", "Units", "Return", "Closing value"];

  // Running total of units, one point per day with graded picks.
  function chart(parent, days) {
    const box = el("div", null, parent, "tr-chart");
    const W = Math.max(300, Math.min(1100, box.clientWidth || 700)), H = 200, L = 44, R = 70, TOP = 14, B = 26;
    const vals = days.map((d) => d.total).concat(0);
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => (Math.max(...vals) - Math.min(...vals)) / s <= 4) || 1000;
    const lo = Math.floor(Math.min(...vals) / step) * step, hi = Math.max(lo + step, Math.ceil(Math.max(...vals) / step) * step);
    const t0 = +noon(days[0].date), t1 = +noon(days[days.length - 1].date);
    const x = (d) => L + ((+noon(d.date) - t0) / (t1 - t0)) * (W - L - R);
    const y = (v) => TOP + ((hi - v) / (hi - lo)) * (H - TOP - B);
    const NS = "http://www.w3.org/2000/svg";
    const add = (tag, attrs, cls, txt) => {
      const n = document.createElementNS(NS, tag);
      for (const k in attrs) n.setAttribute(k, attrs[k]);
      if (cls) n.setAttribute("class", cls);
      if (txt != null) n.textContent = txt;
      svg.appendChild(n);
      return n;
    };
    const svg = document.createElementNS(NS, "svg");
    const last = days[days.length - 1];
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("tabindex", "0");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Running total of units from " + day(days[0].date) + " to " + day(last.date) + ", ending at " + units(last.total) + ". The table below has every day.");
    box.appendChild(svg);
    for (let v = lo; v <= hi + 1e-9; v += step) {
      add("line", { x1: L, x2: W - R, y1: y(v), y2: y(v) }, "tr-grid");
      add("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, "", sign(v) + Math.abs(v));
    }
    add("text", { x: L, y: H - 6 }, "", day(days[0].date));
    add("text", { x: W - R, y: H - 6, "text-anchor": "end" }, "", day(last.date));
    add("path", { d: days.map((d, i) => (i ? "L" : "M") + x(d).toFixed(1) + " " + y(d.total).toFixed(1)).join("") }, "tr-line");
    add("text", { x: x(last) + 10, y: y(last.total) + 4 }, "tr-end", units(last.total));
    const cross = add("line", { y1: TOP, y2: H - B }, "tr-cross");
    const dot = add("circle", { r: 5 }, "tr-dot");
    const tip = el("div", null, box, "tr-tip");
    let at = days.length - 1;
    const show = (i, on) => {
      at = i;
      const d = days[i];
      cross.style.display = tip.style.display = on ? "" : "none";
      for (const k of ["x1", "x2"]) cross.setAttribute(k, x(d));
      dot.setAttribute("cx", x(d));
      dot.setAttribute("cy", y(d.total));
      if (!on) return;
      tip.replaceChildren();
      el("b", units(d.total), tip);
      el("span", day(d.date) + ": " + units(d.units) + " on the day, " + d.won + "–" + d.lost + (d.push ? "–" + d.push : ""), tip);
      const scale = box.clientWidth / W;
      tip.style.left = Math.max(0, Math.min(box.clientWidth - tip.offsetWidth, x(d) * scale + (x(d) > W / 2 ? -tip.offsetWidth - 12 : 12))) + "px";
    };
    const hide = () => show(days.length - 1, false);
    svg.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
      show(days.reduce((b, d, i) => (Math.abs(x(d) - px) < Math.abs(x(days[b]) - px) ? i : b), 0), true);
    });
    svg.addEventListener("pointerleave", hide);
    svg.addEventListener("focus", () => show(at, true));
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (e) => {
      const to = { ArrowLeft: at - 1, ArrowRight: at + 1 }[e.key];
      if (to == null) return;
      e.preventDefault();
      show(Math.max(0, Math.min(days.length - 1, to)), true);
    });
    hide();
  }
  function more(parent, label) {
    const d = el("details", null, parent, "tr-more");
    el("summary", label, d);
    return d;
  }

  function live(root, d, state, redraw) {
    const span = d.spans.find((s) => s.key === state.span) || d.spans[d.spans.length - 1];
    const sport = d.views[state.sport] ? state.sport : "all";
    const v = d.views[sport][span.key], s = v.singles;
    el("h2", "Recorded picks", root, "tr-kind");
    el("p", "Picks the site showed, saved before the game and graded by Kalshi’s own results. Each pick counts as 1 unit, after Kalshi’s fee.", root, "tr-lead");
    const bar = el("div", null, root, "tr-filters");
    const chips = (name, items, now, set) => {
      const g = el("div", null, bar, "tr-group");
      g.setAttribute("role", "group");
      g.setAttribute("aria-label", name);
      for (const [k, label] of items) {
        const b = el("button", label, g, "tr-chip");
        b.type = "button";
        b.dataset.key = k;
        b.setAttribute("aria-pressed", String(k === now));
        b.onclick = () => { set(k); redraw(name, k); };
      }
    };
    chips("Time span", d.spans.map((x) => [x.key, x.label]), span.key, (k) => (state.span = k));
    chips("Sport", ["all", ...d.sports].map((x) => [x, SPORT[x] || x.toUpperCase()]), sport, (k) => (state.sport = k));
    if (span.note) el("p", span.note, root, "tr-lead");

    const tiles = el("div", null, root, "tr-tiles");
    tile(tiles, s.push ? "Won–lost–push" : "Won–lost", record(s), s.graded + " single picks graded" + (s.pending ? ", " + s.pending + " open" : ""));
    tile(tiles, "Units", s.graded ? units(s.units) : "—", "Parlays " + (v.parlays.graded ? units(v.parlays.units) + " (" + record(v.parlays) + ")" : "none graded"), s.graded ? money(s.units, "", s.few).cls : "");
    tile(tiles, "Return", s.graded ? roi(s.roi) : "—", s.few ? "Too few picks to judge" : "Per unit, after fees", s.graded ? money(s.roi, "", s.few).cls : "");
    tile(tiles, "Closing line value", cents(v.clv.avg), v.clv.few ? v.clv.note : "Beat the closing price on " + v.clv.beat + " of " + v.clv.picks, v.clv.few ? "tr-few" : "");

    const c = panel(root, "Units over time");
    if (v.days.length < 2) el("p", "The chart needs at least two days of graded picks.", c, "tr-lead");
    else {
      chart(c, v.days);
      table(more(c, "Every day"), ["Day", "Won–lost", "Units", "Running total"], v.days.slice().reverse().map((x) => [day(x.date), x.won + "–" + x.lost + (x.push ? "–" + x.push : ""), units(x.units), units(x.total)]));
    }
    const two = el("div", null, root, "tr-pair");
    const bySport = panel(two, "By sport");
    table(bySport, ["Single picks", ...RESULT_HEADS], ["all", ...d.sports].filter((x) => d.views[x][span.key].singles.picks).map((x) => {
      const w = d.views[x][span.key];
      return { now: x === sport && x !== "all", cells: [SPORT[x] || x.toUpperCase(), ...results(w.singles, w.clv)] };
    }));
    const byType = panel(two, "By bet type");
    table(byType, [SPORT[sport] || sport, ...RESULT_HEADS], v.markets.map((m) => [m.name, ...results(m, m.clv)]).concat([["Parlays", ...results(v.parlays, null)]]));
    for (const p of [bySport, byType]) el("p", FEW, p, "tr-note");
    el("p", "Closing value is how far Kalshi’s price moved our way between the pick and the start. Above zero means we got a better price than the market’s last one.", bySport, "tr-note");

    const conf = panel(root, "By confidence", "When we said a pick had this chance, how often did it win?");
    table(conf, ["Chance we gave", "Graded", "We expected", "It won", "Likely true rate", "Return"], v.ranges.map((r) => [r.name, r.graded, pct(r.expected), { text: pct(r.win_rate), cls: r.few ? "tr-few" : "" }, range(r), r.graded ? money(r.roi, roi(r.roi), r.few) : "—"]));
    el("p", "Likely true rate is the 95% range these results leave open. " + FEW, conf, "tr-note");

    const calls = panel(root, "Best Picks, Leans and Passes", "Every game’s call, saved before the start at the price then. A Pass is graded only to see if passing was right. It isn’t in the record above.");
    if (!d.calls_since) el("p", "Recording starts with the next refresh. Earlier calls aren’t filled in.", calls, "tr-lead");
    else {
      table(calls, ["Call", "Made", "Graded", "Won–lost", "Won", "Units", "Return"], v.calls.map((x) => [x.name, x.made, x.graded, record(x), { text: pct(x.win_rate), cls: x.few ? "tr-few" : "" }, x.graded ? money(x.units, units(x.units), x.few) : "—", x.graded ? money(x.roi, roi(x.roi), x.few) : "—"]));
      el("p", "Recorded since " + day(d.calls_since) + ". If a call changes before the start, the first Best Pick counts, or else the first Lean.", calls, "tr-note");
    }

    const b = v.benchmarks;
    const vs = panel(root, "Our model against the market", "Every NFL, NBA and college football game we saved before the start, whether we picked it or not. All rows use the same games.");
    if (b.note) el("p", b.note, vs, "tr-lead");
    else {
      table(vs, [b.n + " games", "Right winner", "Brier score", "Log loss", "Average margin miss"], b.rows.map((r) => [r.name, pct(r.right, 1), num(r.brier, 3), num(r.log_loss, 3), r.margin == null ? "—" : r.margin.toFixed(2) + " pts"]));
      el("p", "Brier score and log loss measure how close the chances were to what happened. Lower is better." + (v.on_picks.note ? "" : " On just the " + v.on_picks.n + " picks above, the chances we showed scored " + num(v.on_picks.ours, 3) + " and Kalshi’s " + num(v.on_picks.market, 3) + "."), vs, "tr-note");
      const cal = more(vs, "How our model’s chances held up");
      table(cal, ["Chance we gave our favorite", "Games", "We expected", "They won", "Likely true rate"], v.calibration.map((r) => [r.name, r.n, pct(r.expected), pct(r.actual), range(r)]));
      const tm = more(vs, "How early our forecast is any good");
      table(tm, ["Before the start", "Games", "Our Brier score", "Kalshi’s"], v.timing.map((r) => [r.name, r.n, num(r.ours, 3), num(r.market, 3)]));
      if (v.timing.some((r) => r.note)) el("p", "Each row needs 30 finished games. Saving these started Dec 24, 2026.", tm, "tr-note");
    }
  }

  function tests(root, d) {
    el("h2", "Paper tests", root, "tr-kind");
    el("p", "Ideas we’re trying on new games. They were never picks on the site and aren’t in the record above.", root, "tr-lead");
    const p = el("section", null, root, "tr-panel");
    if (!d.paper.length) el("p", "No paper tests are running.", p, "tr-lead");
    else table(p, ["Test", "Picks", "Won–lost", "Units", "Return"], d.paper.map((x) => {
      const done = x.won + x.lost + x.push;
      return [{ text: x.name, small: "Since " + day(x.since) + ". " + x.status + "." }, x.picks, done ? x.won + "–" + x.lost + (x.push ? "–" + x.push : "") : "—", units(x.units), { text: roi(x.roi), cls: done < 30 ? "tr-few" : "" }];
    }));
  }

  function past(root, d) {
    el("h2", "Tests on past games", root, "tr-kind");
    el("p", "How the models did on old games. These are not picks we made, and a good score here doesn’t mean the same going forward.", root, "tr-lead");
    const sports = Object.entries((d.past && d.past.sports) || {});
    for (const [k, s] of sports) {
      const p = panel(root, (SPORT[k] || k.toUpperCase()) + ", " + s.period, s.method);
      table(p, ["Model", "Games", "Right winner", "Brier score", "Log loss", "Margin miss", "Total miss"], s.benchmarks.map((r) => [{ text: r.name, small: r.note }, r.games, pct(r.right, 1), num(r.brier, 3), num(r.log_loss, 3), num(r.margin_mae, 2), num(r.total_mae, 2)]));
      if (s.cutoff) el("p", s.cutoff, p, "tr-note");
      if (s.calibration && s.calibration.length)
        table(more(p, "How the chances held up"), ["Chance given", "Games", "Expected", "Happened", "Likely true rate"], s.calibration.map((r) => [Math.round(r.lo * 100) + "–" + pct(r.hi), r.n, pct(r.expected, 1), pct(r.n ? r.hits / r.n : null, 1), r.ci_lo == null ? "—" : Math.round(r.ci_lo * 100) + "–" + pct(r.ci_hi)]));
    }
    if (sports.length) return;
    const p = el("section", null, root, "tr-panel");
    if (!d.backtests.length) el("p", "Not available right now.", p, "tr-lead");
    else table(p, ["Model", "Games", "Right winner", "Our Brier score", "Kalshi’s"], d.backtests.map((r) => [{ text: r.name, small: r.period }, r.games.toLocaleString(), pct(r.right, 1), num(r.ours, 3), num(r.market, 3)]));
  }

  async function init() {
    const root = document.getElementById("record");
    const state = { span: "all", sport: PAGE_SPORT[new URLSearchParams(location.search).get("sport")] || "all" };
    el("p", "Loading the record…", root, "tr-lead");
    let d = null;
    try {
      const r = await fetch("model/performance_results.json", { cache: "no-store" });
      if (r.ok) d = await r.json();
    } catch {}
    root.replaceChildren();
    if (!d || !d.views) return void el("p", "The record isn’t available right now. Check back soon.", root, "tr-lead");
    const top = el("div", null, root);
    const draw = (group, key) => {
      top.replaceChildren();
      live(top, d, state, draw);
      if (group) top.querySelector('[aria-label="' + group + '"] [data-key="' + key + '"]').focus();
    };
    draw();
    tests(root, d);
    past(root, d);
    el("p", "Updated " + new Date(d.generated_at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + "." + (d.saved_late ? " " + d.saved_late + " picks from the first night were saved after their games had started, so they don’t count." : ""), root, "tr-note");
    let width = innerWidth;
    addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; draw(); } });
  }
  init();
})();
