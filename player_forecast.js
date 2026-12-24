"use strict";
/* v0.21.1 player projections page: NBA projections (new) and NFL research (unchanged v0.21 output). */
const $ = (id) => document.getElementById(id);
const fmt = (x, n = 1) => (Number.isFinite(x) ? x.toFixed(n) : "—");
const pct = (x) => (Number.isFinite(x) ? Math.round(x * 100) + "%" : "—");
function make(tag, text, parent, cls) {
  const e = document.createElement(tag);
  if (text !== null && text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  if (parent) parent.append(e);
  return e;
}
function tableRow(parent, vals, cls) {
  const tr = make("tr", null, parent, cls);
  for (const v of vals) make("td", v, tr);
  return tr;
}
async function getJSON(url, hint) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw Error(hint);
  return r.json();
}

/* ---------------- NBA ---------------- */
const nba = { data: null, sort: { key: "proj", dir: -1 }, selected: null };
const MODEL = () => window.JLNbaPlayers;

function nbaContext() {
  const venue = $("nba-venue").value,
    rest = $("nba-rest").value;
  const opp = $("nba-opp").value;
  return { next: opp === "", opp: opp === "avg" ? null : opp || null, home: venue === "" ? null : Number(venue), restDays: rest === "" ? null : Number(rest) };
}
// v0.21.42: the next-game model when a real game is coming up, the older matchup model otherwise.
function nbaProjection(p, k, ctx) {
  const d = nba.data, M = MODEL(), n = ctx.next ? p.next : null;
  if (n) {
    if (n.out) return { next: n, proj: null, q: () => null, over: () => null };
    const stat = k === "min" ? null : n.stats[k];
    if (stat) return { next: n, digits: 0, proj: stat[0], q: (l) => M.nextQuantile(stat, l), over: (line) => M.nextOver(stat, line) };
    if (k === "min") return { next: n, proj: n.min, q: (l) => M.quantile(d, k, n.min, l), over: (line) => M.probOver(d, k, n.min, line) };
  }
  const proj = M.project(d, p, k, ctx);
  return { next: null, proj, q: (l) => M.quantile(d, k, proj, l), over: (line) => M.probOver(d, k, proj, line) };
}
const gameText = (n) => (n.home ? "vs " : "@ ") + n.opp + " " + new Date(n.date + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
function statusText(p, d, ctx) {
  const out = [];
  if (ctx.next && p.next) {
    if (p.next.status) out.push(p.next.status);
    if (p.season_games < 5) out.push("Few games this season");
    return out.join(" · ");
  }
  if (ctx.next) out.push("No game in the next few days, average opponent shown");
  if (p.games_missed > 0) out.push(`Missed last ${p.games_missed} team game${p.games_missed === 1 ? "" : "s"}`);
  const days = (Date.parse(d.data_through) - Date.parse(p.last_date)) / 86400000;
  if (days > 7) out.push("Last played " + new Date(p.last_date + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }));
  if (p.season_games < 5) out.push("Few games this season");
  return out.join(" · ");
}
function nbaRows() {
  const d = nba.data, k = $("nba-stat").value, ctx = nbaContext();
  const q = $("nba-search").value.trim().toLowerCase(), team = $("nba-team").value;
  const line = parseFloat($("nba-line").value);
  return d.players
    .filter((p) => (!team || p.team === team) && (!q || (p.name + " " + p.team).toLowerCase().includes(q)) && (!ctx.opp || p.team !== ctx.opp))
    .map((p) => {
      const x = nbaProjection(p, k, ctx);
      return { p, next: x.next, digits: x.digits, proj: x.proj, lo: x.q(0.1), hi: x.q(0.9), over: Number.isFinite(line) ? x.over(line) : null,
        l5: p.recent[k][0], l10: p.recent[k][1], season: p.recent[k][2], min: nbaProjection(p, "min", ctx).proj, name: p.name, team: p.team };
    });
}
function nbaRender() {
  const d = nba.data, k = $("nba-stat").value, line = parseFloat($("nba-line").value);
  const rows = nbaRows();
  const ctx = nbaContext();
  for (const id of ["nba-venue", "nba-rest"]) $(id).disabled = ctx.next;
  const { key, dir } = nba.sort;
  rows.sort((a, b) => {
    const x = a[key], y = b[key];
    if (typeof x === "string") return dir * x.localeCompare(y);
    return dir * ((Number.isFinite(x) ? x : -1e9) - (Number.isFinite(y) ? y : -1e9));
  });
  $("nba-over-head").hidden = !Number.isFinite(line);
  $("nba-over-head").textContent = Number.isFinite(line) ? `P(over ${line})` : "P(over)";
  for (const th of document.querySelectorAll("#nba-table th[data-sort]"))
    th.setAttribute("aria-sort", th.dataset.sort === key ? (dir > 0 ? "ascending" : "descending") : "none");
  const body = $("nba-rows");
  body.replaceChildren();
  const shown = rows.slice(0, 150);
  for (const r of shown) {
    const tr = make("tr", null, body);
    tr.tabIndex = 0;
    tr.dataset.id = r.p.id;
    if (nba.selected === r.p.id) tr.className = "selected";
    const nameCell = make("td", null, tr);
    make("span", r.p.name, nameCell, "pf-name");
    make("td", r.next ? r.next.team : r.p.team, tr);
    make("td", r.next ? gameText(r.next) : ctx.next || !ctx.opp ? "—" : "vs " + ctx.opp, tr);
    make("td", fmt(r.proj), tr, "num strong");
    make("td", Number.isFinite(r.lo) ? `${fmt(r.lo, r.digits)}–${fmt(r.hi, r.digits)}` : "—", tr, "num muted");
    if (Number.isFinite(line)) make("td", pct(r.over), tr, "num");
    make("td", fmt(r.l5), tr, "num");
    make("td", fmt(r.l10), tr, "num");
    make("td", fmt(r.season), tr, "num");
    make("td", fmt(r.min), tr, "num");
    make("td", statusText(r.p, d, ctx), tr, "pf-status");
    const open = () => { nba.selected = r.p.id; nbaDetail(r.p); for (const x of body.querySelectorAll("tr.selected")) x.className = ""; tr.className = "selected"; };
    tr.onclick = open;
    tr.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } };
  }
  $("nba-count").textContent = `Showing ${shown.length} of ${rows.length} active players · ${d.labels[k]} · select a row for the full stat line.`;
  if (nba.selected) {
    const p = d.players.find((x) => x.id === nba.selected);
    if (p) nbaDetail(p);
  }
}
function nbaDetail(p) {
  const d = nba.data, ctx = nbaContext(), box = $("nba-detail");
  box.hidden = false;
  box.replaceChildren();
  const head = make("div", null, box, "pf-detailhead");
  make("h2", p.name, head);
  const close = make("button", "Close", head);
  close.type = "button";
  close.onclick = () => { box.hidden = true; nba.selected = null; nbaRender(); };
  const n = ctx.next ? p.next : null;
  const ctxText = n ? "next game " + gameText(n) : [ctx.opp ? "vs " + ctx.opp : "vs average opponent", ctx.home === null ? "venue unknown" : ctx.home ? "home" : "away",
    ctx.restDays === null ? "rest unknown" : ctx.restDays === 1 ? "back-to-back" : ctx.restDays - 1 + "+ days off"].join(" · ");
  make("p", `${p.team} · last game ${p.last_date} · ${p.season_games} games this season · ${ctxText}`, box);
  const st = statusText(p, d, ctx);
  if (n && n.out) make("p", "Listed as " + n.status.toLowerCase() + ", so there is no projection for this game.", box, "pf-warn");
  else if (st) make("p", (n ? "" : "Availability signal: ") + st + ". Projections assume he plays.", box, "pf-warn");
  const t = make("table", null, box, "pf-table");
  const hr = make("tr", null, make("thead", null, t));
  for (const h of ["Statistic", "Projection", "50% range", "80% range", "Last 5", "Last 10", "Season"]) make("th", h, hr);
  const body = make("tbody", null, t);
  for (const k of d.targets) {
    const x = nbaProjection(p, k, ctx), span = (a, b) => (x.proj === null ? "—" : `${fmt(x.q(a), x.digits)}–${fmt(x.q(b), x.digits)}`);
    tableRow(body, [d.labels[k], fmt(x.proj), span(0.25, 0.75), span(0.1, 0.9), fmt(p.recent[k][0]), fmt(p.recent[k][1]), fmt(p.recent[k][2])]);
  }
  make("p", (n ? "Ranges come from how widely results scattered around past projections like this one." : "Ranges are empirical: they come from out-of-sample errors of similar-sized projections in the last two seasons.") + " Combination stats are sums of the component projections.", box, "pf-hint");
}
// v0.21.42: average miss on past games, replayed in order with who was really out (docs/RELEASE_v0.21.50.md).
// [statistic, simpler model, next-game model]
const NEXT_TEST = { note: "Average miss on 1,545 past games (November 18, 2025 to December 22, 2026), replayed in order, using each game’s last injury report before tip-off and only players who played.", rows: [["min", 4.9, 4.38], ["pts", 4.56, 4.36], ["reb", 1.87, 1.81], ["ast", 1.33, 1.29], ["fg3m", 0.89, 0.87], ["pra", 5.97, 5.63]] };
function nextValidation(d, box) {
  make("h3", "Next-game model", box);
  make("p", NEXT_TEST.note, box);
  const t = make("table", null, box, "pf-table");
  const hr = make("tr", null, make("thead", null, t));
  for (const h of ["Statistic", "Average miss, simpler model", "Average miss, next-game model"]) make("th", h, hr);
  const body = make("tbody", null, t);
  for (const [k, a, b] of NEXT_TEST.rows) tableRow(body, [d.labels[k], fmt(a, 2), fmt(b, 2)]);
  make("h3", "Simpler model, used for other opponents", box);
}
function nbaValidation() {
  const d = nba.data, ev = d.evaluation, box = $("nba-validation-body");
  box.replaceChildren();
  if (nba.next) nextValidation(d, box);
  make("p", `Protocol: ${d.protocol}. Test seasons ${ev.seasons.join(", ")} (season = ending year; ${Math.max(...ev.seasons)} is the current, partial season). Every model is scored on the same appearances. The production model for each base stat was chosen as the lowest pooled MAE among EWMA, minutes × rate × opponent and Ridge, using these same folds, so the numbers carry a small selection effect.`, box);
  const t = make("table", null, box, "pf-table");
  const hr = make("tr", null, make("thead", null, t));
  for (const h of ["Statistic", "Model", "Appearances", "MAE", "RMSE", "MAE (20+ min)", "Bias", "vs Last 5"]) make("th", h, hr);
  const body = make("tbody", null, t);
  for (const k of d.targets) {
    const rows = ev.aggregate.filter((r) => r.target === k).sort((a, b) => a.mae - b.mae);
    const l5 = rows.find((r) => r.model === "Last 5");
    const prod = k in ev.chosen ? ev.chosen[k] : "Production (sum of components)";
    for (const r of rows) {
      const tr = tableRow(body, [d.labels[k], r.model + (r.model === prod ? " ★" : ""), r.n.toLocaleString(), fmt(r.mae, 3), fmt(r.rmse, 3),
        fmt(r.rotation_mae, 3), (r.bias >= 0 ? "+" : "") + fmt(r.bias, 3), l5 ? ((100 * (r.mae - l5.mae)) / l5.mae).toFixed(1) + "%" : "—"], r.model === prod ? "prod" : "");
      if (r !== rows[0]) tr.classList.add("sub");
    }
  }
  make("p", "★ = model used for projections. Gradient boosting is shown for comparison only. Negative “vs Last 5” means smaller error than a simple last-five-game average.", box, "pf-hint");
  make("h3", "Range coverage and line calibration", box);
  const t2 = make("table", null, box, "pf-table");
  const h2 = make("tr", null, make("thead", null, t2));
  for (const h of ["Statistic", "Test season", "Appearances", "80% range coverage", "50% range coverage", "Avg 80% width", "Brier (line)", "Brier (base rate)"]) make("th", h, h2);
  const b2 = make("tbody", null, t2);
  for (const r of d.intervals) tableRow(b2, [d.labels[r.target], r.season, r.n.toLocaleString(), pct(r.coverage_80), pct(r.coverage_50), fmt(r.mean_width_80), fmt(r.line_calibration?.brier, 4), fmt(r.line_calibration?.climatology_brier, 4)]);
  make("p", "Ranges are fit on the previous season and tested on the next one. The line test puts a half-point line just above each projection and scores P(over). Lower Brier is better. A result close to the base rate means a probability at a line near the projection is close to a coin flip. That is expected, and it is not evidence of an edge.", box, "pf-hint");
}
async function initNBA() {
  const d = await getJSON("model/nba_player_forecast_results.json", "NBA projections are not available right now. Check back soon.");
  nba.data = d;
  // v0.21.42: optional, so the older projections still show if the next-game file is missing.
  nba.next = await getJSON("model/nba_next_results.json", "").catch(() => null);
  if (!MODEL().attachNext(d, nba.next)) { $("nba-opp").options[0].remove(); $("nba-opp").value = "avg"; }
  const stat = $("nba-stat");
  for (const k of d.targets) stat.add(new Option(d.labels[k], k));
  stat.value = "pts";
  const teams = Object.keys(d.teams).sort();
  for (const t of teams) { $("nba-team").add(new Option(t, t)); $("nba-opp").add(new Option("vs " + t, t)); }
  const params = new URLSearchParams(location.search);
  if (params.get("team") && d.teams[params.get("team")]) $("nba-team").value = params.get("team");
  // A link to the team's real next game shows that game; any other opponent is a what-if.
  const isNext = (nba.next?.games || []).some((g) => [g.home, g.away].includes(params.get("team")) && [g.home, g.away].includes(params.get("opp")) && g.first_for.length === 2);
  if (params.get("opp") && d.teams[params.get("opp")] && !isNext) $("nba-opp").value = params.get("opp");
  if (["0", "1"].includes(params.get("home"))) $("nba-venue").value = params.get("home");
  for (const id of ["nba-search", "nba-stat", "nba-team", "nba-opp", "nba-venue", "nba-rest", "nba-line"]) $(id).addEventListener("input", nbaRender);
  for (const th of document.querySelectorAll("#nba-table th[data-sort]")) {
    th.tabIndex = 0;
    const go = () => { const key = th.dataset.sort; nba.sort = { key, dir: nba.sort.key === key ? -nba.sort.dir : key === "name" || key === "team" ? 1 : -1 }; nbaRender(); };
    th.onclick = go;
    th.onkeydown = (e) => { if (e.key === "Enter") go(); };
  }
  statusBySport.NBA = `${d.players.length} players active in the last ${d.active_days} days · data through ${d.data_through} · model ${d.model_version} · generated ${new Date(d.generated_at).toLocaleString()}`;
  if (nba.next) statusBySport.NBA = `Next-game projections updated ${new Date(nba.next.generated_at).toLocaleString()} · games through ${nba.next.data_through} · injuries from ${nba.next.injury_report ? "the NBA’s official report where a game is on it, otherwise ESPN" : "ESPN"}`;
  nbaRender();
  nbaValidation();
}

