"use strict";
/* v0.21.2 CDL page. Reads model/cdl_results.json; all forecasts are recomputed in the
   browser with CDLModel (cdl_model.js), which matches model/cdl.py exactly. */
const $ = (id) => document.getElementById(id);
let R = null;
let LOGOS = {}; // v0.21.6: team -> {light, dark} image paths from model/cdl_logos.json
const abbr = (name) => String(name).slice(0, 3).toUpperCase();
// Team logo (light/dark versions switch with the theme), or the three-letter badge.
function teamLogo(name, parent, cls) {
  const box = el("div", null, parent, cls);
  const badge = () => { box.replaceChildren(); box.className = cls + " fallback"; box.textContent = abbr(name); };
  const e = LOGOS[name];
  if (!e || !(e.light || e.dark)) { badge(); return box; }
  box.className = cls + " cdl-logo";
  box.title = name;
  for (const m of ["light", "dark"]) {
    const img = el("img", null, box, "cdl-logo-" + m);
    img.alt = "";
    img.decoding = "async";
    img.onerror = badge;
    img.src = e[m] || e.light || e.dark;
  }
  return box;
}
function nameWithLogo(parent, name, suffix) {
  const wrap = el("span", null, parent, "cdl-name");
  teamLogo(name, wrap, "logo-sm");
  el("span", name + (suffix || ""), wrap);
  return wrap;
}
function el(tag, txt, parent, cls) {
  const e = document.createElement(tag);
  if (txt !== null && txt !== undefined) e.textContent = txt;
  if (cls) e.className = cls;
  if (parent) parent.append(e);
  return e;
}
const pct = (x, d = 0) => (Number.isFinite(x) ? (x * 100).toFixed(d) + "%" : "—");
const num = (x, d = 3) => (Number.isFinite(x) ? x.toFixed(d) : "—");
const signed = (x) => (Number.isFinite(x) ? (x >= 0 ? "+" : "−") + Math.abs(Math.round(x)) : "—");
const localTime = (iso) =>
  new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const localDay = (iso) => new Date(iso).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
const short = (m) => ({ Hardpoint: "HP", "Search & Destroy": "S&D", Control: "Control", Overload: "Overload" })[m] || m;

// v0.21.22: one pick per match. Every number on a card comes from one forecast ("our pick"):
// the series win chance follows Kalshi's price when the daily picks file has one (a backtest of
// 277 CDL matches found Kalshi more accurate than our ratings, and the best blend gave the
// ratings 0% weight), otherwise our ratings. Our ratings then spread that win chance across
// the maps, which gives the map spread, total maps and exact scores that Kalshi doesn't trade.
const american = (p) => (!Number.isFinite(p) || p <= 0 || p >= 1 ? "—" : p >= 0.5 ? "−" + Math.round((100 * p) / (1 - p)) : "+" + Math.round((100 * (1 - p)) / p));
const nick = (name) => String(name).split(" ").pop();
function kalshiFor(m) {
  const d = window.JLMarket && typeof window.JLMarket.data === "function" ? window.JLMarket.data() : null;
  if (!d || !m.team1 || !m.team2) return null;
  const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z]/g, "");
  const t1 = norm(m.team1), t2 = norm(m.team2);
  const rows = (d.cdl_compare || []).filter((r) => [norm(r.team1), norm(r.team2)].sort().join() === [t1, t2].sort().join());
  const r = rows.find((x) => norm(x.team) === t1) || rows[0];
  const mid = r ? +r.kalshi_mid : NaN;
  if (!r || !(mid > 0 && mid < 1)) return null;
  return { p1: norm(r.team) === t1 ? mid : 1 - mid, url: r.url || null, asOf: d.kalshi_retrieved_at || null };
}
// Shift every map's win chance by the same amount (in log-odds) until the series win chance
// equals the target. Keeps the ratings' map-by-map shape and makes the whole card agree.
function shiftTo(f, bestOf, target) {
  if (!(target > 0 && target < 1) || Math.abs(f.p_win - target) < 1e-9) return f;
  const lg = (p) => Math.log(p / (1 - p)), sg = (x) => 1 / (1 + Math.exp(-x));
  const at = (d) => f.map_probs.map((p) => sg(lg(Math.min(Math.max(p, 1e-6), 1 - 1e-6)) + d));
  let lo = -20, hi = 20;
  for (let i = 0; i < 80; i++) {
    const mid = (lo + hi) / 2;
    if (CDLModel.seriesDist(at(mid), bestOf).p_win < target) lo = mid; else hi = mid;
  }
  const probs = at((lo + hi) / 2);
  return Object.assign({}, f, { map_probs: probs }, CDLModel.seriesDist(probs, bestOf));
}
function ourPick(m, ratingsForecast) {
  const k = kalshiFor(m);
  const f = k ? shiftTo(ratingsForecast, m.best_of, k.p1) : ratingsForecast;
  const t1 = f.p_win >= 0.5, fav = t1 ? m.team1 : m.team2, dog = t1 ? m.team2 : m.team1;
  const pFav = t1 ? f.p_win : 1 - f.p_win;
  const need = (m.best_of + 1) / 2;
  let cover = 0; // favourite wins by two or more maps
  for (const [key, v] of Object.entries(f.scores)) {
    const [a, b] = key.split("-").map(Number), fw = t1 ? a : b, dw = t1 ? b : a;
    if (fw === need && fw - dw >= 2) cover += v;
  }
  // Total maps: the line (x.5) whose over chance is closest to even.
  let total = null;
  for (let n = need; n < m.best_of; n++) {
    let over = 0;
    for (const [key, v] of Object.entries(f.scores)) { const [a, b] = key.split("-").map(Number); if (a + b > n) over += v; }
    if (!total || Math.abs(over - 0.5) < Math.abs(total.over - 0.5)) total = { line: n + 0.5, over };
  }
  // Map spread: the side of the ±1.5 maps line we think is more likely.
  const spread = cover >= 0.5 ? { label: nick(fav) + " −1.5", p: cover } : { label: nick(dog) + " +1.5", p: 1 - cover };
  return { f, kalshi: k, even: Math.abs(f.p_win - 0.5) < 1e-9, fav, dog, pFav, cover, spread, total };
}

