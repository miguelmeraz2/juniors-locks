"use strict";
// v0.21.25 Units tracker on the Performance page: how many units the site's picks are up or down
// per sport over the last 7 days, 2 weeks, 30 days or the whole record. Reads the `units` block of
// model/tracker_results.json (built by model/tracker.py; 1 unit = $1 on every pick). No maths
// here beyond adding up the days shown in the chart: the file has the totals.
(function () {
  const SPORT = { all: "All sports", nfl: "NFL", nba: "NBA", cfb: "College football", cdl: "CDL", laliga: "La Liga", epl: "Premier League", soccer: "Soccer" };
  const PAGE_SPORT = { NFL: "nfl", NBA: "nba", NCAAF: "cfb" }; // the Performance page's own sport picker
  const STORE = "jl-units-v02125";
  const signed = (x, d = 2) => (x == null || !Number.isFinite(x) ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(d));
  const unitsText = (x) => (x == null ? "—" : signed(x) + " u");
  const pct = (x) => (x == null ? "—" : signed(x * 100, 1) + "%");
  const record = (t) => t.won + "–" + t.lost + (t.void ? "–" + t.void : "");
  const tone = (x) => (x > 0 ? "jl-u-pos" : x < 0 ? "jl-u-neg" : "");
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function load() {
    try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; }
  }
  function save(s) {
    try { localStorage.setItem(STORE, JSON.stringify({ span: s.span })); } catch {}
  }
  // Days in the chart for one span: the file lists the last 30 days that had picks.
  function daysFor(row, span) {
    const days = row.days || [];
    return span.days ? days.filter((d) => d.date >= span.since) : days;
  }
  function chart(parent, days, span, from, through) {
    const box = el("div", null, parent, "jl-u-chart");
    if (!days.length) {
      el("p", "No picks on any day in this span.", box, "jl-u-note");
      return;
    }
    const W = Math.max(300, Math.min(1100, (box.clientWidth || 640) - 20)), H = 150, pad = 22, mid = H / 2;
    const max = Math.max(1, ...days.map((d) => Math.abs(d.units)));
    // One slot per calendar day so gaps show as gaps.
    const first = new Date((span.days ? span.since : from) + "T12:00:00"), end = new Date(through + "T12:00:00");
    const n = Math.round((end - first) / 864e5) + 1;
    const slot = (W - 2 * pad) / Math.max(n, 1), bw = Math.max(3, Math.min(28, slot * 0.7));
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Units won or lost per day");
    box.appendChild(svg);
    const ln = document.createElementNS(ns, "line");
    for (const [k, v] of [["x1", pad], ["x2", W - pad], ["y1", mid], ["y2", mid]]) ln.setAttribute(k, v);
    ln.setAttribute("class", "jl-u-axis");
    svg.appendChild(ln);
    for (const d of days) {
      const i = Math.round((new Date(d.date + "T12:00:00") - first) / 864e5);
      const h = (Math.abs(d.units) / max) * (mid - 8);
      const r = document.createElementNS(ns, "rect");
      r.setAttribute("x", (pad + i * slot + (slot - bw) / 2).toFixed(1));
      r.setAttribute("y", (d.units >= 0 ? mid - h : mid).toFixed(1));
      r.setAttribute("width", bw.toFixed(1));
      r.setAttribute("height", Math.max(1, h).toFixed(1));
      r.setAttribute("rx", "2");
      r.setAttribute("class", d.units > 0 ? "jl-u-bar-pos" : d.units < 0 ? "jl-u-bar-neg" : "jl-u-bar-zero");
      const t = document.createElementNS(ns, "title");
      t.textContent = new Date(d.date + "T12:00:00").toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + ": " + unitsText(d.units) + " on " + d.settled + " graded" + (d.pending ? ", " + d.pending + " open" : "");
      r.appendChild(t);
      svg.appendChild(r);
    }
    const lab = (x, txt, anchor) => {
      const t = document.createElementNS(ns, "text");
      t.setAttribute("x", x);
      t.setAttribute("y", H - 4);
      t.setAttribute("text-anchor", anchor);
      t.setAttribute("class", "jl-u-label");
      t.textContent = txt;
      svg.appendChild(t);
    };
    const short = (d) => d.toLocaleDateString([], { month: "short", day: "numeric" });
    lab(pad, short(first), "start");
    lab(W - pad, short(end), "end");
    const top = document.createElementNS(ns, "text");
    top.setAttribute("x", pad);
    top.setAttribute("y", 12);
    top.setAttribute("class", "jl-u-label");
    top.textContent = "Units per day" + (span.days ? "" : ", last 30 days") + " (tallest bar " + signed(max, 1) + " u)";
    svg.appendChild(top);
  }
  function stat(box, big, label, cls) {
    const s = el("div", null, box, "evalstat");
    el("span", label, s);
    el("strong", big, s, cls);
  }
  function draw(root, u, state) {
    root.replaceChildren();
    const spans = u.spans || [];
    const ORDER = Object.keys(SPORT);
    const sports = Object.keys(u.by_sport || {}).sort((a, b) => (ORDER.indexOf(a) + 1 || 99) - (ORDER.indexOf(b) + 1 || 99) || a.localeCompare(b));
    const span = spans.find((s) => s.key === state.span) || spans[0];
    const sport = sports.includes(state.sport) ? state.sport : sports.includes("all") ? "all" : sports[0];
    if (!span || !sport) {
      el("p", "No picks recorded yet.", root, "jl-u-note");
      return;
    }
    const bar = el("div", null, root, "jl-u-bar");
    const group = (label, items, value, set) => {
      const g = el("div", null, bar, "jl-u-group");
      g.setAttribute("role", "group");
      g.setAttribute("aria-label", label);
      for (const [k, l] of items) {
        const b = el("button", l, g, "jl-u-chip");
        b.type = "button";
        b.dataset.key = k;
        b.setAttribute("aria-pressed", String(k === value));
        b.onclick = () => set(k);
      }
    };
    group("Time span", spans.map((s) => [s.key, s.days ? (s.days === 7 ? "7 days" : s.days === 14 ? "2 weeks" : s.days === 30 ? "30 days" : s.days + " days") : "All recorded"]), span.key, (k) => { state.span = k; save(state); draw(root, u, state); });
    group("Sport", sports.map((s) => [s, SPORT[s] || s.toUpperCase()]), sport, (k) => { state.sport = k; save(state); draw(root, u, state); });

    const row = u.by_sport[sport], t = row[span.key];
    const fmtDay = (d) => (d ? new Date(d + "T12:00:00").toLocaleDateString([], { month: "short", day: "numeric" }) : "—");
    el("p", (SPORT[sport] || sport) + " · " + (span.days ? span.label.toLowerCase() : "everything recorded") + " (" + fmtDay(span.since) + " to " + fmtDay(u.through) + ")", root, "jl-u-sub");
    const g = el("div", null, root, "evalgrid jl-u-stats");
    stat(g, unitsText(t.total.units), t.total.units > 0 ? "Units up" : t.total.units < 0 ? "Units down" : "Units", "jl-u-big " + tone(t.total.units));
    stat(g, record(t.total), "Record (W–L" + (t.total.void ? "–void" : "") + ")");
    stat(g, pct(t.total.roi), "Return per unit");
    stat(g, String(t.total.settled) + (t.total.pending ? " + " + t.total.pending + " open" : ""), "Picks graded");
    // Singles and parlays separately.
    const wrap = el("div", null, root, "jl-u-split");
    const tb = el("table", null, wrap);
    const hr = el("tr", null, el("thead", null, tb));
    for (const h of ["", "Graded", "Record", "Units", "ROI"]) el("th", h, hr);
    const body = el("tbody", null, tb);
    for (const [label, x] of [["Single picks", t.singles], ["Parlays", t.parlays], ["All picks", t.total]]) {
      const tr = el("tr", null, body);
      el("td", label, tr);
      el("td", x.settled + (x.pending ? " (+" + x.pending + " open)" : ""), tr);
      el("td", x.settled ? record(x) : "—", tr);
      el("td", x.settled ? unitsText(x.units) : "—", tr, tone(x.units));
      el("td", pct(x.roi), tr);
    }
    chart(root, daysFor(row, span), span, row.days_from, u.through);
    // Every sport for this span, so the user can compare at a glance.
    if (sports.length > 2) {
      el("h3", "Every sport, " + (span.days ? span.label.toLowerCase() : "all recorded"), root);
      const w2 = el("div", null, root, "jl-u-split");
      const t2 = el("table", null, w2);
      const h2 = el("tr", null, el("thead", null, t2));
      for (const h of ["Sport", "Graded", "Record", "Units", "ROI"]) el("th", h, h2);
      const b2 = el("tbody", null, t2);
      for (const s of sports) {
        const x = u.by_sport[s][span.key].total;
        const tr = el("tr", null, b2, s === sport ? "jl-u-current" : "");
        el("td", SPORT[s] || s.toUpperCase(), tr);
        el("td", x.settled + (x.pending ? " (+" + x.pending + " open)" : ""), tr);
        el("td", x.settled ? record(x) : "—", tr);
        el("td", x.settled ? unitsText(x.units) : "—", tr, tone(x.units));
        el("td", pct(x.roi), tr);
      }
    }
    el(
      "p",
      "Single picks are the model picks and best plays (a pick in both lists counts once); each parlay card counts once a day. 1 unit = $1 on every pick, the same flat stake the Pick tracker uses. Units = profit after Kalshi's fee, graded by Kalshi's settlement. A void (tie, player out) returns about the stake. Spans count game days in Pacific time ending " + fmtDay(u.through) + ", the last time the tracker refreshed. Short spans swing a lot: a few picks can make a week look great or awful, so check the Pick tracker's luck check before reading much into it.",
      root,
      "jl-u-note",
    );
  }
  async function init() {
    const root = document.getElementById("units");
    if (!root) return;
    const state = load();
    const pick = document.getElementById("sport");
    // The sport starts on the page's own sport picker (performance.js runs first and applies ?sport=)
    // and follows it; the units chips can also pick All sports or CDL. Only the time span is remembered.
    const q = new URLSearchParams(location.search).get("sport");
    state.sport = PAGE_SPORT[(pick && pick.value) || q] || "nfl";
    if (pick) pick.addEventListener("change", () => { if (PAGE_SPORT[pick.value]) { state.sport = PAGE_SPORT[pick.value]; if (window.__jlUnits) draw(root, window.__jlUnits, state); } });
    root.textContent = "Loading…";
    try {
      const r = await fetch("model/tracker_results.json", { cache: "no-store" });
      if (!r.ok) throw Error(String(r.status));
      const d = await r.json();
      if (!d.units || !d.units.by_sport) {
        root.textContent = "Units by time span appear after the next tracker refresh (bash refresh_tracker.command, or any picks refresh).";
        return;
      }
      window.__jlUnits = d.units;
      draw(root, d.units, state);
    } catch {
      root.textContent = "Pick tracker file not found. Run bash refresh_tracker.command, then reload.";
    }
  }
  window.JLUnits = { draw };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