/* ---------------- NFL: every stat is for the coming week when nfl_yards.py covers it ---------------- */
let nfl;
const POSITION = { WR: "wide receivers", TE: "tight ends", RB: "running backs" };
const statName = (k) => k.replaceAll("_", " ");
function nflDraw() {
  const q = $("search").value.toLowerCase(), k = $("metric").value;
  const a = nfl.profiles.filter((p) => p.metric === k && (p.name + " " + p.team).toLowerCase().includes(q)).sort((a, b) => a.name.localeCompare(b.name));
  const up = nfl.upcoming && nfl.upcoming.metrics.includes(k) ? nfl.upcoming : null;
  if (up) a.sort((x, y) => y.estimate - x.estimate);
  $("nfl-hint").textContent = up ? `Week ${up.week} projections. ${up.note}${k === "receptions" ? " Tight ends use recent box scores only." : ""}` : "Next recorded game, from box scores only. No opponent, injury or role information.";
  $("nfl-opp-head").hidden = !up;
  $("nfl-pos-head").hidden = !up;
  $("profiles").replaceChildren();
  for (const p of a.slice(0, 100)) tableRow($("profiles"), [p.name, ...(up ? [p.position || "—"] : []), p.team, ...(up ? [p.opponent] : []), p.season + " W" + p.week, fmt(p.estimate, 1), fmt(p.last5, 1)]);
  $("count").textContent = `Showing ${Math.min(100, a.length)} of ${a.length} records; search to narrow.`;
}
async function initNFL() {
  nfl = await getJSON("model/nfl_player_forecast_results.json", "NFL projections are not available right now. Check back soon.");
  const up = nfl.upcoming;
  statusBySport.NFL = (up ? `Projecting week ${up.week}${up.data_through ? `, using games through ${up.data_through}` : ""}. ` : "") + nfl.note + " Generated " + new Date(nfl.generated_at).toLocaleString();
  for (const x of nfl.evaluation) {
    tableRow($("eval"), [statName(x.metric) + (x.group ? ", " + (POSITION[x.group] || x.group) : ""), x.n, fmt(x.mae, 2), fmt(x.baseline_mae, 2)]);
    if (![...$("metric").options].some((o) => o.value === x.metric)) $("metric").add(new Option(statName(x.metric), x.metric));
  }
  $("search").oninput = nflDraw;
  $("metric").onchange = nflDraw;
  nflDraw();
}