function pickBox(parent, m, pk) {
  const box = el("div", null, parent, "cdl-pick");
  el("div", "OUR PICK", box, "cdl-pick-label");
  const head = el("div", null, box, "cdl-pick-main");
  if (pk.even) head.textContent = "No pick: dead even";
  else { nameWithLogo(head, pk.fav, " to win"); el("span", pct(pk.pFav), head, "cdl-pick-pct"); }
  const lines = el("div", null, box, "cdl-lines");
  const line = (k, bet, p) => {
    const d = el("div", null, lines);
    el("span", k, d);
    el("strong", bet, d);
    el("small", p == null ? "—" : pct(p) + " · fair " + american(p), d);
  };
  line("Moneyline", pk.even ? "Even" : nick(pk.fav), pk.even ? 0.5 : pk.pFav);
  line("Map spread", pk.spread.label, pk.spread.p);
  if (pk.total) {
    const over = pk.total.over >= 0.5;
    line("Total maps", (over ? "Over " : "Under ") + pk.total.line, over ? pk.total.over : 1 - pk.total.over);
  }
  const src = el("p", null, box, "cdl-pick-src");
  if (pk.kalshi) {
    const kp = pk.even ? pk.kalshi.p1 : pk.fav === m.team1 ? pk.kalshi.p1 : 1 - pk.kalshi.p1;
    src.append("Win chance follows ");
    const a = el(pk.kalshi.url ? "a" : "span", "Kalshi", src);
    if (pk.kalshi.url) { a.href = pk.kalshi.url; a.target = "_blank"; a.rel = "noopener noreferrer"; }
    src.append(" (" + (pk.even ? nick(m.team1) : nick(pk.fav)) + " " + Math.round(kp * 100) + "¢), which has been more accurate than our ratings. No edge on the moneyline, so no bet. Spread and total use our map ratings.");
  } else src.textContent = "No Kalshi price yet, so this uses our map ratings only. Kalshi has been more accurate on past matches: treat this as an estimate, not a bet.";
  box.title = "Fair = the American odds that match our chance, with no bookmaker margin. A price better than fair is value; worse is not.";
  return box;
}

