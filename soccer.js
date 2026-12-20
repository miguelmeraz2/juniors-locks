"use strict";
/* v0.21.16 La Liga page, v0.21.17 shared by every soccer league page. The page's <body> names the
   league (data-league, data-name); this reads model/<league>_results.json (model/soccer.py).
   Display only: every probability shown here is computed in Python; this file formats it. */
const $ = (id) => document.getElementById(id);
let R = null;
const LEAGUE = document.body.dataset.league || "laliga";
const LEAGUE_NAME = document.body.dataset.name || "La Liga";
const LEAN = 0.03; // a market is a "lean" when the model beats the Kalshi ask by 3¢+ after the fee
const BIG = 0.10; // v0.21.17: a gap this big usually means the model is missing news (injuries, form), so it is not a play
function el(tag, txt, parent, cls) {
  const e = document.createElement(tag);
  if (txt !== null && txt !== undefined) e.textContent = txt;
  if (cls) e.className = cls;
  if (parent) parent.append(e);
  return e;
}
const pct = (x, d = 0) => (Number.isFinite(x) ? (x * 100).toFixed(d) + "%" : "—");
const cents = (x) => (Number.isFinite(x) ? Math.round(x * 100) + "¢" : "—");
const edgeTxt = (x) => (Number.isFinite(x) ? (x >= 0 ? "+" : "−") + Math.abs(x * 100).toFixed(1) + "¢" : "—");
const day = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
const shortDay = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
const kickoffTxt = (iso) => new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
// "Man United" -> "MU", "Barcelona" -> "BAR" (so Man United and Man City don't both read "MAN")
const abbr = (name) => {
  const w = String(name).split(/\s+/).map((x) => x.replace(/[^A-Za-zÀ-ÿ]/g, "")).filter(Boolean);
  return (w.length > 1 ? w.slice(0, 3).map((x) => x[0]).join("") : (w[0] || "").slice(0, 3)).toUpperCase();
};

// v0.21.19 team crests from ESPN's logo CDN (the same source as the NFL, NBA and college football cards),
// keyed by the club names model/soccer.py uses. Every id was checked against the image it serves.
// A club that isn't listed, or an image that fails to load, falls back to the letter badge.
const ESPN_IDS = {
  // La Liga
  "FC Barcelona": 83, "Real Madrid CF": 86, "Club Atlético de Madrid": 1068, "Villarreal CF": 102,
  "Real Betis Balompié": 244, "Athletic Club": 93, "RC Celta de Vigo": 85, "Sevilla FC": 243,
  "Real Sociedad de Fútbol": 89, "Deportivo Alavés": 96, "Rayo Vallecano de Madrid": 101,
  "RCD Espanyol de Barcelona": 88, "Valencia CF": 94, "Elche CF": 3751, "Levante UD": 1538,
  "CA Osasuna": 97, "RC Deportivo La Coruña": 90, "Getafe CF": 2922, "Real Racing Club de Santander": 87,
  "Málaga CF": 99, "Girona FC": 9812, "RCD Mallorca": 84, "Real Valladolid CF": 95, "UD Las Palmas": 98,
  "CD Leganés": 17534, "Real Oviedo": 92, "Cádiz CF": 3842, "UD Almería": 6832, "Granada CF": 3747,
  // Premier League
  "Arsenal FC": 359, "Aston Villa FC": 362, "AFC Bournemouth": 349, "Brentford FC": 337,
  "Brighton & Hove Albion FC": 331, "Chelsea FC": 363, "Coventry City FC": 388, "Crystal Palace FC": 384,
  "Everton FC": 368, "Fulham FC": 370, "Hull City AFC": 306, "Ipswich Town FC": 373, "Leeds United FC": 357,
  "Liverpool FC": 364, "Manchester City FC": 382, "Manchester United FC": 360, "Newcastle United FC": 361,
  "Nottingham Forest FC": 393, "Sunderland AFC": 366, "Tottenham Hotspur FC": 367, "West Ham United FC": 371,
  "Wolverhampton Wanderers FC": 380, "Burnley FC": 379, "Leicester City FC": 375, "Southampton FC": 376,
  "Sheffield United FC": 398, "Luton Town FC": 301,
};
const logoUrl = (full) => (ESPN_IDS[full] ? "https://a.espncdn.com/i/teamlogos/soccer/500/" + ESPN_IDS[full] + ".png" : null);
function teamLogo(full, short, parent, cls) {
  const badge = () => { const b = document.createElement("div"); b.className = cls + " fallback"; b.textContent = abbr(short); return b; };
  const url = logoUrl(full);
  if (!url) { parent.append(badge()); return; }
  const i = el("img", null, parent, cls + " ll-logo");
  i.alt = ""; i.loading = "lazy"; i.decoding = "async";
  i.onerror = () => i.replaceWith(badge());
  i.src = url;
}

