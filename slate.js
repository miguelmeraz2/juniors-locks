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
function scoreboard(k, d) {
  return json(
    "https://site.api.espn.com/apis/site/v2/sports/" +
      routes[k] +
      "/scoreboard?dates=" +
      d.replaceAll("-", "") +
      "&limit=300" +
      (k === "NCAAF" ? "&groups=80" : ""),
  );
}
async function getDay(k, d) {
  const key = "edge-slate-v206:" + k + ":" + d;
  try {
    const games = parse(await scoreboard(k, d));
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
  // Forecasts come from model/nba_model.py through the NBA picks file, refreshed every 30 minutes
  // with the injury report: today's games, then the next three days (upcoming).
  const kx = window.JLKalshi && window.JLKalshi.get("NBA");
  const pk = kx && kx.game(g);
  if (pk && pk.model && Number.isFinite(pk.model.home_score) && Number.isFinite(pk.model.away_score))
    return { home_score: pk.model.home_score, away_score: pk.model.away_score, home_win_probability: pk.model.home_win, nba: true, picksFile: true };
  const next = kx && kx.upcoming && kx.upcoming(g);
  if (next) return { home_score: next.home_score, away_score: next.away_score, home_win_probability: next.home_win, nba: true, picksFile: true };
  if (kx && kx.current && kx.current()) return null; // the newer model has no number for this game
  // Older ridge model, only while the picks file is missing or was made without the newer one.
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
      ratings: x.ratings || [], // opponent-adjusted scoring: offence, defence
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
    ...h.ratings,
    ...a.ratings,
  ];
  const size = z.mean?.length; // 36 columns; 32 in a file from the older model
  if (
    x.length !== size ||
    !x.every(Number.isFinite) ||
    z.scale?.length !== size ||
    z.coef?.length !== 2 ||
    !z.scale.every((v) => Number.isFinite(v) && v > 0) ||
    !z.coef.every((c) => c.length === size)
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
    el("p", "NBA projections are not available right now.", box);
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
    const cap = card.querySelector(".caption");
    if (!p) {
      if (cap) cap.textContent = "";
      window.JLRecommend.draw(slot, window.JLRecommend.forGame(k, g));
      return;
    }
    // v0.21.38: the game's one result (Best Pick, Lean or Pass) leads; the same row every other page reads.
    window.JLPrediction.banner(slot, p, window.JLPrediction.lines(p, g, k), window.JLRecommend.forGame(k, g));
    // The big projected scores always show our pick, so the card has one set of numbers.
    const sc = card.querySelectorAll(".team .score");
    if (Number.isFinite(p.awayScore) && Number.isFinite(p.homeScore) && sc.length === 2) {
      sc[0].textContent = fmt(p.awayScore);
      sc[1].textContent = fmt(p.homeScore);
      if (cap) cap.textContent = "Projected score (our pick)";
    } else {
      for (const s of sc) s.textContent = "—"; // no margin or total yet, so no projected score
      if (cap) cap.textContent = "Our pick";
    }
  };
  draw();
  Promise.all([predReady(k), window.JLRecommend.ready(), window.JLResults && window.JLResults.load()]).then(() => {
    if (k === sport && g.state === "pre") draw(); // the game may have started meanwhile
  });
}
function summaryPanel(g, f, card) {
  const panel = el("div", null, card, "probpanel");
  // v0.21.12: started or finished games show the final score and how our pick did.
  if (g.state !== "pre" && window.JLResults) {
    let storage = null;
    try {
      storage = localStorage;
    } catch {}
    if (window.JLResults.panel(panel, g, sport, storage)) return;
  }
  const pre = g.state === "pre" && Date.parse(g.date) > Date.now();
  if (!pre) {
    el("div", "Pick not shown once a game has started.", panel, "outlook unavailable");
    return;
  }
  // v0.21.19: one prediction per game. The card shows our pick (winner, chance, moneyline,
  // spread, total) with its Best Pick, Lean or Pass result, and nothing else. The team model's own numbers are an
  // input to the pick, so they are no longer shown next to it.
  if (window.JLPrediction) mountPick(el("div", null, panel, "pred-slot"), g, f, card);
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
    new Date(g.date).toLocaleString() +
      " · " +
      (g.venue || "Venue unavailable"),
    box,
  );
  // v0.21.19: the breakdown no longer repeats the team model's own projected score and win
  // chance (the card's Our pick box is the one prediction). It shows the team stats behind it.
  if (f && !f.nba && !f.cfb) {
    const e = f.efficiency || {};
    el("h3", "02 / Recent team efficiency", box);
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
      "Recent team stats. Lower defensive EPA allowed is better.",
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
      "No team stats available for this matchup yet.",
      box,
    );
}

// v0.21.5: model picks summary. Display only: reads the same forecast() output as
// the cards; no model calculation changes. Without sportsbook prices the "pick" is the
// side the model favours and its win probability, not a claimed edge.
let picksToken = 0;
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
  // v0.21.38: the Best Picks and Leans among these games, from the same results as the cards.
  const k = sport,
    mine = ++picksToken;
  Promise.all([window.JLRecommend.ready(), window.JLResults && window.JLResults.load()]).then(() => {
    if (mine !== picksToken) return;
    box.replaceChildren();
    const rows = new Map(games.filter((g) => g.state === "pre" && Date.parse(g.date) > Date.now()).map((g) => [window.JLRecommend.forGame(k, g), g]).filter(([r]) => r.key));
    if (games.length) window.JLRecommend.list(box, [...rows.keys()], { open: (r) => (a) => jumpTo(rows.get(r), a) });
  });
}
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
function searched() {
  const q = normalize($("search").value);
  return slate.filter(
    (g) =>
      !q ||
      [
        g.away.team.displayName,
        g.home.team.displayName,
        g.away.team.abbreviation,
        g.home.team.abbreviation,
      ].some((n) => normalize(n).includes(q)),
  );
}
const metaText = (g) =>
  new Date(g.date).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) + " · " + g.status;