function forecastCard(parent, m, ratingsForecast, notes) {
  const pk = ourPick(m, ratingsForecast), f = pk.f;
  const card = el("article", null, parent, "game cdl-card");
  const meta = el("div", null, card, "meta");
  el("span", m.event || "Match", meta);
  el("span", (m.date ? localTime(m.date) + " · " : "") + "Best of " + m.best_of, meta);
  for (const [name, p] of [[m.team1, f.p_win], [m.team2, 1 - f.p_win]]) {
    const row = el("div", null, card, "team");
    teamLogo(name, row, "logo");
    el("div", name, row, "teamname");
    el("div", pct(p), row, "score" + (p >= 0.5 ? "" : " dim"));
  }
  const body = el("div", null, card, "cdl-body");
  const bar = el("div", null, body, "probbar");
  el("span", null, bar).style.width = pct(f.p_win, 2);
  el("span", null, bar).style.width = pct(1 - f.p_win, 2);
  pickBox(body, m, pk);
  const more = el("details", null, body, "cdl-more");
  el("summary", "Map by map and exact score", more);
  el("div", "Map by map (" + m.team1 + " win chance)", more, "sectionlabel").style.marginTop = "8px";
  const t = el("table", null, more, "cdl-maps");
  f.modes.forEach((mode, i) => {
    const tr = el("tr", null, t);
    el("td", "Map " + (i + 1), tr);
    el("td", mode, tr);
    el("td", pct(f.map_probs[i]), tr, "num");
  });
  el("div", "Exact series score", more, "sectionlabel").style.marginTop = "10px";
  const chips = el("div", null, more, "cdl-chips");
  for (const [k, v] of Object.entries(f.scores)) {
    const c = el("span", null, chips, "cdl-chip");
    c.append(k + " ");
    el("b", pct(v), c);
  }
  for (const n of notes || []) el("p", n, body, "pf-warn");
  card._pick = pk;
  return card;
}

function notesFor(m) {
  const out = [];
  for (const t of [m.team1, m.team2]) if (!R.ratings[t]) out.push(t + " has no match history in the data, so it is rated as a league-average team.");
  const fmt = CDLModel.formatFor(R.formats, m.season, m.best_of);
  if (!fmt.exact) out.push("Mode order assumed from another season’s format.");
  if (m.season > R.latest_season) out.push("New season: ratings are shrunk toward average for roster and game changes.");
  return out;
}

// Summary of the picks above the match cards: the same "our pick" numbers as each card.
const PICK_MIN = 0.4, PICK_MAX = 0.6; // +150 and −150
let marketHooked = false;
function renderPicks(rows) {
  const box = $("up-picks");
  if (!box) return;
  // Kalshi prices load from daily_picks.js; redraw the whole tab once they arrive so the
  // cards and this table switch to the Kalshi-based win chance together.
  if (!marketHooked && window.JLMarket && window.JLMarket.ready) {
    marketHooked = true;
    window.JLMarket.ready().then(() => { if (R) renderUpcoming(); });
  }
  box.replaceChildren();
  if (!rows.length) return;
  // Only picks priced −150 to +150 (a 40% to 60% chance) go in this table, so nobody
  // mistakes a heavy favourite for a pick. Per match: the most likely of the moneyline,
  // map spread and total maps within that range; matches with none are left out.
  const inRange = (p) => p >= PICK_MIN - 1e-9 && p <= PICK_MAX + 1e-9;
  const picked = [];
  for (const r of rows) {
    const pk = r.pk, c = [];
    if (!pk.even) c.push({ kind: "Moneyline", bet: pk.fav + " to win", team: pk.fav, p: pk.pFav });
    c.push({ kind: "Map spread", bet: pk.spread.label + " maps", p: pk.spread.p });
    if (pk.total) { const over = pk.total.over >= 0.5; c.push({ kind: "Total maps", bet: (over ? "Over " : "Under ") + pk.total.line + " maps", p: over ? pk.total.over : 1 - pk.total.over }); }
    const ok = c.filter((x) => inRange(x.p)).sort((x, y) => y.p - x.p);
    if (ok.length) picked.push(Object.assign({}, r, { pick: ok[0] }));
  }
  const head = el("div", null, box, "picks-head");
  el("h2", "Our picks", head);
  const left = rows.length - picked.length;
  if (picked.length) {
    const wrap = el("div", null, box, "picks-wrap");
    const t = el("table", null, wrap, "picks-table");
    const hr = el("tr", null, el("thead", null, t));
    for (const [x, c] of [["Match", ""], ["Pick", ""], ["Bet type", ""], ["Our chance", "num"], ["Fair odds", "num"]]) el("th", x, hr, c);
    const body = el("tbody", null, t);
    for (const { m, id, pick } of picked) {
      const tr = el("tr", null, body);
      const game = el("td", null, tr);
      const a = el("a", m.team1 + " vs " + m.team2, game, "picks-game");
      a.href = "#" + id;
      a.onclick = (e) => {
        e.preventDefault();
        const card = document.getElementById(id);
        if (card) {
          card.scrollIntoView({ behavior: "smooth", block: "start" });
          card.classList.add("flash");
          setTimeout(() => card.classList.remove("flash"), 1600);
        }
      };
      el("small", (m.date ? localTime(m.date) + " · " : "") + "Bo" + m.best_of, game);
      const ps = el("td", null, tr, "picks-side");
      if (pick.team) nameWithLogo(ps, pick.team, " to win");
      else ps.textContent = pick.bet;
      el("td", pick.kind, tr, "muted");
      el("td", pct(pick.p), tr, "num");
      el("td", american(pick.p), tr, "num");
    }
  } else el("p", "No pick priced −150 to +150 on the scheduled matches.", box, "empty");
  el("p", "Only picks between −150 and +150 are listed: one per match, the most likely of the moneyline, map spread and total maps in that range." + (left ? " " + left + " match" + (left === 1 ? " has" : "es have") + " nothing in that range and " + (left === 1 ? "is" : "are") + " left out; " + (left === 1 ? "its" : "their") + " card below still shows all three lines." : "") + " “Fair” odds have no bookmaker margin. The win chance follows Kalshi when its price is loaded, because Kalshi has been more accurate than our ratings, so there is no moneyline edge to bet. CDL is not used in the site’s daily picks or parlays. Tap a match to jump to its card.", box, "picks-note");
}