function pickLine(u) {
  const m = u.model;
  const opts = [[u.home_short, m.home], ["Draw", m.draw], [u.away_short, m.away]].sort((a, b) => b[1] - a[1]);
  const [who, p] = opts[0];
  return (who === "Draw" ? "Our pick: Draw, " : "Our pick: " + who + " to win, ") + pct(p) + " · expected " + m.xg_home.toFixed(1) + "–" + m.xg_away.toFixed(1);
}

function card(parent, u) {
  const c = el("article", null, parent, "game ll-card");
  c.id = "m-" + (u.event_ticker || u.date + u.home).replace(/[^A-Za-z0-9-]/g, "");
  const meta = el("div", null, c, "meta");
  el("span", (u.kickoff ? kickoffTxt(u.kickoff) : day(u.date)) + (u.round ? " · " + u.round : ""), meta);
  if (u.event_ticker) {
    const a = el("a", "Kalshi ↗", meta);
    a.href = u.url; a.target = "_blank"; a.rel = "noopener";
  } else el("span", "Not listed on Kalshi yet", meta);
  const m = u.model;
  const fav = Math.max(m.home, m.draw, m.away);
  const row = (full, name, p, xg, tag) => {
    const r = el("div", null, c, "team");
    teamLogo(full, name, r, "logo");
    const n = el("div", name, r, "teamname");
    el("span", tag + " · expected goals " + xg.toFixed(2), n, "ll-xg");
    el("div", pct(p), r, "score" + (p === fav ? " fav" : ""));
  };
  row(u.home, u.home_short, m.home, m.xg_home, "Home");
  const dr = el("div", null, c, "ll-draw");
  el("span", "Draw", dr); el("b", pct(m.draw), dr);
  row(u.away, u.away_short, m.away, m.xg_away, "Away");
  const body = el("div", null, c, "cdl-body");
  const bar = el("div", null, body, "probbar");
  el("span", null, bar).style.width = pct(m.home, 2);
  el("span", null, bar, "ll-mid").style.width = pct(m.draw, 2);
  el("span", null, bar).style.width = pct(m.away, 2);
  el("div", pickLine(u), body, "ll-pick");
  const facts = el("div", null, body, "cdl-facts");
  const fact = (k, v) => { const d = el("div", null, facts); el("span", k, d); el("strong", v, d); };
  fact("Most likely score", m.scores[0][0] + " (" + pct(m.scores[0][1]) + ")");
  fact("Over 2.5 goals", pct(m.over["2.5"]));
  fact("Both teams score", pct(m.btts));
  el("div", "Exact score", body, "sectionlabel").style.marginTop = "12px";
  const chips = el("div", null, body, "cdl-chips");
  for (const [k, v] of m.scores) { const s = el("span", null, chips, "cdl-chip"); s.append(k + " "); el("b", pct(v), s); }
  if (u.started) el("p", "This match has kicked off, so Kalshi’s prices are in-play. Edges are hidden because a pregame model can’t be compared with live prices.", body, "pf-warn");
  if (u.markets && u.markets.length) {
    el("div", "Model vs Kalshi", body, "sectionlabel").style.marginTop = "12px";
    const t = el("table", null, body, "ll-mk");
    const hr = el("tr", null, el("thead", null, t));
    for (const h of ["Market", "Model", "Kalshi ask", "Edge after fee", ""]) el("th", h, hr);
    const tb = el("tbody", null, t);
    for (const r of u.markets) {
      const tr = el("tr", null, tb);
      el("td", r.label, tr);
      el("td", pct(r.model, 1), tr);
      el("td", cents(r.ask), tr);
      el("td", u.started ? "in play" : edgeTxt(r.edge), tr, Number.isFinite(r.edge) ? (r.edge >= LEAN ? "pos" : "neg") : "neg");
      const td = el("td", null, tr);
      if (Number.isFinite(r.edge)) {
        const tag = r.edge >= BIG ? ["Check news", " big"] : r.edge >= LEAN ? ["Lean", " lean"] : ["Pass", ""];
        el("span", tag[0], td, "ll-tag" + tag[1]);
      }
    }
  } else el("p", "No Kalshi prices for this match yet. Spread, total and both-teams-score prices load for matches in the next 3 days.", body, "pf-hint");
  const notes = [];
  for (const [side, name] of [["home", u.home_short], ["away", u.away_short]])
    if (u.known && u.known[side] === false) notes.push(name + " has no matches in the data, so it gets the promoted-team rating.");
  for (const n of notes) el("p", n, body, "pf-warn");
  return c;
}