/* ---------------- page ---------------- */
const loaded = {}, statusBySport = {};
async function show(sport) {
  for (const b of document.querySelectorAll("[data-sport]")) b.setAttribute("aria-pressed", String(b.dataset.sport === sport));
  $("nba").hidden = sport !== "NBA";
  $("nfl").hidden = sport !== "NFL";
  $("eyebrow").textContent = sport + " / PLAYER PROJECTIONS";
  $("title").textContent = sport === "NBA" ? "NBA player projections" : "NFL player projections";
  $("subtitle").textContent = sport === "NBA" ? "Points, rebounds, assists, combos, threes, stocks and minutes, assuming the player appears." : "Passing, rushing and receiving for the coming week, assuming the player plays.";
  const u = new URL(location.href);
  u.searchParams.set("sport", sport);
  history.replaceState(null, "", u);
  try {
    if (!loaded[sport]) { $("status").textContent = "Loading…"; await (sport === "NBA" ? initNBA() : initNFL()); loaded[sport] = true; }
    $("status").textContent = statusBySport[sport] || "";
  } catch (e) { $("status").textContent = e.message; }
}
for (const b of document.querySelectorAll("[data-sport]")) b.onclick = () => !b.disabled && show(b.dataset.sport);
show(new URLSearchParams(location.search).get("sport") === "NFL" ? "NFL" : "NBA");