function renderUpcoming() {
  const host = $("up-list"); host.replaceChildren();
  const q = $("up-search").value.trim().toLowerCase();
  const now = Date.now();
  const list = R.upcoming
    .filter((m) => m.date > R.data_through && Date.parse(m.date) > now - 6 * 3600e3)
    .filter((m) => !q || (m.team1 + " " + m.team2 + " " + m.event).toLowerCase().includes(q))
    .sort((a, b) => a.date.localeCompare(b.date));
  $("up-count").textContent = list.length + " scheduled match" + (list.length === 1 ? "" : "es");
  const pickRows = [];
  if (!list.length) {
    el("div", R.upcoming.length ? "No scheduled matches match your search." : "No scheduled CDL matches in the data. Liquipedia lists matches once the bracket or schedule is published; refresh closer to the event, or use the Matchup tab.", host, "empty");
    renderPicks([]);
    return;
  }
  let day = "", grid = null;
  for (const m of list) {
    const d = localDay(m.date);
    if (d !== day) {
      day = d;
      const h = el("div", null, host, "dayhead"); el("h2", d, h);
      grid = el("div", null, host, "grid");
    }
    const f = CDLModel.forecast(R, m.team1, m.team2, m.season, m.best_of);
    const notes = notesFor(m);
    if (Date.parse(m.date) < now) notes.push("Start time has passed. This is the pregame forecast; refresh to record the result.");
    const card = forecastCard(grid, m, f, notes);
    card.id = "cdl-match-" + pickRows.length;
    pickRows.push({ m, pk: card._pick, id: card.id });
  }
  renderPicks(pickRows);
}

function teamNames() {
  const active = R.teams.filter((t) => t.active).sort((a, b) => b.vs_average_bo5 - a.vs_average_bo5).map((t) => t.team);
  const rest = Object.keys(R.ratings).filter((t) => !active.includes(t)).sort();
  return [active, rest];
}

function fillMatchup() {
  const [active, rest] = teamNames();
  for (const id of ["mu-a", "mu-b"]) {
    const s = $(id); s.replaceChildren();
    const g1 = el("optgroup", null, s); g1.label = "This season";
    for (const t of active) el("option", t, g1).value = t;
    if (rest.length) {
      const g2 = el("optgroup", null, s); g2.label = "Earlier seasons";
      for (const t of rest) el("option", t, g2).value = t;
    }
  }
  if (active[1]) $("mu-b").value = active[1];
  const ss = $("mu-season");
  for (const s of [R.latest_season, R.latest_season + 1]) el("option", s === R.latest_season ? "Season " + s + " (current)" : "Season " + s + " (next)", ss).value = s;
  modeInputs();
}

function modeInputs() {
  const bo = +$("mu-bo").value, season = +$("mu-season").value;
  const fmt = CDLModel.formatFor(R.formats, season, bo).modes;
  const host = $("mu-modes"); host.replaceChildren();
  const modes = [...new Set([...R.modes, ...fmt])];
  fmt.forEach((m, i) => {
    const l = el("label", "Map " + (i + 1), host);
    const s = el("select", null, l); s.dataset.map = i;
    for (const x of modes) el("option", x, s).value = x;
    s.value = m; s.onchange = renderMatchup;
  });
  renderMatchup();
}