function renderBest(list) {
  const box = $("ll-best");
  box.replaceChildren();
  const head = el("div", null, box, "picks-head");
  el("h2", "Best plays", head);
  el("span", "Model beats the Kalshi ask by " + Math.round(LEAN * 100) + "¢+ after the fee", head);
  const rows = [], big = [];
  // One play per match (its biggest edge), like the other sports' Best plays boxes.
  for (const u of list) {
    const ok = (u.markets || []).filter((r) => Number.isFinite(r.edge) && r.edge >= LEAN);
    const top = ok.filter((r) => r.edge < BIG).sort((a, b) => b.edge - a.edge)[0];
    if (top) rows.push({ u, r: top });
    if (ok.some((r) => r.edge >= BIG)) big.push(u);
  }
  rows.sort((a, b) => b.r.edge - a.r.edge);
  const bigNote = () => {
    if (big.length) el("p", "Not listed as plays: " + big.map((u) => u.home_short + " vs " + u.away_short).join(", ") +
      ". The model and Kalshi differ by 10¢ or more there. A gap that big usually means the model is missing something it can’t see, like injuries or a team riding luck, so check the news before trusting it.", box, "pf-warn");
  };
  if (!rows.length) {
    el("p", big.length ? "No plays right now apart from the large gaps below." : "No plays right now. The model and Kalshi agree within 3¢ on every priced market, so there is no edge to bet.", box, "empty");
    bigNote();
    return;
  }
  const wrap = el("div", null, box, "picks-wrap");
  const t = el("table", null, wrap, "picks-table");
  const hr = el("tr", null, el("thead", null, t));
  for (const [x, c] of [["Match", ""], ["Bet", ""], ["Model", "num"], ["Kalshi ask", "num"], ["Edge after fee", "num"]]) el("th", x, hr, c);
  const tb = el("tbody", null, t);
  for (const { u, r } of rows.slice(0, 8)) {
    const tr = el("tr", null, tb);
    const td = el("td", null, tr);
    const a = el("a", u.home_short + " vs " + u.away_short, td, "picks-game");
    a.href = "#m-" + (u.event_ticker || "").replace(/[^A-Za-z0-9-]/g, "");
    el("small", shortDay(u.date), td);
    el("td", r.label, tr, "picks-side");
    el("td", pct(r.model, 1), tr, "num");
    el("td", cents(r.ask), tr, "num");
    el("td", edgeTxt(r.edge), tr, "num");
  }
  el("p", "One play per match. The model hasn’t been tested against Kalshi prices yet, and it knows nothing about team news, so treat these as leans and size them small.", box, "picks-note");
  bigNote();
}

function renderMatches() {
  const q = $("ll-search").value.trim().toLowerCase();
  const list = R.upcoming.filter((u) => !q || (u.home + " " + u.away + " " + u.home_short + " " + u.away_short).toLowerCase().includes(q));
  renderBest(list);
  const box = $("ll-list");
  box.replaceChildren();
  $("ll-count").textContent = list.length + " match" + (list.length === 1 ? "" : "es") + " in the next 14 days";
  if (!list.length) { el("p", "No " + LEAGUE_NAME + " matches in the next 14 days.", box, "empty"); return; }
  let cur = null, grid = null;
  for (const u of list) {
    if (u.date !== cur) {
      cur = u.date;
      const h = el("div", null, box, "dayhead");
      el("h2", day(u.date), h);
      grid = el("div", null, box, "ll-grid");
    }
    card(grid, u);
  }
}

