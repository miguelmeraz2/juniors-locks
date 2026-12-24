"use strict";
/* v0.21.30 Today page: every sport's games for the day with our pick, on one page.
   v0.21.32: "Our pick" is the main pick from −150 to +150, with its confidence meter (recommend.js).
   v0.21.37: the best parlay from today's games, one sport or several (model/mixed_parlay.py), its legs graded from the rows here.
   Nothing is worked out here that a sport's own page works out differently. The picks come from the
   same functions as the game cards:
     NFL, NBA, college football  slate.js (schedule, forecast), prediction.js, results.js (saved picks, grades)
     La Liga, Premier League     soccer_lines.js; scores from the same ESPN scoreboard
     CDL                         cdl_pick.js
     Best Pick, Lean or Pass     recommend.js
   Started games keep the result they had before the start. Soccer and CDL matches from before v0.21.39 fall
   back to the pick the Pick tracker locked.
   window.JLToday.refresh(days) re-reads the scores and redraws; it rejects if a scoreboard can't be read. */
(function () {
  const SPORTS = [
    { id: "NFL", label: "NFL", page: "slate.html?sport=NFL", espn: true },
    { id: "NBA", label: "NBA", page: "slate.html?sport=NBA", espn: true },
    { id: "NCAAF", label: "College football", page: "slate.html?sport=NCAAF", espn: true },
    { id: "CDL", label: "CDL", page: "cdl.html", file: "cdl" },
    { id: "LALIGA", label: "La Liga", page: "laliga.html", espn: true, file: "laliga" },
    { id: "EPL", label: "Premier League", page: "epl.html", espn: true, file: "epl" },
  ];
  Object.assign(routes, { LALIGA: "soccer/esp.1", EPL: "soccer/eng.1" }); // read by getDay() in slate.js
  const LOOKAHEAD = 7; // days searched for a sport's next games when it has none today
  const MARK = { hit: "✓", miss: "✗", push: "Push" };
  const SAID = { hit: "right", miss: "wrong", push: "push" };
  const L = window.JLSoccerLines,
    P = window.JLPrediction,
    R = window.JLRecommend,
    RES = window.JLResults;
  const days = new Map(); // sport|day -> {games, warning}
  const files = {}; // file name -> promise
  const next = {}; // sport -> start (ms) of its next game, null if none was found
  let token = 0;

  const file = (name) => (files[name] ??= json("model/" + name + "_results.json").catch(() => null));
  const pct = (x) => (Number.isFinite(x) ? Math.round(x * 100) + "%" : "");
  // ESPN files each game under its Eastern date, so one local day can cover two of them.
  const eastern = (ms) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(ms);
  function easternDays(day) {
    const start = new Date(day + "T00:00:00").getTime(),
      end = new Date(shift(day, 1) + "T00:00:00").getTime() - 1;
    return [...new Set([eastern(start), eastern(end)])];
  }
  async function readDays(sports, list) {
    await Promise.all(sports.flatMap((s) => list.map(async (d) => days.set(s.id + "|" + d, await getDay(s.id, d)))));
  }
  function gamesOn(id, day) {
    const all = easternDays(day).flatMap((d) => days.get(id + "|" + d)?.games || []);
    return [...new Map(all.filter((g) => localDate(new Date(g.date)) === day).map((g) => [g.id, g])).values()];
  }

  // ------------------------------------------------------------ one row per game
  // {start, timed, state, status, teams: [{name, logo, score}], winner: {text, prob, result, note}, spread, total,
  //  main: {market, text, price, prob, result, note}, call}
  // main is the bet from −150 to +150 and stands in for the winner or spread; without one, call says why.
  const upcoming = (g) => g.state === "pre" && Date.parse(g.date) > Date.now();
  const teamName = (id, t) => (id === "NCAAF" ? t.team.location : t.team.shortDisplayName) || t.team.displayName;
  function espnRow(id, g) {
    const pre = g.state === "pre";
    const team = (t, name) => ({ name: name || teamName(id, t), code: t.team.abbreviation, logo: t.team.logo, score: pre ? "" : (t.score ?? "") });
    return { start: Date.parse(g.date), timed: true, state: g.state, status: g.status === "FT" ? "Final" : g.status, completed: g.completed, teams: [team(g.away), team(g.home)], team };
  }
  // v0.21.39: r is the game's one result. Its bet is the row's pick, shown with this page's short team name.
  function setResult(row, r, name) {
    row.call = r;
    const p = r.pick;
    if (!p || (r.call === "pass" && !(p.ask >= 0.4 && p.ask <= 0.6))) return;
    row.main = { market: p.market === "moneyline" ? "winner" : p.market, text: p.team_side === "draw" ? p.label : (name || p.team) + (p.market === "moneyline" ? " to win" : p.label.slice(p.label.lastIndexOf(" "))), price: p.ask, prob: p.chance };
  }
  function slateRow(id, g, model) {
    const row = espnRow(id, g);
    const side = (home) => teamName(id, home ? g.home : g.away) + " to win";
    const saved = RES.saved(id, g);
    if (saved) {
      row.key = saved.key; // how a parlay leg finds its game
      row.names = { [saved.home]: teamName(id, g.home), [saved.away]: teamName(id, g.away) };
    }
    if (upcoming(g)) {
      // forecast() reads these from slate.js; each sport has its own model file.
      teamData = model;
      forecasts = model?.forecasts || [];
      modelDate = model?.latest_completed_game || "";
      const p = P.forSlate(g, id, forecast(g, id));
      if (!p) {
        row.call = R.forGame(id, g);
        return row;
      }
      const posted = P.lines(p, g, id);
      const favHome = p.swapped ? !p.homeFav : p.homeFav;
      row.winner = p.even ? { text: "Too close to call", prob: 0.5 } : { text: side(favHome), prob: p.prob };
      if (p.source === "model") row.winner.note = "Early read";
      const r = R.forGame(id, g);
      setResult(row, r, r.pick && teamName(id, r.pick.team_side === "home" ? g.home : g.away));
      row.spread = posted.spread && { text: posted.spread };
      row.total = posted.total && { text: posted.total };
      return row;
    }
    let storage = null;
    try { storage = localStorage; } catch {}
    const rec = saved || RES.local(id, g, storage);
    if (!rec) return row;
    const r = R.forGame(id, g);
    if (r.key) row.call = r; // the result it had before the start
    const final = RES.finalScore(g);
    if (final && final.home !== final.away) row.wonBy = final.home > final.away ? rec.home : rec.away;
    for (const x of RES.grade(rec, final)) {
      if (x.market === "winner") row.winner = { text: side(x.side === "home"), prob: x.model_prob, result: x.result };
      else row[x.market] = { text: x.label, result: x.result };
      if (x.main) {
        const text = x.market === "winner" ? row.winner.text : x.label.replace(x.pick, () => teamName(id, x.side === "home" ? g.home : g.away));
        row.main = { market: x.market, text, price: x.ask, result: x.result, note: !row.call && Number.isFinite(x.own) ? "Our confidence was " + pct(x.own) : "" };
      }
    }
    return row;
  }

  // Soccer and CDL: the bet as it stood before the start. r is the match's saved result (recommend.js); shown
  // gives this page's name for each side.
  function kept(r, shown) {
    if (!r.key) return null;
    const p = r.pick;
    if (!p) return { call: r };
    const team = p.team_side === "draw" ? "Draw" : shown[p.team_side],
      line = p.line || 0;
    return { call: r, team, line, market: line ? "spread" : "winner", text: team === "Draw" ? team : team + (line ? " −" + Math.abs(line) : " to win"), prob: p.chance, price: p.ask };
  }
  // The same from the Pick tracker, for matches that started before their result was saved.
  function locked(ledger, sport, names, start) {
    const x = (ledger || []).find(
      (r) => r.sport === sport && r.category === "model_pick" && names.includes(r.game) && Math.abs(Date.parse(r.starts) - start) < 36 * 36e5,
    );
    if (!x) return null;
    const by2 = / wins by 2\+$/.test(x.label);
    const team = x.label === "Draw" ? "Draw" : x.label.replace(/ (wins( by 2\+)?|to win)$/, "");
    return { team, line: by2 ? -1.5 : 0, market: by2 ? "spread" : "winner", text: team === "Draw" ? team : team + (by2 ? " −1.5" : " to win"), prob: x.model_prob, price: x.ask };
  }
  // score: {team name: goals or maps}, or null before the end.
  function setLocked(row, pick, score) {
    if (!pick) return;
    row.call = pick.call;
    if (!pick.team) return;
    if (score) {
      const lead = pick.team === "Draw" ? null : score[pick.team] - Math.max(...Object.keys(score).filter((k) => k !== pick.team).map((k) => score[k]));
      const [a, b] = Object.values(score);
      if (lead === null || Number.isFinite(lead)) pick.result = (lead === null ? a === b : lead + pick.line > 0) ? "hit" : "miss";
    }
    if (pick.price >= 0.4 && pick.price <= 0.6) row.main = pick;
    row[pick.market] = pick;
  }
  function soccerNumbers(row, u) {
    const n = L.numbers(u);
    row.winner = { text: n.pick.who === "draw" ? "Draw" : n.pick.name + " to win", prob: n.pick.prob };
    setResult(row, R.forSoccer(u));
    row.spread = { text: n.spread.team + " " + n.spread.line };
    row.total = { text: n.total.side + " " + n.total.line };
    return row;
  }
  const clubOf = (d, t) => {
    const full = Object.keys(L.ESPN_IDS).find((k) => String(L.ESPN_IDS[k]) === String(t.team.id));
    const known = d?.teams.find((x) => x.team === full);
    return { full, short: known?.short || t.team.shortDisplayName || t.team.displayName };
  };
  function soccerRows(sport, day, d, ledger) {
    const list = d?.upcoming || [];
    const games = gamesOn(sport.id, day);
    if (!games.length && sport.failed) {
      // No scoreboard: the matches in our own file still have times and picks.
      return list.filter((u) => (u.kickoff ? localDate(new Date(u.kickoff)) : u.date) === day).map((u) => {
        const start = Date.parse(u.kickoff || u.date + "T12:00:00");
        const team = (full, name) => ({ name, code: name.slice(0, 3).toUpperCase(), logo: L.logoUrl(full), score: "" });
        const row = { start, timed: !!u.kickoff, state: "pre", status: "", teams: [team(u.home, u.home_short), team(u.away, u.away_short)] };
        if (start > Date.now()) return soccerNumbers(row, u);
        row.status = "Started";
        setLocked(row, kept(R.forSoccer(u), { home: u.home_short, away: u.away_short }) || locked(ledger, sport.file, [u.home_short + " vs " + u.away_short], start));
        return row;
      });
    }
    return games.map((g) => {
      const row = espnRow(sport.id, g),
        home = clubOf(d, g.home),
        away = clubOf(d, g.away);
      row.teams = [row.team(g.home, home.short), row.team(g.away, away.short)]; // soccer lists the home side first
      const u = list.find((x) => x.home === home.full && x.away === away.full && Math.abs(Date.parse(x.kickoff || x.date) - row.start) < 36 * 36e5);
      if (upcoming(g)) return u ? soccerNumbers(row, u) : row;
      const f = RES.finalScore(g);
      const r = R.forSoccer({ home: home.full, away: away.full, kickoff: g.date });
      setLocked(row, kept(r, { home: home.short, away: away.short }) || locked(ledger, sport.file, [home.short + " vs " + away.short], row.start), f && { [home.short]: f.home, [away.short]: f.away });
      return row;
    });
  }
  function cdlRows(day, d, ledger) {
    if (!d) return [];
    const make = (m, score) => {
      const team = (name, i) => ({ name, code: name.slice(0, 3).toUpperCase(), logo: null, score: score ? score[i] : "" });
      return { start: Date.parse(m.date), timed: true, state: "pre", status: "", teams: [team(m.team1, 0), team(m.team2, 1)] };
    };
    const on = (m) => localDate(new Date(m.date)) === day;
    const names = (m) => [m.team1 + " vs " + m.team2, m.team2 + " vs " + m.team1];
    const cdlKept = (m) => {
      const r = R.forCdl(m);
      return kept(r, { away: r.away_name, home: r.home_name });
    };
    const done = d.recent.filter(on).map((m) => {
      const row = make(m, m.score);
      row.state = "post";
      row.status = "Final";
      row.completed = true;
      setLocked(row, cdlKept(m) || locked(ledger, "cdl", names(m), row.start), { [m.team1]: m.score[0], [m.team2]: m.score[1] });
      return row;
    });
    const open = d.upcoming.filter((m) => on(m) && m.date > d.data_through).map((m) => {
      const row = make(m);
      if (row.start <= Date.now()) {
        row.status = "Started";
        setLocked(row, cdlKept(m) || locked(ledger, "cdl", names(m), row.start));
        return row;
      }
      const k = window.JLCdlPick.ourPick(m, CDLModel.forecast(d, m.team1, m.team2, m.season, m.best_of));
      row.winner = k.even ? { text: "Too close to call", prob: 0.5 } : { text: k.fav + " to win", prob: k.pFav };
      setResult(row, R.forCdl(m));
      row.spread = { text: k.spread.label + " maps" };
      if (k.total) row.total = { text: (k.total.over >= 0.5 ? "Over " : "Under ") + k.total.line + " maps" };
      return row;
    });
    return [...done, ...open];
  }

  async function rowsFor(sport, day) {
    await R.ready();
    sport.failed = !!sport.espn && easternDays(day).some((d) => days.get(sport.id + "|" + d)?.warning);
    if (sport.file) {
      const d = await file(sport.file);
      const starts = sport.espn ? gamesOn(sport.id, day).map((g) => Date.parse(g.date)) : [];
      for (const m of d ? [...d.upcoming, ...(d.recent || [])] : []) starts.push(Date.parse(m.kickoff || m.date));
      const now = Date.now();
      const begun = starts.some((t) => t <= now && localDate(new Date(t)) === day);
      const ledger = begun ? (await file("tracker"))?.ledger : null;
      if (sport.id === "CDL") {
        await window.JLMarket.ready();
        return cdlRows(day, d, ledger);
      }
      return soccerRows(sport, day, d, ledger);
    }
    const games = gamesOn(sport.id, day);
    if (!games.length) return [];
    const name = { NFL: "nfl", NBA: "nba", NCAAF: "cfb" }[sport.id];
    const [model] = await Promise.all([games.some(upcoming) ? file(name) : null, predReady(sport.id), RES.load()]);
    return games.map((g) => slateRow(sport.id, g, model));
  }

  // ------------------------------------------------------------ page
  const time = (ms) => new Date(ms).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const plural = (n, one) => n + " " + one + (n === 1 ? "" : "s");
  function bet(tr, label, x, call) {
    const td = el("div", null, tr, "td-bet" + (x?.result ? " td-" + x.result : ""));
    el("span", label, td, "td-k");
    const v = el("span", null, td, "td-v");
    el("b", x ? x.text : "—", v);
    if (x && Number.isFinite(x.price)) el("span", " at " + R.american(x.price), v, "td-prob");
    else if (x && Number.isFinite(x.prob)) el("span", " " + pct(x.prob), v, "td-prob");
    if (MARK[x?.result]) el("span", " " + MARK[x.result], v, "td-mark").setAttribute("aria-label", SAID[x.result]);
    if (x?.note) el("small", x.note, v);
    if (call) R.draw(td, call, "line");
  }
  function drawRow(box, r) {
    const live = r.state === "in";
    const tr = el("article", null, box, "td-row" + (live ? " td-live" : ""));
    const when = el("div", null, tr, "td-when");
    if (live) el("span", "LIVE", when, "td-tag");
    el("span", r.state === "pre" && !r.status.match(/^(started|postponed|canceled|delayed)/i) ? (r.timed ? time(r.start) : "Time not set") : r.status, when);
    const teams = el("div", null, tr, "td-teams");
    const nums = r.teams.map((t) => (t.score === "" ? NaN : Number(t.score)));
    r.teams.forEach((t, i) => {
      const d = el("div", null, teams, "td-team" + (r.completed && nums[i] > nums[1 - i] ? " td-won" : ""));
      logo({ team: { logo: t.logo, abbreviation: t.code } }, d);
      el("span", t.name, d, "td-name");
      if (t.score !== "") el("b", String(t.score), d, "td-score");
    });
    if (!r.call && !r.main && !r.winner && !r.spread && !r.total) {
      el("div", r.state === "pre" && r.start > Date.now() ? "No pick yet" : "No pick was saved", tr, "td-none");
      return;
    }
    if (r.main) bet(tr, r.call ? { best: "Our pick", lean: "Our lean", pass: "Model lean" }[r.call.call] : "Our pick", r.main, r.call);
    else bet(tr, "To win", r.winner && { ...r.winner, price: null, note: r.call?.reason || r.winner.note }, r.call);
    if (r.main?.market === "spread") bet(tr, "To win", r.winner && { ...r.winner, note: "" });
    else bet(tr, "Spread", r.spread);
    bet(tr, "Total", r.total);
  }
  // Today's parlay, or a line that says there isn't one. Shown only for the file's own day.
  const WEAK = {
    payout: "today’s strong picks don’t add up to about 2x.",
    legs: "at least one leg is under our usual cutoff.",
    thin: "it’s the best of a thin day.",
  };
  function drawParlay(day, d, rows) {
    const box = $("td-parlay");
    box.replaceChildren();
    const p = d?.parlay;
    if (!d || d.date !== day || (p && !p.tested)) return;
    if (!p) {
      if (rows.length) el("p", d.parlay_note, box, "td-noparlay");
      return;
    }
    const games = p.legs.map((l) => rows.find((r) => r.key === l.key));
    const legs = p.legs.map((l, i) => (games[i]?.wonBy ? (games[i].wonBy === l.team ? "hit" : "miss") : ""));
    const result = legs.includes("miss") ? "miss" : legs.every((x) => x === "hit") ? "hit" : "";
    const head = el("div", null, box, "dayhead");
    el("h2", "Today’s parlay", head);
    const sum = el("span", "Pays about " + p.payout_multiple.toFixed(1) + "x · " + pct(p.combined_model_prob) + " to hit", head, "td-paysum" + (result ? " td-" + result : ""));
    if (result) el("span", " " + MARK[result], sum, "td-mark").setAttribute("aria-label", SAID[result]);
    const c = R.parlay("mixed");
    if (c && !result) {
      const said = el("p", null, box, "td-parlaycall");
      R.draw(said, c, "tag");
      el("span", " " + c.reason, said);
    }
    if (WEAK[p.step]) el("p", "Below our usual standard: " + WEAK[p.step], box, "td-weak");
    const list = el("div", null, box, "td-rows");
    p.legs.forEach((l, i) => {
      const tr = el("div", null, list, "td-leg" + (legs[i] ? " td-" + legs[i] : ""));
      const name = el("div", null, tr);
      el("b", games[i]?.names ? games[i].names[l.team] + " to win" : l.label, name);
      el("span", " at " + R.american(l.ask), name, "td-prob");
      if (legs[i]) el("span", " " + MARK[legs[i]], name, "td-mark").setAttribute("aria-label", SAID[legs[i]]);
      el("small", (SPORTS.find((x) => x.id === { nfl: "NFL", nba: "NBA", cfb: "NCAAF" }[l.sport])?.label || l.sport) + " · " + (games[i]?.state === "in" ? "Live" : legs[i] ? "Final" : time(Date.parse(l.starts))) + " · our confidence " + pct(l.own), name);
      const link = /^https:\/\/kalshi\.com\//.test(l.url || "") && el("a", "Kalshi ↗", tr, "td-more");
      if (link) Object.assign(link, { href: l.url, target: "_blank", rel: "noopener noreferrer" });
    });
    const notes = ["Each leg is that team to win, at the price when we picked it. It can come from a game we pass on as a single bet."];
    if (p.price_now && Math.abs(p.price_now - p.price_product) >= 0.02) notes.push("At today’s latest prices it pays about " + (1 / p.price_now).toFixed(1) + "x.");
    if (!result && p.changed.length) notes.push("Our pick has changed since: " + p.changed.join(", ") + ". We would skip it now.");
    const t = p.tested;
    notes.push(t.hits + " of " + t.parlays + " past parlays picked this way hit (" + pct(t.hits / t.parlays) + ")" + (p.step === "usual" ? ", about break-even after fees." : "."));
    el("p", notes.join(" "), box, "td-parlaynote");
  }
  function draw(day, results) {
    const all = results.flatMap((r) => r.rows);
    const count = (f) => all.filter(f).length;
    const live = count((r) => r.state === "in"),
      done = count((r) => r.completed);
    // A game we passed on isn’t one of our picks.
    const right = count((r) => r.main?.result === "hit" && r.call?.call !== "pass"),
      wrong = count((r) => r.main?.result === "miss" && r.call?.call !== "pass");
    $("td-date").textContent = new Date(day + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    $("td-summary").textContent = [
      all.length || !results.some((r) => r.sport.failed) ? plural(all.length, "game") : "",
      live ? live + " live" : "",
      done ? done + " final" : "",
      right + wrong ? "our picks: " + right + " right, " + wrong + " wrong" : "",
    ].filter(Boolean).join(" · ");
    const list = $("td-list");
    list.replaceChildren();
    for (const { sport, rows } of results) {
      if (!rows.length) continue;
      const sec = el("section", null, list, "td-sport");
      const head = el("div", null, sec, "dayhead");
      el("h2", sport.label, head);
      el("a", "All " + sport.label + " picks →", head, "td-more").href = sport.page;
      const box = el("div", null, sec, "td-rows");
      rows.sort((a, b) => a.start - b.start);
      for (const r of rows) drawRow(box, r);
    }
    if (!all.length) el("p", results.some((r) => r.sport.failed) ? "The schedule can’t be read right now. Try again in a minute." : "No games today.", list, "empty");
    drawIdle(results);
    const bad = results.filter((r) => r.sport.failed).map((r) => r.sport.label);
    $("td-status").textContent = bad.length ? "Couldn’t update scores for " + bad.join(", ") + ", so they may be old." : "";
  }
  // Sports without a game today, with the day they play next.
  function drawIdle(results) {
    const box = $("td-idle");
    box.replaceChildren();
    const idle = results.filter((r) => !r.rows.length && !r.sport.failed);
    if (!idle.length) return;
    el("h2", "No games today", box);
    const ul = el("ul", null, box);
    for (const { sport } of idle) {
      const li = el("li", null, ul);
      el("a", sport.label, li).href = sport.page;
      const t = next[sport.id];
      if (t !== undefined)
        el("span", t ? "Next: " + new Date(t).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) : "None in the next week", li);
    }
  }
  async function findNext(sport, day) {
    const later = (ms) => Number.isFinite(ms) && localDate(new Date(ms)) > day;
    let starts = [];
    if (sport.file) starts = ((await file(sport.file))?.upcoming || []).map((m) => Date.parse(m.kickoff || (m.date.length > 10 ? m.date : m.date + "T12:00:00")));
    else {
      const ahead = await Promise.all(Array.from({ length: LOOKAHEAD }, (_, i) => getDay(sport.id, shift(day, i + 1))));
      if (ahead.some((r) => r.warning)) return;
      starts = ahead.flatMap((r) => r.games).map((g) => Date.parse(g.date));
    }
    starts = starts.filter(later);
    next[sport.id] = starts.length ? Math.min(...starts) : null;
  }

  let shownDay = null;
  async function show() {
    const mine = ++token,
      day = today();
    await RES.load(); // the saved games, for parlay legs too
    const [parlay, ...results] = await Promise.all([file("mixed_picks"), ...SPORTS.map(async (sport) => ({ sport, rows: await rowsFor(sport, day) }))]);
    if (mine !== token) return;
    draw(day, results);
    drawParlay(day, parlay, results.flatMap((r) => r.rows));
    if (shownDay !== day) {
      shownDay = day;
      for (const k of Object.keys(next)) delete next[k];
      Promise.all(results.filter((r) => !r.rows.length).map((r) => findNext(r.sport, day).catch(() => {}))).then(() => {
        if (mine === token) drawIdle(results);
      });
    }
  }
  // list: the ESPN (Eastern) days to read again; every day on the page when left out.
  async function refresh(list) {
    const want = easternDays(today());
    const read = list ? want.filter((d) => list.includes(d) || !days.has("NFL|" + d)) : want;
    await readDays(SPORTS.filter((s) => s.espn), read);
    await show();
    if (SPORTS.some((s) => s.failed)) throw Error("Some scores could not be read");
  }
  // The ESPN games on the page now, for the live score timer.
  const games = () => SPORTS.filter((s) => s.espn).flatMap((s) => gamesOn(s.id, today()));

  window.JLToday = { refresh, games };
  // v0.21.31 live scores: read again on its own while a game is on (live_scores.js).
  async function readLive(list) {
    const states = () => games().map((g) => g.id + g.state).join();
    const was = states();
    await refresh(list);
    if (was === states()) return;
    await Promise.all([window.JLResults.reload(), R.reload()]); // a game started or ended: use the pick saved at kickoff
    await show();
  }
  $("td-reload").onclick = () => refresh().catch(() => {});
  refresh().catch((e) => {
    if (!$("td-list").children.length) $("td-status").textContent = "Today’s games can’t be loaded right now. Try again in a minute.";
    console.warn(e.message);
  });
  if (window.JLLive) window.JLLive.watch({ games, fetch: readLive, note: $("td-live") });
})();