function renderMatchup() {
  const a = $("mu-a").value, b = $("mu-b").value, bo = +$("mu-bo").value, season = +$("mu-season").value;
  const host = $("mu-out"); host.replaceChildren();
  if (!a || !b) return;
  if (a === b) { el("div", "Pick two different teams.", host, "empty"); return; }
  const modes = [...document.querySelectorAll("#mu-modes select")].map((s) => s.value);
  const m = { team1: a, team2: b, best_of: bo, season, event: "Custom matchup" };
  const notes = notesFor(m).filter((n) => !n.startsWith("Mode order"));
  const card = forecastCard(el("div", null, host, "grid"), m, CDLModel.forecast(R, a, b, season, bo, modes), notes);
  card.style.gridColumn = "1 / -1";
}

function renderRatings() {
  const modes = R.modes;
  const head = $("rt-head"); head.replaceChildren();
  const hr = el("tr", null, head);
  for (const h of ["#", "Team", "Bo5 vs average", "Overall", ...modes.map(short), "Series W-L", ...modes.map((m) => short(m) + " maps")]) el("th", h, hr, h === "Team" || h === "#" ? "" : "num");
  const body = $("rt-rows"); body.replaceChildren();
  const rows = R.teams.slice().sort((x, y) => (y.active - x.active) || (y.vs_average_bo5 - x.vs_average_bo5));
  rows.forEach((t, i) => {
    const tr = el("tr", null, body);
    el("td", t.active ? String(i + 1) : "—", tr, "muted");
    const n = el("td", null, tr, "pf-name"); nameWithLogo(n, t.team);
    if (!t.active) el("span", " · last played season " + t.season, n, "muted");
    el("td", pct(t.vs_average_bo5), tr, "num strong");
    el("td", signed(t.overall), tr, "num");
    for (const m of modes) el("td", m in t.modes ? signed(t.modes[m]) : "—", tr, "num");
    el("td", t.active ? t.record.series.join("-") : "—", tr, "num");
    for (const m of modes) el("td", t.record.maps[m] ? t.record.maps[m].join("-") : "—", tr, "num muted");
  });
}

function renderResults() {
  const body = $("rs-rows"); body.replaceChildren();
  let right = 0, n = 0;
  for (const r of R.recent.slice().reverse()) {
    const tr = el("tr", null, body);
    el("td", new Date(r.date).toLocaleDateString(), tr);
    el("td", r.event, tr, "muted");
    const tm = el("td", null, tr, "pf-name cdl-vs");
    nameWithLogo(tm, r.team1);
    el("span", "vs", tm, "muted");
    nameWithLogo(tm, r.team2);
    el("td", pct(r.p_win1) + " / " + pct(1 - r.p_win1), tr, "num");
    el("td", r.score.join("-"), tr, "num strong");
    const fav = r.p_win1 >= 0.5 ? 1 : 2, won = r.score[0] > r.score[1] ? 1 : 2;
    const ok = r.p_win1 !== 0.5 && fav === won;
    el("td", r.p_win1 === 0.5 ? "Even" : ok ? "Won" : "Lost", tr, ok ? "cdl-ok" : "cdl-miss");
    if (r.out_of_sample && r.p_win1 !== 0.5) { n++; right += ok; }
    const sub = el("tr", null, body, "cdl-mapsrow"); sub.hidden = true;
    el("td", r.out_of_sample ? "Out of sample" : "In sample", sub);
    el("td", r.maps.map((x) => `${short(x.mode)} ${x.map ? "(" + x.map + ") " : ""}${x.score.join("-")} · model ${pct(x.p1)}`).join("   |   "), sub).colSpan = 5;
    tr.onclick = () => (sub.hidden = !sub.hidden);
  }
  $("rs-note").textContent = `Pregame numbers are each team’s series win chance before the match, from ratings built only on earlier matches. Out-of-sample rows also use settings tuned only on earlier seasons. Favourite won ${right} of ${n} out-of-sample matches shown. Click a row for map detail.`;
}