function renderRatings() {
  const tb = $("rt-rows");
  tb.replaceChildren();
  for (const t of R.teams) {
    const tr = el("tr", null, tb);
    el("td", t.rank, tr, "muted");
    { const td = el("td", null, tr, "pf-name"); const w = el("span", null, td, "ll-teamcell"); teamLogo(t.team, t.short, w, "ll-logo-sm"); el("span", t.short, w); }
    el("td", (t.rating >= 0 ? "+" : "−") + Math.abs(t.rating).toFixed(2), tr, "num strong");
    el("td", t.xgf.toFixed(2), tr, "num");
    el("td", t.xga.toFixed(2), tr, "num");
    el("td", pct(t.vs_avg.home), tr, "num");
    el("td", t.played, tr, "num");
    el("td", t.w + "-" + t.d + "-" + t.l, tr, "num");
    el("td", t.gf + ":" + t.ga, tr, "num");
    el("td", t.pts, tr, "num");
  }
  $("rt-note").textContent = "Rating = attack minus defence (log goals; 0 = league average). Goals per 90 are what the model expects against an average team. " +
    "“Win vs average” is the chance to beat an average team on a neutral field. The table columns (P, W-D-L, GF:GA, Pts) count only the " + R.season_games +
    " matches in our data this season, so they can be a few games short of the official table.";
}

function renderResults() {
  const tb = $("rs-rows");
  tb.replaceChildren();
  let hit = 0, n = 0;
  for (const g of R.results) {
    const tr = el("tr", null, tb);
    el("td", shortDay(g.date), tr, "muted");
    el("td", g.home_short + " vs " + g.away_short, tr, "pf-name");
    el("td", g.hg + "–" + g.ag, tr, "num strong");
    el("td", g.pre ? pct(g.pre.home) + " / " + pct(g.pre.draw) + " / " + pct(g.pre.away) : "—", tr, "num");
    const td = el("td", null, tr);
    if (g.pre) {
      const o = g.hg > g.ag ? "home" : g.hg === g.ag ? "draw" : "away";
      const call = Object.entries(g.pre).sort((a, b) => b[1] - a[1])[0][0];
      const ok = call === o;
      hit += ok; n++;
      el("span", (call === "draw" ? "Draw" : call === "home" ? g.home_short : g.away_short) + (ok ? " ✓" : " ✗"), td, ok ? "ll-hit" : "ll-miss");
    } else td.textContent = "—";
  }
  $("rs-note").textContent = "Pregame chances come from the walk-forward test: the model was refit each Monday on earlier matches only. " +
    "The model’s call was right in " + hit + " of " + n + " matches (" + pct(n ? hit / n : NaN) + "). Draws are hard to call, so the top pick is rarely a draw.";
}