// Shown once a game is no longer upcoming.
function caption(g, e) {
  e.textContent = g.state === "pre" ? g.status : (g.state === "in" ? "LIVE · " : "Score · ") + g.status;
  e.classList.toggle("live", g.state === "in");
}
// v0.21.31 live scores: copy a fresh scoreboard into the games on screen and redraw only what changed,
// so open panels, the search and the scroll position stay as they are.
function applyLive(fresh) {
  const byGame = new Map(fresh.map((g) => [g.id, g]));
  const changed = [];
  let moved = false; // a game started or ended
  for (const g of slate) {
    const n = byGame.get(g.id);
    if (!n || (g.completed && !n.completed)) continue; // ESPN's servers can briefly send an older copy
    const was = [g.state, g.completed, g.status, g.away.score, g.home.score];
    // Only the score and status move. The pregame betting line stays as it was at kickoff.
    for (const f of ["state", "completed", "status", "away", "home"]) g[f] = n[f];
    if (g.state !== "pre") g.cached = false;
    const now = [g.state, g.completed, g.status, g.away.score, g.home.score];
    if (was.every((v, i) => v === now[i])) continue;
    const turned = was[0] !== now[0] || was[1] !== now[1];
    moved = moved || turned;
    changed.push([g, turned, was[3] !== now[3] || was[4] !== now[4]]);
  }
  for (const [g, turned, scored] of changed) updateCard(g, turned, scored);
  return moved;
}
function updateCard(g, turned, scored) {
  const card = document.getElementById("game-" + g.id);
  if (!card) return; // filtered out by the search
  card.querySelector(".meta span").textContent = metaText(g);
  if (g.state === "pre" && !turned) return; // still our projected score
  caption(g, card.querySelector(".caption"));
  const sc = card.querySelectorAll(".team .score");
  [g.away, g.home].forEach((t, i) => {
    const v = String(t.score ?? "—");
    if (sc[i].textContent === v) return;
    sc[i].textContent = v;
    if (turned || !scored) return;
    sc[i].classList.remove("scored");
    void sc[i].offsetWidth; // restart the highlight if the same team scores again
    sc[i].classList.add("scored");
  });
  if (!turned && !scored) return;
  const old = card.querySelector(".probpanel");
  summaryPanel(g, forecast(g, sport), card);
  old.replaceWith(card.lastElementChild);
  if (g.state === "post") card.querySelector(".jl-injuries")?.remove();
}
async function readLive(days) {
  const token = request,
    k = sport;
  const fresh = (await Promise.all(days.map((d) => scoreboard(k, d).then(parse)))).flat();
  if (token !== request) return; // the sport or date changed while reading
  if (!applyLive(fresh)) return;
  // A game started or ended: pick up the pick saved at kickoff, then redraw the picks list and grades.
  await Promise.all([window.JLResults && window.JLResults.reload(), window.JLRecommend.reload()]);
  if (token !== request) return;
  for (const g of slate) if (g.state !== "pre") updateCard(g, true, false);
  renderPicks(searched());
}
function render() {
  const root = $("games");
  root.replaceChildren();
  const games = searched();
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
      el("span", metaText(g), meta);
      el("span", g.venue, meta);
      const f = forecast(g, sport),
        m = teamData;
      // v0.21.19: upcoming games show our pick's projected score (filled in by mountPick);
      // started and finished games show the provider's score.
      const pre = g.state === "pre",
        upcoming = pre && Date.parse(g.date) > Date.now();
      row(g.away, card, pre ? "—" : (g.away.score ?? "—"));
      row(g.home, card, pre ? "—" : (g.home.score ?? "—"));
      const cap = el("div", "Projected score (our pick)", card, "caption");
      if (!upcoming) caption(g, cap);
      summaryPanel(g, f, card);
      if (window.JLExtras) window.JLExtras.injuries(card, g, sport); // v0.21.10 key-player injury flags (NFL)
      // v0.21.19: the "Model vs Kalshi" strip (kalshi_sport.js outlook) is no longer drawn on game
      // cards: it repeated the model's own numbers next to our pick.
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
// today.html reuses the schedule and forecast functions above, so only the slate page itself starts up.
function boot() {
  $("date").value = today();
  const requested = new URLSearchParams(location.search).get("sport");
  if (routes[requested]) sport = requested;
  for (const b of document.querySelectorAll("[data-sport]"))
    b.onclick = () => {
      sport = b.dataset.sport;
      load();
    };
  $("date").onchange = load;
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
  if (window.JLLive) {
    const note = el("p", null, null, "live-note");
    note.hidden = true;
    $("status").after(note);
    window.JLLive.watch({ games: () => slate, fetch: readLive, note });
  }
}
if ($("games")) boot();