function renderValidation() {
  const v = R.evaluation, host = $("val-body"); host.replaceChildren();
  const c = el("section", null, host, "card");
  el("h2", "How the CDL model was tested", c);
  el("p", `Each season from ${v.test_seasons[0]} onward was forecast match by match using only earlier results, with settings tuned only on earlier seasons (season ${v.burn_in} is a warm-up and is never scored). The production model, ${v.chosen}, had the lowest pooled map log loss. That choice used the same folds, so the numbers below carry a small selection effect.`, c);
  const p = v.pooled[v.chosen], coin = v.pooled["Coin flip"];
  const g = el("div", null, c, "val-grid");
  for (const [k, val] of [["Test series", String(p.series)], ["Favourite won", pct(p.series_accuracy, 1)], ["Map winner accuracy", pct(p.map_accuracy, 1)], ["Series Brier (coin flip 0.250)", num(p.series_brier)]]) {
    const d = el("div", null, g); el("span", k, d); el("strong", val, d);
  }
  const t1 = el("table", null, c);
  const h = el("tr", null, t1);
  for (const x of ["Model", "Maps", "Map log loss", "Map Brier", "Map accuracy", "Series Brier", "Series accuracy", "Goes-the-distance Brier"]) el("th", x, h);
  for (const [name, m] of Object.entries(v.pooled)) {
    const tr = el("tr", null, t1);
    el("td", name + (name === v.chosen ? " (production)" : ""), tr, name === v.chosen ? "strong" : "");
    for (const x of [String(m.maps), num(m.map_log_loss), num(m.map_brier), pct(m.map_accuracy, 1), num(m.series_brier), pct(m.series_accuracy, 1), num(m.full_length_brier)]) el("td", x, tr);
  }
  el("p", `Lower log loss and Brier are better. A coin flip scores ${num(coin.map_log_loss)} map log loss and 0.250 Brier. Settings in production: K ${R.params.k}, mode K ${R.params.km}, off-season shrink ${pct(R.params.regress)}, scale ${R.params.scale}, margin weight ${R.params.margin}.`, c, "pf-hint");

  const s = el("section", null, host, "card");
  el("h2", "By season", s);
  const t2 = el("table", null, s);
  const h2 = el("tr", null, t2);
  for (const x of ["Season", "Series", "Accuracy", "Series Brier", "Coin flip Brier", "Map log loss", "Tuned on"]) el("th", x, h2);
  for (const f of v.folds) {
    const m = f[v.chosen], tr = el("tr", null, t2);
    for (const x of [String(f.season), String(m.series), pct(m.series_accuracy, 1), num(m.series_brier), num(f["Coin flip"].series_brier), num(m.map_log_loss), m.tuned_on.join(", ")]) el("td", x, tr);
  }
  const k = el("section", null, host, "card");
  el("h2", "Calibration of series win chances (favourite’s side)", k);
  const t3 = el("table", null, k);
  const h3 = el("tr", null, t3);
  for (const x of ["Predicted range", "Series", "Average predicted", "Observed"]) el("th", x, h3);
  for (const b of v.calibration) {
    const tr = el("tr", null, t3);
    for (const x of [b.bin, String(b.n), pct(b.predicted, 1), pct(b.observed, 1)]) el("td", x, tr);
  }
  el("p", "Well-calibrated forecasts have observed rates close to the predicted average in each row. Small rows are noisy. No sportsbook lines were tested, so this is not evidence of an edge over the market.", k, "pf-hint");
  const cov = el("section", null, host, "card");
  el("h2", "Data coverage", cov);
  const t4 = el("table", null, cov);
  const h4 = el("tr", null, t4);
  for (const x of ["Season", "Completed matches", "Maps", "Scheduled", "Latest result"]) el("th", x, h4);
  for (const r of R.coverage) {
    const tr = el("tr", null, t4);
    for (const x of [String(r.season), String(r.matches), String(r.maps), String(r.upcoming), r.latest_date ? new Date(r.latest_date).toLocaleDateString() : "—"]) el("td", x, tr);
  }
  el("p", R.source + ". " + R.note, cov, "pf-hint");
}