function renderValidation() {
  const box = $("val-body");
  box.replaceChildren();
  const ev = R.evaluation;
  const block = (title, s) => {
    const c = el("div", null, box, "card");
    el("h2", title, c);
    if (!s || !s.n) { el("p", "Not enough matches yet.", c); return; }
    const g = el("div", null, c, "val-grid");
    const f = (k, v) => { const d = el("div", null, g); el("span", k, d); el("strong", v, d); };
    f("Matches", s.n.toLocaleString());
    f("Log loss (lower is better)", s.logloss.toFixed(3));
    f("No-model log loss", s.base_logloss.toFixed(3));
    f("Top pick right", pct(s.accuracy, 1));
    f("Brier score", s.brier.toFixed(3));
    f("Draws: predicted / actual", pct(s.draw_pred, 1) + " / " + pct(s.draw_rate, 1));
    if (s.calibration) {
      el("div", "Calibration (all three outcomes, by predicted chance)", c, "sectionlabel").style.marginTop = "12px";
      const t = el("table", null, c);
      const hr = el("tr", null, el("thead", null, t));
      for (const h of ["Predicted", "Count", "Avg predicted", "Happened"]) el("th", h, hr);
      const tb = el("tbody", null, t);
      for (const b of s.calibration) {
        const tr = el("tr", null, tb);
        el("td", b.bin, tr); el("td", b.n, tr); el("td", pct(b.predicted, 1), tr); el("td", pct(b.actual, 1), tr);
      }
    }
  };
  block("Walk-forward test since " + shortDay(ev.from) + ", " + ev.from.slice(0, 4), ev.all);
  block("This season only", ev.season);
  if (ev.sweep && ev.sweep.length) {
    const c = el("div", null, box, "card");
    el("h2", "Settings compared (same walk-forward test)", c);
    const t = el("table", null, c);
    const hr = el("tr", null, el("thead", null, t));
    for (const h of ["Half-life (days)", "Shrinkage", "Low-score fix", "Promoted prior", "Log loss", "Top pick right"]) el("th", h, hr);
    const tb = el("tbody", null, t);
    for (const s of ev.sweep) {
      const tr = el("tr", null, tb);
      const chosen = ["half_life", "ridge", "rho", "promoted_att"].every((k) => s[k] === R.params[k]);
      el("td", s.half_life + (chosen ? " (used)" : ""), tr);
      el("td", s.ridge, tr); el("td", s.rho, tr); el("td", s.promoted_att ? "yes" : "no", tr);
      el("td", s.logloss.toFixed(4), tr); el("td", pct(s.accuracy, 1), tr);
    }
  }
  const c = el("div", null, box, "card");
  el("h2", "How the model works", c);
  const ul = el("ul", null, c);
  for (const li of [
    "Each team has an attack and a defence rating. Expected goals = league average × attack × the opponent’s defence, with a home boost of " + pct(Math.exp(R.params.home) - 1) + ".",
    "Goals are Poisson" + (R.params.rho ? ", with the Dixon-Coles fix for 0-0, 1-0, 0-1 and 1-1 scores" : " (the Dixon-Coles low-score fix was tested and didn’t help, so it’s off)") + ". Older matches count less (half-life " + R.params.half_life + " days).",
    "Ratings are pulled toward average, and teams new to the " + LEAGUE_NAME + " start below average, so a few results don’t swing them too far.",
    "Edges compare the model with Kalshi’s ask price after Kalshi’s taker fee. It knows nothing about lineups, injuries or rotation.",
    "This season: " + (R.src_counts.openfootball || 0) + " scores from openfootball and " + (R.src_counts.kalshi || 0) + " from Kalshi’s settled correct-score markets.",
  ]) el("li", li, ul);
  if (R.errors && R.errors.length) {
    el("div", "Notes from the last refresh", c, "sectionlabel").style.marginTop = "10px";
    const ul2 = el("ul", null, c);
    for (const e of R.errors.slice(0, 8)) el("li", e, ul2, "pf-hint");
  }
}

function show(view) {
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", String(b.dataset.view === view));
  for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.id !== view;
  history.replaceState(null, "", "#" + view);
}

async function load() {
  try {
    const r = await fetch("model/" + LEAGUE + "_results.json", { cache: "no-store" });
    if (!r.ok) throw Error("No " + LEAGUE_NAME + " results yet. Run bash refresh_" + LEAGUE + ".command, then reload.");
    const d = await r.json();
    if (d.schema_version !== 1 || !Array.isArray(d.teams) || !Array.isArray(d.upcoming) || !d.evaluation) throw Error("Invalid " + LEAGUE_NAME + " results file.");
    R = d;
  } catch (e) {
    $("status").textContent = e.message;
    return;
  }
  const ev = R.evaluation.all;
  $("status").textContent = `${R.games.toLocaleString()} matches · results through ${shortDay(R.data_through)} · walk-forward log loss ${ev.logloss.toFixed(3)} (no model ${ev.base_logloss.toFixed(3)}) · built ${new Date(R.generated_at).toLocaleString()}`;
  $("ll-search").oninput = renderMatches;
  renderMatches(); renderRatings(); renderResults(); renderValidation(); renderParlay();
}

// v0.21.18: parlay builder over every Kalshi market listed for upcoming matches (result,
// winning margin, total goals, both teams to score), both sides of each.
function renderParlay() {
  const root = $("pb-root");
  if (!root || !window.JLParlayBuilder) return;
  root.replaceChildren();
  const PB = window.JLParlayBuilder;
  PB.mount(root, {
    sport: LEAGUE_NAME,
    legs: () => PB.fromSoccer(R),
    empty: "No upcoming " + LEAGUE_NAME + " matches with Kalshi prices. Run bash refresh_" + LEAGUE + ".command.",
    note: "Each leg’s chance is Kalshi’s price nudged 10% toward the goals model, because Kalshi beat every model we backtested. Both sides of each market are used (for example Under 2.5 goals).",
  });
}

for (const b of document.querySelectorAll("[data-view]")) b.onclick = () => show(b.dataset.view);
show(["matches", "ratings", "results", "parlay", "validation"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "matches");
load();
