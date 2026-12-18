"use strict";
const $ = (id) => document.getElementById(id),
  routes = {
    NFL: "football/nfl",
    NBA: "basketball/nba",
    NCAAF: "football/college-football",
  },
  files = { NFL: "nfl", NBA: "nba", NCAAF: "cfb" };
let sport = "NFL",
  week = true, // v0.21.5: open on the next 7 days so upcoming picks lead
  request = 0,
  slate = [],
  failures = [],
  forecasts = [],
  modelDate = "",
  teamData = null,
  playerCache = {};
const localDate = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shift = (s, n) => {
  let d = new Date(s + "T12:00:00");
  d.setDate(d.getDate() + n);
  return localDate(d);
};
const today = () => localDate(new Date());
const normalize = (s) =>
  String(s || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]/g, "");
function alias(s, k) {
  const x = normalize(s);
  return (
    (k === "NFL"
      ? { lar: "la", wsh: "was", jax: "jac" }
      : k === "NBA"
        ? {
            ny: "nyk",
            gs: "gsw",
            no: "nop",
            sa: "sas",
            utah: "uta",
            bkn: "bkn",
            bk: "bkn",
            wsh: "was",
          }
        : {})[x] || x
  );
}
function el(tag, txt, parent, cls) {
  const e = document.createElement(tag);
  if (txt !== null) e.textContent = txt;
  if (cls) e.className = cls;
  if (parent) parent.append(e);
  return e;
}
async function json(url) {
  const c = new AbortController(),
    t = setTimeout(() => c.abort(), 12000);
  try {
    const r = await fetch(url, { signal: c.signal, cache: "no-store" });
    if (!r.ok) throw Error("HTTP " + r.status);
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}
function parse(payload) {
  if (!Array.isArray(payload.events))
    throw Error("Schedule response missing events");
  return payload.events.flatMap((e) => {
    const c = e.competitions?.[0],
      a = c?.competitors?.find((x) => x.homeAway === "away"),
      h = c?.competitors?.find((x) => x.homeAway === "home");
    if (!a?.team || !h?.team || !Number.isFinite(Date.parse(e.date))) return [];
    return [
      {
        id: String(e.id),
        date: e.date,
        away: a,
        home: h,
        status:
          e.status?.type?.shortDetail ||
          e.status?.type?.description ||
          "Status unknown",
        state: e.status?.type?.state || "unknown",
        completed: e.status?.type?.completed === true,
        venue: c.venue?.fullName || "",
        neutral: c.neutralSite === true,
        venueKnown: typeof c.neutralSite === "boolean",
        seasonYear: e.season?.year,
        seasonType: e.season?.type,
        reference: marketReference(c),
        references: marketReferences(c),
        retrievedAt: new Date().toISOString(),
      },
    ];
  });
}
async function getDay(k, d) {
  const key = "edge-slate-v206:" + k + ":" + d;
  try {
    const p = await json(
      "https://site.api.espn.com/apis/site/v2/sports/" +
        routes[k] +
        "/scoreboard?dates=" +
        d.replaceAll("-", "") +
        "&limit=300" +
        (k === "NCAAF" ? "&groups=80" : ""),
    );
    const games = parse(p);
    try {
      localStorage.setItem(
        key,
        JSON.stringify({ games, at: new Date().toISOString() }),
      );
    } catch {}
    return { games };
  } catch (e) {
    try {
      const old = JSON.parse(localStorage.getItem(key));
      if (Array.isArray(old?.games))
        return {
          games: old.games.map((g) => ({ ...g, cached: true })),
          warning: d + " cached (" + new Date(old.at).toLocaleString() + ")",
        };
    } catch {}
    return { games: [], warning: d + " unavailable" };
  }
}
function teamMatches(p, t, k) {
  const fields =
    k === "NCAAF"
      ? [t.team.location, t.team.displayName, t.team.shortDisplayName]
      : [t.team.abbreviation];
  return fields.some((x) => x && alias(x, k) === alias(p, k));
}
function forecast(g, k) {
  if (
    g.state !== "pre" ||
    Date.parse(g.date) <= Date.now() ||
    !modelDate ||
    modelDate >= localDate(new Date(g.date))
  )
    return null;
  const generated = Date.parse(teamData?.generated_at);
  if (!Number.isFinite(generated) || generated >= Date.parse(g.date))
    return null;
  if (k === "NBA") return nbaForecast(g, teamData);
  if (k === "NCAAF") return cfbForecast(g, teamData);
  if (k !== "NFL") return null;
  const matches = forecasts.filter(
    (f) =>
      f.date === localDate(new Date(g.date)) &&
      teamMatches(f.away, g.away, k) &&
      teamMatches(f.home, g.home, k) &&
      Number.isFinite(f.away_score) &&
      Number.isFinite(f.home_score),
  );
  return matches.length === 1 ? matches[0] : null;
}
function nbaForecast(g, m) {
  // v0.21.10: when today's NBA picks file covers this game, show its projection so the
  // card and the model-vs-Kalshi strip agree. Same Ridge model, but it also knows which
  // teams played yesterday (from Kalshi's schedule) even if the game logs lag a day.
  const kx = window.JLKalshi && window.JLKalshi.get("NBA");
  const pk = kx && kx.game(g);
  if (pk && pk.model && Number.isFinite(pk.model.home_score) && Number.isFinite(pk.model.away_score))
    return { home_score: pk.model.home_score, away_score: pk.model.away_score, home_win_probability: pk.model.home_win, nba: true, picksFile: true };
  const z = m?.forecast_state;
  if (!z || g.neutral || g.seasonType !== 2) return null;
  const date = localDate(new Date(g.date));
  const days = (a, b) => (Date.parse(a) - Date.parse(b)) / 86400000;
  const horizon = days(date, m.latest_completed_game);
  if (horizon < 1 || horizon > 3) return null;
  function state(t) {
    const matches = z.teams.filter(
      (x) => normalize(x.team) === normalize(t.team.displayName),
    );
    if (matches.length !== 1) return null;
    const x = matches[0],
      rest = days(date, x.last_date);
    if (rest < 1 || !Number.isFinite(rest)) return null;
    return [...x.features, Math.min(14, rest), Number(rest === 1)];
  }
  const h = state(g.home),
    a = state(g.away);
  if (!h || !a) return null;
  const x = [...h, ...a];
  if (
    x.length !== 60 ||
    !x.every(Number.isFinite) ||
    z.scale.length !== 60 ||
    z.mean.length !== 60 ||
    z.coef.length !== 2
  )
    return null;
  const scores = z.coef.map((c, j) =>
    c.reduce(
      (v, w, i) => v + (w * (x[i] - z.mean[i])) / z.scale[i],
      z.intercept[j],
    ),
  );
  if (!scores.every((v) => Number.isFinite(v) && v > 0)) return null;
  const p =
    1 /
    (1 +
      Math.exp(-(z.logit_intercept + z.logit_coef * (scores[0] - scores[1]))));
  if (!Number.isFinite(p)) return null;
  return {
    home_score: scores[0],
    away_score: scores[1],
    home_win_probability: p,
    nba: true,
  };
}
function cfbForecast(g, m) {
  const z = m?.forecast_state;
  if (
    !z ||
    g.cached ||
    !g.venueKnown ||
    (g.seasonType !== 2 && g.seasonType !== 3) ||
    Number(g.seasonYear) !== z.season
  )
    return null;
  const date = new Date(g.date).toISOString().slice(0, 10),
    days = (a, b) => (Date.parse(a) - Date.parse(b)) / 86400000,
    horizon = days(date, m.latest_completed_game);
  // v0.21.10: bowls and the playoff (season type 3) come weeks after the last
  // regular-season game, so they get a 45-day horizon; regular season keeps 7.
  if (horizon < 1 || horizon > (g.seasonType === 3 ? 45 : 7)) return null;
  function state(t) {
    const matches = z.teams.filter(
      (x) => x.team_id === String(t.team.id) && teamMatches(x.team, t, "NCAAF"),
    );
    if (matches.length !== 1) return null;
    const x = matches[0],
      rest = days(date, x.last_date);
    if (!x.conference || rest < 1 || !Number.isFinite(rest) || x.games < 3)
      return null;
    return {
      // Rest capped at 14 days (a bye week), as in model/cfb_picks.py: longer bowl layoffs
      // fall outside what the regular-season model was trained on.
      x: [...x.features, Math.min(rest, 14), x.games],
      conference: x.conference,
    };
  }
  const h = state(g.home),
    a = state(g.away);
  if (!h || !a) return null;
  const x = [
    ...h.x,
    ...a.x,
    Number(g.neutral),
    Number(h.conference === a.conference),
  ];
  if (
    x.length !== 32 ||
    !x.every(Number.isFinite) ||
    z.scale?.length !== 32 ||
    z.mean?.length !== 32 ||
    z.coef?.length !== 2 ||
    !z.scale.every((v) => Number.isFinite(v) && v > 0) ||
    !z.coef.every((c) => c.length === 32)
  )
    return null;
  const [margin, total] = z.coef.map((c, j) =>
    c.reduce(
      (v, w, i) => v + (w * (x[i] - z.mean[i])) / z.scale[i],
      z.intercept[j],
    ),
  );
  const home = (total + margin) / 2,
    away = (total - margin) / 2,
    p = 1 / (1 + Math.exp(-(z.logit_intercept + z.logit_coef * margin)));
  if (![home, away, p].every(Number.isFinite) || home < 0 || away < 0)
    return null;
  return {
    home_score: home,
    away_score: away,
    home_win_probability: p,
    cfb: true,
  };
}
function logo(t, p) {
  const url = t.team.logo;
  const fallback = () =>
    el("span", t.team.abbreviation || "?", p, "logo fallback");
  if (
    typeof url !== "string" ||
    !/^https:\/\/(?:[a-z0-9-]+\.)*espncdn\.com\//i.test(url)
  ) {
    fallback();
    return;
  }
  const i = el("img", null, p, "logo");
  i.src = url;
  i.alt = "";
  i.loading = "lazy";
  i.onerror = () => {
    const f = document.createElement("span");
    f.className = "logo fallback";
    f.textContent = t.team.abbreviation || "?";
    i.replaceWith(f);
  };
}
function row(t, p, value) {
  const r = el("div", null, p, "team");
  logo(t, r);
  const n = el("div", null, r, "teamname");
  el("div", t.team.displayName || t.team.name || t.team.abbreviation, n);
  el(
    "div",
    t.records?.find((x) => x.type === "total")?.summary || "",
    n,
    "record",
  );
  el("div", value, r, "score");
}
let nbaProjections = null;
function nbaTeamKey(d, t) {
  const keys = Object.keys(d.teams).filter((x) => alias(x, "NBA") === alias(t.team.abbreviation, "NBA"));
  return keys.length === 1 ? keys[0] : null;
}
// v0.21.1: matchup-specific NBA projections, conditional on each player appearing.
async function nbaAnalyzer(g, box) {
  box.replaceChildren();
  el("p", "Loading NBA player projections…", box);
  try {
    if (!nbaProjections)
      nbaProjections = json("model/nba_player_forecast_results.json").catch((e) => {
        nbaProjections = null;
        throw e;
      });
    const d = await nbaProjections, M = window.JLNbaPlayers;
    box.replaceChildren();
    if (g.state !== "pre" || Date.parse(g.date) <= Date.now()) {
      el("p", "Player projections are only shown before tip-off. They are not recomputed after the game starts.", box);
      return;
    }
    const day = M.easternDate(g.date),
      horizon = (Date.parse(day) - Date.parse(d.data_through)) / 86400000;
    if (!(horizon >= 1 && horizon <= 7)) {
      el("p", `Player projections need data from within 7 days of tip-off. Local data runs through ${d.data_through}; refresh NBA players and projections.`, box);
      return;
    }
    const keys = { away: nbaTeamKey(d, g.away), home: nbaTeamKey(d, g.home) };
    el("p", `Projections assume each player plays. Rosters are each player’s last recorded team, not confirmed lineups. Data through ${d.data_through} · ${d.model_version}.`, box);
    for (const side of ["away", "home"]) {
      const t = g[side], own = keys[side], opp = keys[side === "away" ? "home" : "away"];
      el("h3", t.team.displayName, box);
      const list = own ? d.players.filter((p) => p.team === own) : [];
      if (!list.length) {
        el("p", "No active local player records for this team.", box);
        continue;
      }
      const home = g.neutral ? null : side === "home" ? 1 : 0;
      const rows = list.map((p) => {
        const ctx = { opp, home, restDays: M.restDays(p, day) };
        const v = Object.fromEntries(["min", "pts", "reb", "ast", "fg3m", "pra"].map((k) => [k, M.project(d, p, k, ctx)]));
        return { p, v, lo: M.quantile(d, "pts", v.pts, 0.1), hi: M.quantile(d, "pts", v.pts, 0.9) };
      }).sort((a, b) => (b.v.min ?? 0) - (a.v.min ?? 0));
      const table = el("table", null, box, "pa-table"), hr = el("tr", null, el("thead", null, table));
      const optional = new Set([3, 6]); // hidden on narrow screens
      ["Player", "MIN", "PTS", "PTS 80%", "REB", "AST", "3PM", "PRA", ""].forEach((h, i) => el("th", h, hr, optional.has(i) ? "opt" : ""));
      const body = el("tbody", null, table);
      for (const r of rows) {
        const tr = el("tr", null, body);
        el("td", r.p.name, tr);
        [fmt(r.v.min), fmt(r.v.pts), Number.isFinite(r.lo) ? `${fmt(r.lo, 0)}–${fmt(r.hi, 0)}` : "—", fmt(r.v.reb), fmt(r.v.ast), fmt(r.v.fg3m), fmt(r.v.pra)]
          .forEach((v, i) => el("td", v, tr, optional.has(i + 1) ? "opt" : ""));
        const lastGap = (Date.parse(d.data_through) - Date.parse(r.p.last_date)) / 86400000;
        el("td", r.p.games_missed > 0 ? `Missed ${r.p.games_missed}` : lastGap > 7 ? "Inactive 7d+" : "", tr, "flag");
      }
    }
    const a = el("a", "Open full projections, ranges and line comparison →", el("p", null, box));
    a.href = "player_forecast.html?sport=NBA" + (keys.home ? "&team=" + keys.home : "") + (keys.away ? "&opp=" + keys.away : "") + (g.neutral ? "" : "&home=1");
  } catch (e) {
    box.replaceChildren();
    el("p", "NBA projections unavailable. Run: bash refresh_all.command --only nba-player-forecast --offline", box);
  }
}
async function players(g, k, box) {
  if (k === "NBA") return nbaAnalyzer(g, box);
  box.replaceChildren();
  el("p", "Loading local player history…", box);
  try {
    if (!playerCache[k])
      playerCache[k] = json(
        "model/" + files[k] + "_players_results.json",
      ).catch((e) => {
        delete playerCache[k];
        throw e;
      });
    const d = await playerCache[k];
    box.replaceChildren();
    el(
      "p",
      "Last 10 recorded values for players whose last recorded team matches this matchup. Not a confirmed roster or a game-specific forecast.",
      box,
    );
    const matchDate = localDate(new Date(g.date));
    if (g.state !== "pre" || Date.parse(g.date) <= Date.now()) {
      el(
        "p",
        "Historical matchup player summaries are not shown here to avoid using later records.",
        box,
      );
      return;
    }
    const search = el("input", null, box, "playersearch");
    search.type = "search";
    search.placeholder = "Search matchup players…";
    search.setAttribute("aria-label", "Search matchup players");
    search.oninput = () => {
      const q = normalize(search.value);
      for (const r of box.querySelectorAll("tbody tr"))
        r.hidden = !normalize(r.dataset.player).includes(q);
    };
    for (const t of [g.away, g.home]) {
      el("h3", t.team.displayName, box);
      const list = d.players
        .filter(
          (p) =>
            !String(p.id).startsWith("-") &&
            p.name.trim().toLowerCase() !== "team" &&
            teamMatches(p.team, t, k),
        )
        .sort((a, b) => a.name.localeCompare(b.name));
      if (!list.length) {
        el("p", "No matching local player records.", box);
        continue;
      }
      const table = el("table", null, box);
      const hr = el("tr", null, el("thead", null, table));
      for (const v of ["Player", "Metric", "Mean", "N"]) el("th", v, hr);
      const body = el("tbody", null, table);
      for (const p of list) {
        const metric =
          k === "NBA"
            ? "pts"
            : k === "NCAAF"
              ? p.role
              : {
                  QB: "passing_yards",
                  RB: "rushing_yards",
                  FB: "rushing_yards",
                  WR: "receiving_yards",
                  TE: "receiving_yards",
                }[p.position];
        if (!metric) continue;
        const vals = p.logs
          .slice(-10)
          .map((l) => l[metric])
          .filter(Number.isFinite);
        if (!vals.length) continue;
        const r = el("tr", null, body);
        r.dataset.player = p.name + " " + t.team.displayName;
        for (const v of [
          p.name.trim(),
          metric === "pts" ? "Points" : metric.replaceAll("_", " "),
          (vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(1),
          String(vals.length),
        ])
          el("td", v, r);
      }
    }
  } catch (e) {
    box.replaceChildren();
    el(
      "p",
      "Local player results unavailable. Copy your existing result files.",
      box,
    );
  }
}

function fmt(v, n = 1) {
  return Number.isFinite(v) ? v.toFixed(n) : "—";
}
// Display-only rounding: calculations and detailed model output retain full precision.
function half(v) {
  return Number.isFinite(v)
    ? (Math.sign(v) * Math.round(Math.abs(v) * 2)) / 2
    : null;
}
function halfText(v) {
  return Number.isFinite(v) ? String(half(v)) : "—";
}
function marketReferences(c) {
  return JLReference.parse(c);
}
function marketReference(c) {
  return marketReferences(c).find((o) => o.line) || null;
}
function moneyText(v) {
  return Number.isFinite(v) ? (v > 0 ? "+" : "") + v : "—";
}
function referencePanel(g, box) {
  const pre = g.state === "pre" && Date.parse(g.date) > Date.now();
  el("h3", "Reference market snapshots", box);
  el(
    "p",
    "Source: ESPN scoreboard · single feed; named providers are not independent connections.",
    box,
  );
  if (!pre || g.cached) {
    el("p", "Current reference data unavailable for this game.", box);
    return;
  }
  const rows = Array.isArray(g.references)
    ? g.references
    : g.reference
      ? [g.reference]
      : [];
  if (!rows.length) {
    el("p", "The schedule feed supplied no reference market data.", box);
    return;
  }
  const cov = JLReference.coverage(rows);
  el(
    "p",
    `${cov.providers} named provider(s) · spread ${cov.fields.line}/${cov.rows} · total ${cov.fields.total}/${cov.rows} · away ML ${cov.fields.awayML}/${cov.rows} · home ML ${cov.fields.homeML}/${cov.rows}`,
    box,
  );
  const t = el("table", null, box, "markettable"),
    hr = el("tr", null, el("thead", null, t));
  for (const v of [
    "Provider",
    "Spread",
    "Total",
    g.away.team.abbreviation + " ML",
    g.home.team.abbreviation + " ML",
  ])
    el("th", v, hr);
  const body = el("tbody", null, t);
  for (const o of [...rows].sort((a, b) =>
    a.provider.localeCompare(b.provider),
  )) {
    const r = el("tr", null, body);
    for (const v of [
      o.provider,
      o.line || "—",
      o.total ?? "—",
      moneyText(o.awayML),
      moneyText(o.homeML),
    ])
      el("td", String(v), r);
  }
  el(
    "p",
    "Retrieved " +
      (g.retrievedAt ? new Date(g.retrievedAt).toLocaleString() : "unknown") +
      " via ESPN. Provider update time is not verified; prices and availability may change. Missing fields are not inferred.",
    box,
  );
}
function predReady(k) {
  if (k === "NFL" && window.JLMarket && window.JLMarket.ready) return window.JLMarket.ready();
  if (k === "NCAAF" && window.JLCfb && window.JLCfb.ready) return window.JLCfb.ready();
  const kx = window.JLKalshi && window.JLKalshi.get(k);
  return kx ? kx.ready() : Promise.resolve();
}
function mountPick(slot, g, f, card) {
  const k = sport;
  const draw = () => {
    const p = window.JLPrediction.forSlate(g, k, f);
    slot.replaceChildren();
    if (!p) return;
    window.JLPrediction.banner(slot, p);
    // The big projected scores follow the same pick, so the card never shows two different winners.
    const sc = card.querySelectorAll(".team .score"),
      cap = card.querySelector(".caption");
    if (p.source === "blend" && Number.isFinite(p.awayScore) && Number.isFinite(p.homeScore) && sc.length === 2) {
      sc[0].textContent = fmt(p.awayScore);
      sc[1].textContent = fmt(p.homeScore);
      if (cap) cap.textContent = "Projected score · our pick (team model blended with the market)";
    } else if (cap && f) cap.textContent = "Projected score · team model alone (no market blend yet)";
  };
  draw();
  predReady(k).then(() => {
    if (k === sport) draw();
  });
}
function summaryPanel(g, f, card) {
  const panel = el("div", null, card, "probpanel");
  // v0.21.12: started or finished games show the final score and whether each pregame
  // model call (winner, spread, total) was right, instead of "Unavailable".
  if (g.state !== "pre" && window.JLResults) {
    let storage = null;
    try {
      storage = localStorage;
    } catch {}
    if (window.JLResults.panel(panel, g, sport, storage)) return;
  }
  const pre = g.state === "pre" && Date.parse(g.date) > Date.now();
  const ref = pre && !g.cached ? g.reference : null;
  // v0.21.15: every upcoming game leads with the site's own pick (model blended with the market).
  // The raw team model below is labelled as secondary so it is never mistaken for the pick.
  if (pre && window.JLPrediction) mountPick(el("div", null, panel, "pred-slot"), g, f, card);
  const linegrid = el("div", null, panel, "linegrid");
  const market = el("div", null, linegrid);
  el("div", "Reference market line", market, "sectionlabel");
  el("div", ref?.line || "Unavailable", market, "linevalue");
  if (ref) el("div", ref.provider + " via ESPN", market, "smallnote");
  const model = el("div", null, linegrid);
  el("div", "Team model alone · rounded", model, "sectionlabel");
  const margin = f ? f.home_score - f.away_score : null;
  const leader = margin > 0 ? g.home : g.away;
  el(
    "div",
    f
      ? half(margin) === 0
        ? "Even"
        : leader.team.abbreviation + " −" + halfText(Math.abs(margin))
      : "Unavailable",
    model,
    "linevalue",
  );
  el("div", "TEAM MODEL ALONE (NOT OUR PICK ON ITS OWN)", panel, "sectionlabel outlooklabel");
  if (!f) {
    el(
      "div",
      pre
        ? "No matching pregame model estimate"
        : "Pregame model not displayed",
      panel,
      "outlook unavailable",
    );
    return;
  }
  // v0.21.12: outlook (side + total) on the left, confidence tier on the right, same box.
  const orow = el("div", null, panel, "outlookrow"),
    omain = el("div", null, orow, "outlookmain");
  el(
    "div",
    (half(margin) === 0
      ? "Near even"
      : leader.team.displayName + " -" + halfText(Math.abs(margin))) +
      " · Total " + halfText(f.away_score + f.home_score),
    omain,
    "outlook",
  );
  if (window.JLConfidence && pre)
    window.JLConfidence.mount(el("div", null, orow, "conf-slot"), sport, g);
  const p = f.home_win_probability;
  const facts = el("div", null, omain, "facts");
  if (Number.isFinite(p) && p >= 0 && p <= 1)
    el(
      "span",
      g.away.team.abbreviation +
        " " +
        fmt((1 - p) * 100, 0) +
        "% · " +
        g.home.team.abbreviation +
        " " +
        fmt(p * 100, 0) +
        "% win probability",
      facts,
    );
  if (ref && Number.isFinite(ref.total))
    el("span", "Reference total: " + ref.total, facts);
  // v0.21.12: winner, spread and total calls against the market line (graded after the game).
  if (window.JLResults) window.JLResults.pregame(panel, g, sport, f);
}
function compareTable(box, g, rows) {
  const t = el("table", null, box, "compare");
  const head = el("tr", null, el("thead", null, t));
  for (const v of [
    "Statistic",
    g.away.team.abbreviation,
    g.home.team.abbreviation,
  ])
    el("th", v, head);
  const b = el("tbody", null, t);
  for (const row of rows) {
    const r = el("tr", null, b);
    for (const v of row) el("td", String(v), r);
  }
}
function findTeam(m, t, k) {
  return m?.teams?.find(
    (x) =>
      [
        t.team.displayName,
        t.team.location,
        t.team.shortDisplayName,
        t.team.name,
      ].some((n) => n && normalize(n) === normalize(x.team)) ||
      teamMatches(x.team, t, k),
  );
}
function breakdown(g, k, f, m, box) {
  el("h3", "01 / Matchup overview", box);
  el(
    "p",
    g.status +
      " · " +
      new Date(g.date).toLocaleString() +
      " · " +
      (g.venue || "Venue unavailable"),
    box,
  );
  if (f) {
    el("h3", "02 / Model output", box);
    compareTable(box, g, [
      ["Projected points", fmt(f.away_score), fmt(f.home_score)],
      [
        "Win probability",
        fmt((1 - f.home_win_probability) * 100) + "%",
        fmt(f.home_win_probability * 100) + "%",
      ],
    ]);
    el(
      "p",
      "Projected total: " +
        fmt(f.away_score + f.home_score) +
        " points. Model: " +
        (f.nba || f.cfb ? m.forecast_state.model : m.model_version || "NFL") +
        " · Data through " +
        m.latest_completed_game,
      box,
    );
    if (Array.isArray(f.margin_interval_80))
      el(
        "p",
        "80% historical residual interval for home minus away margin: " +
          f.margin_interval_80.map((v) => fmt(v)).join(" to ") +
          " points. Not a guaranteed range.",
        box,
      );
    if (f.nba || f.cfb) {
      const z = m.forecast_state;
      for (const [label, q, center] of [
        [
          "Home minus away margin",
          z.margin_residual_q80,
          f.home_score - f.away_score,
        ],
        ["Combined points", z.total_residual_q80, f.home_score + f.away_score],
      ]) {
        if (Array.isArray(q) && q.length === 2 && q.every(Number.isFinite))
          el(
            "p",
            label +
              " · central 80% calibration residual range: " +
              q.map((v) => fmt(center + v)).join(" to ") +
              " points. Empirical calibration only; future coverage not guaranteed.",
            box,
          );
      }
      el("p", m.forecast_state.note, box);
      el(
        "p",
        "Training games: " +
          m.forecast_state.train_games +
          " · Calibration games: " +
          m.forecast_state.calibration_games,
        box,
      );
      return;
    }
    const e = f.efficiency || {};
    el("h3", "03 / Recent team efficiency", box);
    compareTable(box, g, [
      ["Offensive EPA/play", fmt(e.away_off_epa, 3), fmt(e.home_off_epa, 3)],
      [
        "Defensive EPA allowed/play",
        fmt(e.away_def_epa_allowed, 3),
        fmt(e.home_def_epa_allowed, 3),
      ],
      [
        "Offensive success rate",
        fmt(e.away_off_success * 100) + "%",
        fmt(e.home_off_success * 100) + "%",
      ],
      [
        "Defensive success allowed",
        fmt(e.away_def_success_allowed * 100) + "%",
        fmt(e.home_def_success_allowed * 100) + "%",
      ],
      [
        "Dropback EPA",
        fmt(e.away_dropback_epa, 3),
        fmt(e.home_dropback_epa, 3),
      ],
      ["Red zone EPA", fmt(e.away_redzone_epa, 3), fmt(e.home_redzone_epa, 3)],
      ["Games in window", fmt(e.away_games, 0), fmt(e.home_games, 0)],
    ]);
    el(
      "p",
      "These are model inputs, not measured feature contributions. Lower defensive EPA allowed is generally better.",
      box,
    );
    if (Number.isFinite(m.model?.winner_accuracy))
      el(
        "p",
        "Historical winner accuracy: " +
          fmt(m.model.winner_accuracy * 100) +
          "% over " +
          m.test_games +
          " test games. This is not prospective validation.",
        box,
      );
  } else if (
    k !== "NFL" &&
    g.state === "pre" &&
    m?.latest_completed_game &&
    m.latest_completed_game < localDate(new Date(g.date))
  ) {
    const a = findTeam(m, g.away, k),
      h = findTeam(m, g.home, k);
    el("h3", "02 / Recent team statistics", box);
    if (a && h) {
      const fields =
        k === "NBA"
          ? [
              ["Points scored", "points"],
              ["Points allowed", "allowed"],
              ["Offensive rating", "off_rating"],
              ["Defensive rating", "def_rating"],
              ["Net rating", "net_rating"],
            ]
          : [
              ["Points scored", "points"],
              ["Points allowed", "allowed"],
              ["Season wins", "wins"],
              ["Season games", "games"],
            ];
      compareTable(
        box,
        g,
        fields.map(([label, key]) => [label, fmt(a[key]), fmt(h[key])]),
      );
      el(
        "p",
        "Historical team summaries · data through " +
          m.latest_completed_game +
          " · not matchup forecasts.",
        box,
      );
    } else
      el("p", "No unambiguous team summary available for both teams.", box);
  } else
    el(
      "p",
      "No time-appropriate local model breakdown available for this matchup.",
      box,
    );
}

// v0.21.5: model picks summary. Display only: reads the same forecast() output as
// the cards; no model calculation changes. Without sportsbook prices the "pick" is the
// side the model favours and its win probability, not a claimed edge.
function modelPick(g, f) {
  const margin = f.home_score - f.away_score,
    p = f.home_win_probability,
    validP = Number.isFinite(p) && p >= 0 && p <= 1;
  let side = null;
  if (validP && p !== 0.5) side = p > 0.5 ? "home" : "away";
  else if (Number.isFinite(margin) && half(margin) !== 0) side = margin > 0 ? "home" : "away";
  const leader = margin > 0 ? g.home : g.away;
  return {
    team: side ? g[side].team : null,
    prob: side && validP ? (side === "home" ? p : 1 - p) : null,
    line: !Number.isFinite(margin) ? "—" : half(margin) === 0 ? "Even" : leader.team.abbreviation + " −" + halfText(Math.abs(margin)),
    total: halfText(f.away_score + f.home_score),
  };
}
let marketHooked = false;
function renderParlay() {
  const box = $("parlay");
  if (!box) return;
  // The parlay is mounted on the NFL tab (NFL legs only; CDL is comparison only).
  // v0.21.10: other sports register with kalshi_sport.js (NBA; college football can too).
  const kx = sport !== "NFL" && window.JLKalshi ? window.JLKalshi.get(sport) : null;
  if (kx) {
    if (box.dataset.mounted === sport) return;
    box.dataset.mounted = sport;
    kx.mountParlay(box);
    return;
  }
  if (sport !== "NFL" || !window.JLMarket || !window.JLMarket.mountParlay) {
    box.replaceChildren();
    box.dataset.mounted = "";
    return;
  }
  if (box.dataset.mounted === "NFL") return;
  box.dataset.mounted = "NFL";
  window.JLMarket.mountParlay(box);
}
function renderPicks(games) {
  const box = $("picks");
  if (!box) return;
  renderParlay();
  if (!marketHooked && window.JLMarket && window.JLMarket.ready) {
    marketHooked = true;
    window.JLMarket.ready().then(() => renderPicks(games));
  }
  box.replaceChildren();
  if (sport === "NFL") return renderTopEdges(games, box);
  const kx = window.JLKalshi ? window.JLKalshi.get(sport) : null;
  if (kx) return kx.mountTop(box, games, jumpTo);
  const rows = games.map((g) => [g, forecast(g, sport)]).filter(([, f]) => f);
  const head = el("div", null, box, "picks-head");
  el("h2", "Model picks", head);
  el(
    "span",
    rows.length
      ? rows.length + " of " + games.length + " games have a model estimate"
      : games.length
        ? "No model estimate for these games yet"
        : "",
    head,
  );
  if (!rows.length) {
    el(
      "p",
      sport === "NFL"
        ? "Picks appear for upcoming games that match the local NFL model file (run bash refresh_all.command --sport nfl). Completed and in-progress games are not picked."
        : "Picks appear for upcoming games once the local " + (sport === "NBA" ? "NBA" : "college football") + " model file covers both teams (run bash refresh_all.command). Completed and in-progress games are not picked.",
      box,
      "picks-note",
    );
    return;
  }
  const wrap = el("div", null, box, "picks-wrap");
  const t = el("table", null, wrap, "picks-table");
  const hr = el("tr", null, el("thead", null, t));
  for (const [x, c] of [
    ["Game", ""],
    ["Model pick", ""],
    ["Win chance", "num"],
    ["Model line", "num"],
    ["Model total", "num"],
    ["Market line", "num"],
    ["Edge", "num"],
  ])
    el("th", x, hr, c);
  const body = el("tbody", null, t);
  for (const [g, f] of rows) {
    const pk = modelPick(g, f);
    const tr = el("tr", null, body);
    const game = el("td", null, tr);
    const a = el("a", g.away.team.abbreviation + " @ " + g.home.team.abbreviation, game, "picks-game");
    a.href = "#game-" + g.id;
    a.onclick = (e) => {
      e.preventDefault();
      const card = document.getElementById("game-" + g.id);
      if (card) {
        card.scrollIntoView({ behavior: "smooth", block: "start" });
        card.classList.add("flash");
        setTimeout(() => card.classList.remove("flash"), 1600);
      }
    };
    el(
      "small",
      new Date(g.date).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }),
      game,
    );
    el("td", pk.team ? pk.team.displayName : "No lean (even)", tr, "picks-side");
    el("td", pk.prob == null ? "—" : fmt(pk.prob * 100, 0) + "%", tr, "num");
    el("td", pk.line, tr, "num");
    el("td", pk.total, tr, "num");
    const ref = !g.cached ? g.reference : null;
    el("td", ref?.line ? ref.line + " (" + ref.provider + ")" : "—", tr, "num");
    // Edge slot: Kalshi edge from daily_picks.js (v0.21.8) for NFL; blank otherwise.
    const mk = sport === "NFL" && window.JLMarket && window.JLMarket.nfl ? window.JLMarket.nfl(g) : null;
    const ec = el("td", mk ? mk.edge : "—", tr, "num" + (mk && !mk.flagged && mk.edge !== "None" ? "" : " muted"));
    if (mk) {
      ec.title = mk.source;
      if (mk.label) el("small", mk.odds, ec);
    }
  }
  el(
    "p",
    sport === "NFL"
      ? "Model pick = the side the model gives the higher win chance. Model line and total are the model’s own projected margin and points, rounded to the half point; they are not sportsbook lines. Market line is ESPN’s reference line when supplied. Edge = the best Kalshi side or total for the game after fees (see Parlay of the day above); “None” means nothing clears Kalshi’s price, “Flagged” means the data has a problem. Tap a game to jump to its card."
      : "Model pick = the side the model gives the higher win chance. Model line and total are the model’s own projected margin and points, rounded to the half point; they are not sportsbook lines. Market line is ESPN’s reference line when supplied. Edge is left blank: Kalshi edges are not computed for this sport yet, so no edge is claimed. Tap a game to jump to its card.",
    box,
    "picks-note",
  );
}
// v0.21.9: NFL "Model picks" shows only the top games where the model's chance beats
// Kalshi's price after fees (JLMarket.nfl edge), ranked by edge. Every game still has
// its own card below; this table is not the full slate.
const TOP_EDGES = 4;
// v0.21.12: top picks priced 35–60¢ (about +185 to −150; was 40–60¢). Same as PICK_PRICE in model/daily_picks.py.
const EVEN_MONEY = [0.35, 0.60];
function jumpTo(g, a) {
  a.href = "#game-" + g.id;
  a.onclick = (e) => {
    e.preventDefault();
    const card = document.getElementById("game-" + g.id);
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
      card.classList.add("flash");
      setTimeout(() => card.classList.remove("flash"), 1600);
    }
  };
}
function renderTopEdges(games, box) {
  // v0.21.13 fair-price view: the season check found Kalshi more accurate than the NFL model, so
  // these are the model's best-priced leans next to Kalshi's fair price, not claimed edges.
  const head = el("div", null, box, "picks-head");
  el("h2", "Model picks", head);
  const M = window.JLMarket,
    F = window.JLFair;
  const loaded = M && M.data && M.data();
  const band = (loaded && loaded.settings && loaded.settings.pick_price) || EVEN_MONEY;
  const code = (a) => ({ LAR: "LA", WSH: "WAS", JAC: "JAX", LVR: "LV" })[a] || a;
  const gameFor = (l) => games.find((g) => code(g.away.team.abbreviation) + " @ " + code(g.home.team.abbreviation) === l.game);
  const rows = loaded && F ? F.leans(loaded, band, TOP_EDGES).map((l) => [gameFor(l), l]).filter(([g]) => g) : [];
  const lo = Math.round(band[0] * 100),
    hi = Math.round(band[1] * 100);
  el("span", !loaded ? "Waiting for Kalshi prices" : rows.length ? (rows.length === 1 ? "The model’s top lean priced " : "The model’s top " + rows.length + " leans priced ") + lo + "–" + hi + "¢, with Kalshi’s fair price" : "No side or total priced " + lo + "–" + hi + "¢ today", head);
  if (!loaded) {
    el("p", "Kalshi prices are not loaded yet. If this stays empty, run bash refresh_picks.command and reload.", box, "picks-note");
    return;
  }
  if (F) F.record(box, "NFL");
  if (!rows.length) {
    el("p", "No unflagged side or total is priced " + lo + "–" + hi + "¢ for these games. Every game still has its full breakdown below.", box, "picks-note");
    return;
  }
  const wrap = el("div", null, box, "picks-wrap");
  const t = el("table", null, wrap, "picks-table top-edges");
  const hr = el("tr", null, el("thead", null, t));
  for (const [x, c] of [
    ["#", "num"],
    ["Game", ""],
    ["Bet on Kalshi", ""],
    ["Kalshi price", "num"],
    ["Pays", "num"],
    ["Kalshi chance", "num"],
    ["Model alone", "num"],
    ["Model vs price", "num"],
  ])
    el("th", x, hr, c);
  const X = window.JLExtras; // v0.21.10 stake + price move columns
  if (X) X.headCells(hr);
  const body = el("tbody", null, t);
  rows.forEach(([g, l], i) => {
    const tr = el("tr", null, body);
    el("td", String(i + 1), tr, "num");
    const game = el("td", null, tr);
    jumpTo(g, el("a", g.away.team.abbreviation + " @ " + g.home.team.abbreviation, game, "picks-game"));
    el("small", new Date(g.date).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" }), game);
    const bet = el("td", null, tr, "picks-side");
    if (l.url) {
      const a = el("a", l.label, bet);
      a.href = l.url;
      a.target = "_blank";
      a.rel = "noopener";
    } else bet.textContent = l.label;
    el("td", Math.round(l.ask * 100) + "¢", tr, "num");
    el("td", F.payout(l.ask), tr, "num");
    el("td", Math.round(l.market_prob * 100) + "%", tr, "num");
    const lean = F.leanOf(l);
    el("td", Math.round((lean + l.cost) * 100) + "%", tr, "num");
    const ec = el("td", (lean >= 0 ? "+" : "−") + Math.abs(lean * 100).toFixed(1) + "¢", tr, "num");
    ec.title = "Model alone minus Kalshi’s price plus fee (" + Math.round(l.fee * 1000) / 10 + "¢). The site’s own chance blends 10% model with 90% Kalshi, because Kalshi was more accurate.";
    if (X) X.legCells(tr, l);
  });
  if (X) X.bankrollNote(box);
  el(
    "p",
    "Up to " + TOP_EDGES + " sides or totals priced " + lo + "–" + hi + "¢ (about +185 to −150), one per game, where the model on its own likes the bet most relative to Kalshi’s price. Kalshi chance is the fair price (the middle of the bid and ask). Pays is the return per $1 if it wins, before fees. Model vs price is the model alone minus the cost: a plus number is the model’s opinion, not a proven edge. Tap a game to jump to its card.",
    box,
    "picks-note",
  );
}
function render() {
  const q = normalize($("search").value),
    root = $("games");
  root.replaceChildren();
  const games = slate.filter(
    (g) =>
      !q ||
      [
        g.away.team.displayName,
        g.home.team.displayName,
        g.away.team.abbreviation,
        g.home.team.abbreviation,
      ].some((n) => normalize(n).includes(q)),
  );
  renderPicks(games);
  $("status").textContent =
    `${games.length} ${games.length === 1 ? "game" : "games"} shown · ${sport} · ${failures.length ? failures.join("; ") : "Schedule loaded from ESPN"}${modelDate ? " · Local model data through " + modelDate : ""}`;
  if (!games.length) {
    el(
      "div",
      failures.length
        ? "Schedule unavailable or no matching cached games. Try another date or reload."
        : "No games match this date and search. Try another day or the 7-day view.",
      root,
      "empty",
    );
    return;
  }
  const groups = {};
  for (const g of games) {
    const d = localDate(new Date(g.date));
    (groups[d] ??= []).push(g);
  }
  for (const [d, gs] of Object.entries(groups)) {
    const head = el("div", null, root, "dayhead");
    el(
      "h2",
      new Date(d + "T12:00:00").toLocaleDateString(undefined, {
        weekday: "long",
        month: "long",
        day: "numeric",
      }),
      head,
    );
    el("span", gs.length + (gs.length === 1 ? " game" : " games"), head);
    const grid = el("div", null, root, "grid");
    for (const g of gs) {
      const card = el("article", null, grid, "game"),
        _cardId = (card.id = "game-" + g.id),
        meta = el("div", null, card, "meta");
      el(
        "span",
        new Date(g.date).toLocaleTimeString(undefined, {
          hour: "numeric",
          minute: "2-digit",
        }) +
          " · " +
          g.status,
        meta,
      );
      el("span", g.venue, meta);
      const f = forecast(g, sport),
        m = teamData;
      row(
        g.away,
        card,
        f ? fmt(f.away_score) : g.state === "pre" ? "—" : (g.away.score ?? "—"),
      );
      row(
        g.home,
        card,
        f ? fmt(f.home_score) : g.state === "pre" ? "—" : (g.home.score ?? "—"),
      );
      el(
        "div",
        f
          ? "Projected score · " +
              (f.nba
                ? "Experimental NBA model"
                : f.cfb
                  ? "Experimental NCAAF model"
                  : "NFL model")
          : g.state === "pre"
            ? "No verified matchup projection available"
            : "Provider score · " + g.status,
        card,
        "caption",
      );
      summaryPanel(g, f, card);
      if (window.JLExtras) window.JLExtras.injuries(card, g, sport); // v0.21.10 key-player injury flags (NFL)
      const kxApi = window.JLKalshi ? window.JLKalshi.get(sport) : null;
      if (kxApi) {
        const slot = el("div", null, card, "kx-slot");
        kxApi.ready().then(() => kxApi.outlook(slot, g));
      }
      const actions = el("div", null, card, "actions");
      const detail = el("section", null, card, "cardpanel"),
        playerDetail = el("section", null, card, "cardpanel");
      const box = el("div", null, detail, "detail"),
        history = el("div", null, playerDetail, "detail");
      const marketDetail = el("section", null, card, "cardpanel"),
        marketBox = el("div", null, marketDetail, "detail");
      const k = sport;
      for (const [label, panel, content, init] of [
        ["Game breakdown", detail, box, () => breakdown(g, k, f, m, box)],
        [
          "Player analyzer",
          playerDetail,
          history,
          () => players(g, k, history),
        ],
        [
          "Market comparison",
          marketDetail,
          marketBox,
          () => referencePanel(g, marketBox),
        ],
      ]) {
        panel.hidden = true;
        const b = el("button", label, actions);
        b.type = "button";
        b.setAttribute("aria-expanded", "false");
        const id =
          "panel-" +
          k +
          "-" +
          g.id +
          "-" +
          (panel === detail
            ? "game"
            : panel === playerDetail
              ? "players"
              : "market");
        panel.id = id;
        b.setAttribute("aria-controls", id);
        b.onclick = () => {
          const open = panel.hidden;
          panel.hidden = !open;
          b.setAttribute("aria-expanded", String(open));
          if (open && !content.dataset.loaded) {
            content.dataset.loaded = "1";
            init();
          }
        };
      }
    }
  }
}
async function load() {
  const token = ++request,
    k = sport,
    d = $("date").value || today();
  $("heading").textContent = k + " game slate";
  $("playerlink").href = "explorer.html?sport=" + k;
  if ($("projlink")) $("projlink").href = "player_forecast.html?sport=" + (k === "NFL" ? "NFL" : "NBA");
  for (const b of document.querySelectorAll("[data-sport]"))
    b.setAttribute("aria-pressed", String(b.dataset.sport === k));
  $("week").setAttribute("aria-pressed", String(week));
  $("status").textContent = "Loading schedule…";
  $("games").replaceChildren();
  forecasts = [];
  modelDate = "";
  teamData = null;
  const dates = Array.from({ length: week ? 7 : 1 }, (_, i) => shift(d, i));
  const results = await Promise.all(dates.map((x) => getDay(k, x)));
  if (token !== request) return;
  slate = [
    ...new Map(
      results
        .flatMap((r) => r.games)
        .filter((g) => dates.includes(localDate(new Date(g.date))))
        .map((g) => [g.id, g]),
    ).values(),
  ].sort((a, b) => Date.parse(a.date) - Date.parse(b.date));
  failures = results.flatMap((r) => (r.warning ? [r.warning] : []));
  const kxLoad = window.JLKalshi && window.JLKalshi.get(k);
  await Promise.all([kxLoad ? kxLoad.ready() : null, window.JLResults ? window.JLResults.load() : null]);
  try {
    const m = await json("model/" + files[k] + "_results.json");
    if (token !== request) return;
    teamData = m;
    forecasts = m.forecasts || [];
    modelDate = m.latest_completed_game || "";
  } catch {}
  if (token === request) {
    let journalError = false;
    for (const g of slate) {
      try {
        JLEval.capture(g, k, forecast(g, k), teamData, localStorage);
        JLReference.capture(g, k, localStorage);
      } catch {
        journalError = true;
      }
    }
    render();
    if (journalError)
      $("status").textContent += " · Forecast journal unavailable";
  }
}
$("date").value = today();
const requested = new URLSearchParams(location.search).get("sport");
if (routes[requested]) sport = requested;
for (const b of document.querySelectorAll("[data-sport]"))
  b.onclick = () => {
    sport = b.dataset.sport;
    load();
  };
$("date").onchange = load;
// The arrows jump to the closest earlier or later date that has games for the
// current sport (in either the 1-day or 7-day view), instead of a fixed step.
// Days are checked a week at a time, up to GAME_DAY_SEARCH_DAYS away; if none
// turn up (deep offseason or no data) the arrow falls back to a one-day step.
const GAME_DAY_SEARCH_DAYS = 120;
async function findGameDay(k, from, dir) {
  for (let start = 1; start <= GAME_DAY_SEARCH_DAYS; start += 7) {
    const days = Array.from({ length: 7 }, (_, i) => shift(from, dir * (start + i)));
    const results = await Promise.all(days.map((x) => getDay(k, x)));
    const found = results
      .flatMap((r) => r.games)
      .map((g) => localDate(new Date(g.date)))
      .filter((x) => (dir > 0 ? x > from : x < from))
      .sort();
    if (found.length) return dir > 0 ? found[0] : found[found.length - 1];
  }
  return null;
}
let stepping = 0;
async function stepGameDay(dir) {
  const token = ++stepping,
    k = sport,
    from = $("date").value || today();
  $("prev").disabled = $("next").disabled = true;
  $("status").textContent = dir > 0 ? "Finding the next game day…" : "Finding the previous game day…";
  let target = null;
  try {
    target = await findGameDay(k, from, dir);
  } catch {}
  if (token !== stepping) return;
  $("prev").disabled = $("next").disabled = false;
  if (k !== sport || ($("date").value || today()) !== from) return;
  $("date").value = target || shift(from, dir);
  load();
}
$("prev").onclick = () => stepGameDay(-1);
$("next").onclick = () => stepGameDay(1);
$("today").onclick = () => {
  $("date").value = today();
  load();
};
$("week").onclick = () => {
  week = !week;
  load();
};
$("reload").onclick = load;
$("search").oninput = render;
load();