// v0.21.13: forward paper trade of the frozen CDL models against Kalshi (model/cdl_paper_results.json,
// written by model/cdl_paper_trade.py in the daily refresh). Display only: no picks, no money placed.
const money = (x) => (Number.isFinite(x) ? (x >= 0 ? "+$" : "−$") + Math.abs(x).toFixed(2) : "—");
const roi = (x) => (Number.isFinite(x) ? (x >= 0 ? "+" : "−") + Math.abs(x * 100).toFixed(1) + "%" : "—");
function renderPaper(P, err) {
  const host = $("pt-body"); host.replaceChildren();
  const intro = el("section", null, host, "card");
  el("h2", "Forward test: CDL model vs Kalshi", intro);
  el("p", "The backtest (277 matches, Dec 2025 to Dec 2026) found Kalshi’s pre-match price more accurate than this model: log loss 0.545 vs 0.608, and betting the model’s disagreements lost money. This page tracks the same question on matches the model has never seen. Two model versions and two betting rules were frozen on 13 Dec 2026, before any of these matches; each settled Kalshi CDL match is scored automatically after the daily refresh. No money is placed.", intro);
  if (!P) {
    el("div", err || "No paper-trade results yet. They appear after the next daily refresh (or run bash refresh_cdl.command).", host, "empty");
    return;
  }
  const S = P.summary, F = S.forecasts;
  const verdict = { waiting: `Waiting: ${S.scored} of ${S.needed} matches scored`, pass: "Passed: the model beat Kalshi", fail: "Not passed: Kalshi is still better" }[S.verdict] || S.verdict;
  const g = el("div", null, intro, "val-grid");
  for (const [k, v] of [["Status", verdict], ["Matches scored", `${S.scored} / ${S.needed}`], ["Kalshi log loss", num(F.kalshi.log_loss)], ["Model log loss (v0.21.4)", num(F["v0.21.4"].log_loss)]]) {
    const d = el("div", null, g); el("span", k, d); el("strong", v, d);
  }
  el("p", `Updated ${new Date(P.generated_at).toLocaleString()} · Liquipedia results through ${P.liquipedia_through ? localTime(P.liquipedia_through) : "—"}. The pass mark is checked only after ${S.needed} scored matches; until then the model is information, not a betting signal. Lower log loss and Brier are better.`, intro, "pf-hint");

  const fc = el("section", null, host, "card");
  el("h2", "Who forecast better", fc);
  const t1 = el("table", null, fc);
  const h1 = el("tr", null, t1);
  for (const x of ["Forecast", "Log loss", "Brier", "Favourite won"]) el("th", x, h1);
  for (const [k, v] of Object.entries(F)) {
    const tr = el("tr", null, t1);
    el("td", k === "kalshi" ? "Kalshi pre-match price" : "Model " + k, tr, k === "kalshi" ? "strong" : "");
    for (const x of [num(v.log_loss), num(v.brier), S.scored ? `${v.fav_hits} of ${S.scored}` : "—"]) el("td", x, tr);
  }

  const st = el("section", null, host, "card");
  el("h2", "Frozen betting rules ($1 a bet at Kalshi’s ask, fees included)", st);
  const t2 = el("table", null, st, "pt-strat");
  const h2 = el("tr", null, t2);
  for (const x of ["Rule", "Bets", "Won", "Profit", "ROI", "95% range of ROI"]) el("th", x, h2);
  for (const s of S.strategies) {
    const tr = el("tr", null, t2);
    const rule = s.min_edge > 0 ? `Bet when model ${s.model} beats the cost by more than ${Math.round(s.min_edge * 100)} points` : `Bet when model ${s.model} beats the cost`;
    el("td", rule, tr);
    for (const x of [String(s.bets), String(s.won), money(s.units), roi(s.roi), s.roi_ci95 ? roi(s.roi_ci95[0]) + " to " + roi(s.roi_ci95[1]) : "—"]) el("td", x, tr);
  }
  el("p", "The 95% range comes from resampling the bets. A rule passes only if its range sits fully above zero after the pass mark, so a few lucky wins don’t count.", st, "pf-hint");

  const ms = el("section", null, host, "card");
  el("h2", "Scored matches", ms);
  if (!P.matches.length) el("p", "None yet. The next CDL matches are scored the day after they finish.", ms, "pf-hint");
  else {
    const wrap = el("div", null, ms, "pf-tablewrap");
    const t3 = el("table", null, wrap, "pf-table");
    const h3 = el("tr", null, el("thead", null, t3));
    for (const [x, c] of [["Date", ""], ["Match", ""], ["Kalshi", "num"], ["Model v0.21.4", "num"], ["Early-boost", "num"], ["Result", "num"], ["Bets", ""]]) el("th", x, h3, c);
    const body = el("tbody", null, t3);
    for (const r of P.matches.slice().reverse()) {
      const tr = el("tr", null, body);
      el("td", new Date(r.start_utc).toLocaleDateString(), tr);
      const tm = el("td", null, tr, "pf-name cdl-vs");
      nameWithLogo(tm, r.team1); el("span", "vs", tm, "muted"); nameWithLogo(tm, r.team2);
      for (const k of ["market_p1", "model_v0.21.4", "model_early-boost"]) el("td", pct(r[k]), tr, "num");
      el("td", (r.score ? r.score.join("-") : r.team1_won ? "W" : "L"), tr, "num strong");
      const b = P.bets.filter((x) => x.kalshi_event === r.kalshi_event);
      el("td", b.length ? b.map((x) => `${x.strategy.split(" ")[0]}: ${x.pick} ${x.won ? "won" : "lost"}`).join(" · ") : "No bet", tr, b.length ? "" : "muted");
    }
    el("p", "Percentages are each source’s chance for the first-listed team before the match. Kalshi is the bid/ask midpoint 5 minutes before the start.", ms, "pf-hint");
  }
  if (P.skipped.length) {
    const sk = el("details", null, host, "card");
    el("summary", `${P.skipped.length} Kalshi match${P.skipped.length === 1 ? "" : "es"} not scored yet or left out`, sk);
    el("p", "Matches missing from Liquipedia so far are retried on the next refresh. Matches without a usable pre-match quote, or that can’t be told apart from a same-day rematch, are left out under the frozen rules.", sk, "pf-hint");
    const ul = el("ul", null, sk);
    for (const s of P.skipped) el("li", `${s.kalshi_event}: ${s.reason}`, ul);
  }
}
async function loadPaper() {
  try {
    const r = await fetch("model/cdl_paper_results.json", { cache: "no-store" });
    if (!r.ok) return renderPaper(null);
    const d = await r.json();
    if (d.schema_version !== 1 || !d.summary || !Array.isArray(d.matches)) return renderPaper(null, "Invalid CDL paper-trade file.");
    renderPaper(d);
  } catch (e) {
    renderPaper(null, "Couldn’t load the CDL paper-trade file.");
  }
}

// v0.21.18: parlay builder. CDL has no Kalshi price for every bet type, so legs use the
// model's fair odds (the same CDLModel.forecast() numbers as the match cards).
function renderParlay() {
  const root = $("pb-root");
  if (!root || !window.JLParlayBuilder) return;
  root.replaceChildren();
  const PB = window.JLParlayBuilder;
  PB.mount(root, {
    sport: "CDL",
    priced: false,
    legs: () => PB.fromCDL(R, (m) => CDLModel.forecast(R, m.team1, m.team2, m.season, m.best_of)),
    empty: "No scheduled CDL matches in the data yet, so there is nothing to build from. Liquipedia lists matches once the schedule is published.",
    note: "A backtest found Kalshi more accurate than this CDL model, so treat these as the model’s view, not an edge.",
  });
}

function show(view) {
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", String(b.dataset.view === view));
  for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.id !== view;
  history.replaceState(null, "", "#" + view);
}

async function load() {
  try {
    const r = await fetch("model/cdl_results.json", { cache: "no-store" });
    if (!r.ok) throw Error("No CDL results yet. Run bash refresh_cdl.command (or bash refresh_all.command --sport cdl), then reload.");
    const d = await r.json();
    if (d.schema_version !== 1 || !d.ratings || !d.params || !Array.isArray(d.upcoming)) throw Error("Invalid CDL results file.");
    R = d;
    try {
      const lr = await fetch("model/cdl_logos.json", { cache: "no-store" });
      if (lr.ok) {
        const ld = await lr.json();
        if (ld && ld.teams && typeof ld.teams === "object") LOGOS = ld.teams;
      }
    } catch {}
  } catch (e) {
    $("status").textContent = e.message;
    return;
  }
  $("status").textContent = `${R.matches.toLocaleString()} matches · ${R.maps.toLocaleString()} maps · results through ${localTime(R.data_through)} · model ${R.model} · built ${new Date(R.generated_at).toLocaleString()}`;
  $("up-search").oninput = renderUpcoming;
  for (const id of ["mu-a", "mu-b"]) $(id).onchange = renderMatchup;
  $("mu-bo").onchange = modeInputs;
  $("mu-season").onchange = modeInputs;
  renderUpcoming(); fillMatchup(); renderRatings(); renderResults(); renderValidation(); loadPaper(); renderParlay();
}

for (const b of document.querySelectorAll("[data-view]")) b.onclick = () => show(b.dataset.view);
show(["upcoming", "matchup", "ratings", "results", "parlay", "validation", "papertrade"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "upcoming");
load();
