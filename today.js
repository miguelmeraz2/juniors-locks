"use strict";
/* The home page: Today's Locks, Today's Games, Player Props, Bet Builder and Model Performance.
   Nothing is worked out here. The result on each card and prop is recommend.js's, the same one as on
   every other page, and game_card.js draws it. Started games show the pick saved before the start:
     NFL, NBA, college football  results.js (saved picks, grades)
     soccer and CDL              the Pick tracker, which locked them before the start
   The parlay is model/mixed_parlay.py's, its legs graded from the games here.
   window.JLToday.refresh(days) re-reads the scores and redraws; it rejects if a scoreboard can't be read.
   window.JLToday.open(section) scrolls to a section; shell.js calls it. */
(function () {
  const SPORTS = [
    { id: "NFL", label: "NFL", page: "slate.html?sport=NFL", espn: true },
    { id: "NBA", label: "NBA", page: "slate.html?sport=NBA", espn: true },
    { id: "NCAAF", label: "NCAAF", page: "slate.html?sport=NCAAF", espn: true },
    { id: "CDL", label: "CDL", page: "cdl.html", file: "cdl" },
    { id: "EPL", label: "EPL", page: "epl.html", espn: true, file: "epl" },
    { id: "LALIGA", label: "La Liga", page: "laliga.html", espn: true, file: "laliga" },
  ];
  Object.assign(routes, { LALIGA: "soccer/esp.1", EPL: "soccer/eng.1" }); // read by getDay() in slate.js
  const LOOKAHEAD = 7; // days searched for a sport's next games when it has none today
  const MARK = { hit: "✓", miss: "✗", push: "Push" };
  const SAID = { hit: "right", miss: "wrong", push: "push" };
  const L = window.JLSoccerLines,
    R = window.JLRecommend,
    K = window.JLCard,
    PB = window.JLParlayBuilder,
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
  // What game_card.js draws, plus: rec (recommend.js's result, before the start), main (our saved pick
  // on a started game), and key, names and wonBy, which grade the parlay's legs.
  const upcoming = (g) => g.state === "pre" && Date.parse(g.date) > Date.now();
  const teamName = (id, t) => (id === "NCAAF" ? t.team.location : t.team.shortDisplayName) || t.team.displayName;
  function espnRow(id, g) {
    const pre = g.state === "pre";
    const team = (t, name) => ({ fav: id + ":" + t.team.id, name: name || teamName(id, t), code: t.team.abbreviation, logo: t.team.logo, color: t.team.color, record: t.records?.find((x) => x.type === "total")?.summary, score: pre ? "" : (t.score ?? "") });
    return { venue: g.venue, start: Date.parse(g.date), timed: true, state: g.state, status: g.status === "FT" ? "Final" : g.status, completed: g.completed, teams: [team(g.away), team(g.home)], team };
  }
  // rec.projected is {away, home}; the card lists the teams in its own order.
  function setResult(row, rec, homeFirst) {
    row.rec = rec || null;
    const p = rec?.projected;
    if (p) (homeFirst ? [p.home, p.away] : [p.away, p.home]).forEach((x, i) => (row.teams[i].projected = x));
    return row;
  }
  function slateRow(id, g) {
    const row = espnRow(id, g);
    if (id !== "EPL" && id !== "LALIGA") row.href = "slate.html?sport=" + id + "&game=" + g.id;
    const side = (home) => teamName(id, home ? g.home : g.away) + " to win";
    const kept = RES.saved(id, g);
    if (kept) {
      row.key = kept.key; // how a parlay leg finds its game
      row.names = { [kept.home]: teamName(id, g.home), [kept.away]: teamName(id, g.away) };
    }
    if (upcoming(g)) return setResult(row, R?.forGame(id, g));
    const early = R?.forGame(id, g);
    if (early?.key) row.rec = early; // its result before the start
    let storage = null;
    try { storage = localStorage; } catch {}
    const rec = kept || RES.local(id, g, storage);
    if (!rec) return row;
    const final = RES.finalScore(g);
    if (final && final.home !== final.away) row.wonBy = final.home > final.away ? rec.home : rec.away;
    for (const x of RES.grade(rec, final)) {
      if (!x.main) continue;
      const text = x.market === "winner" ? side(x.side === "home") : x.label.replace(x.pick, () => teamName(id, x.side === "home" ? g.home : g.away));
      row.main = { text, price: x.ask, result: x.result, note: Number.isFinite(x.own) ? "Our confidence was " + pct(x.own) + "." : "" };
    }
    return row;
  }

  // Soccer and CDL: the bet as it stood before the start. rec is the match's saved result (recommend.js);
  // names gives this page's name for each side.
  function kept(rec, names) {
    const p = rec?.key && rec.pick;
    if (!p) return null;
    const team = p.team_side === "draw" ? "Draw" : names[p.team_side],
      line = p.line || 0;
    return { team, line, text: team === "Draw" ? team : team + (line ? " −" + Math.abs(line) : " to win"), price: p.ask };
  }
  // The same from the Pick tracker, for matches that started before their result was saved.
  function locked(ledger, sport, names, start) {
    const x = (ledger || []).find(
      (r) => r.sport === sport && r.category === "model_pick" && names.includes(r.game) && Math.abs(Date.parse(r.starts) - start) < 36 * 36e5,
    );
    if (!x) return null;
    const line = / wins by 2\+$/.test(x.label) ? -1.5 : 0;
    const team = x.label === "Draw" ? "Draw" : x.label.replace(/ (wins( by 2\+)?|to win)$/, "");
    return { team, line, text: team === "Draw" ? team : team + (line ? " −1.5" : " to win"), price: x.ask };
  }
  // score: {team name: goals or maps}, or null before the end.
  function setLocked(row, rec, pick, score) {
    row.rec = rec?.key ? rec : null;
    if (!pick) return;
    if (score) {
      const lead = pick.team === "Draw" ? null : score[pick.team] - Math.max(...Object.keys(score).filter((k) => k !== pick.team).map((k) => score[k]));
      const [a, b] = Object.values(score);
      if (lead === null || Number.isFinite(lead)) pick.result = (lead === null ? a === b : lead + pick.line > 0) ? "hit" : "miss";
    }
    row.main = pick;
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
        if (start > Date.now()) return setResult(row, R?.forSoccer(u), true);
        row.status = "Started";
        const rec = R?.forSoccer(u);
        setLocked(row, rec, kept(rec, { home: u.home_short, away: u.away_short }) || locked(ledger, sport.file, [u.home_short + " vs " + u.away_short], start));
        return row;
      });
    }
    return games.map((g) => {
      const row = espnRow(sport.id, g),
        home = clubOf(d, g.home),
        away = clubOf(d, g.away);
      row.teams = [row.team(g.home, home.short), row.team(g.away, away.short)]; // soccer lists the home side first
      const u = list.find((x) => x.home === home.full && x.away === away.full && Math.abs(Date.parse(x.kickoff || x.date) - row.start) < 36 * 36e5);
      if (upcoming(g)) return setResult(row, u && R?.forSoccer(u), true);
      const f = RES.finalScore(g);
      const rec = u && R?.forSoccer(u);
      setLocked(row, rec, kept(rec, { home: home.short, away: away.short }) || locked(ledger, sport.file, [home.short + " vs " + away.short], row.start), f && { [home.short]: f.home, [away.short]: f.away });
      return row;
    });
  }
  const cdlSides = (rec) => ({ home: rec?.home_name, away: rec?.away_name });
  function cdlRows(day, d, ledger) {
    if (!d) return [];
    const make = (m, score) => {
      const team = (name, i) => ({ name, code: name.slice(0, 3).toUpperCase(), logo: null, score: score ? score[i] : "" });
      return { start: Date.parse(m.date), timed: true, state: "pre", status: "", teams: [team(m.team1, 0), team(m.team2, 1)] };
    };
    const on = (m) => localDate(new Date(m.date)) === day;
    const names = (m) => [m.team1 + " vs " + m.team2, m.team2 + " vs " + m.team1];
    const done = d.recent.filter(on).map((m) => {
      const row = make(m, m.score);
      row.state = "post";
      row.status = "Final";
      row.completed = true;
      const rec = R?.forCdl(m);
      setLocked(row, rec, kept(rec, cdlSides(rec)) || locked(ledger, "cdl", names(m), row.start), { [m.team1]: m.score[0], [m.team2]: m.score[1] });
      return row;
    });
    const open = d.upcoming.filter((m) => on(m) && m.date > d.data_through).map((m) => {
      const row = make(m);
      if (row.start <= Date.now()) {
        row.status = "Started";
        const rec = R?.forCdl(m);
        setLocked(row, rec, kept(rec, cdlSides(rec)) || locked(ledger, "cdl", names(m), row.start));
        return row;
      }
      setResult(row, R?.forCdl(m), true);
      return row;
    });
    return [...done, ...open];
  }

  async function rowsFor(sport, day) {
    await R?.ready();
    sport.failed = !!sport.espn && easternDays(day).some((d) => days.get(sport.id + "|" + d)?.warning);
    if (sport.file) {
      const d = await file(sport.file);
      const starts = sport.espn ? gamesOn(sport.id, day).map((g) => Date.parse(g.date)) : [];
      for (const m of d ? [...d.upcoming, ...(d.recent || [])] : []) starts.push(Date.parse(m.kickoff || m.date));
      const now = Date.now();
      const begun = starts.some((t) => t <= now && localDate(new Date(t)) === day);
      const ledger = begun ? (await file("tracker"))?.ledger : null;
      if (sport.id === "CDL") return cdlRows(day, d, ledger);
      return soccerRows(sport, day, d, ledger);
    }
    const games = gamesOn(sport.id, day);
    if (!games.length) return [];
    await RES.load();
    return games.map((g) => slateRow(sport.id, g));
  }

  // ------------------------------------------------------------ page
  const time = (ms) => new Date(ms).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const plural = (n, one) => n + " " + one + (n === 1 ? "" : "s");
  function card(box, sport, r) {
    const m = r.main;
    return K.draw(box, {
      ...r, sport: sport.label, href: r.href || sport.page, row: r.rec,
      result: m && { text: m.text, price: Number.isFinite(m.price) ? L.american(m.price) : "", result: m.result, note: m.note },
    });
  }
  // One bet on one line: its label, game, odds, our chance and result.
  const PAGES = Object.fromEntries([["nfl", "NFL"], ["nba", "NBA"], ["cfb", "NCAAF"], ["cdl", "CDL"], ["epl", "EPL"], ["laliga", "LALIGA"]].map(([k, id]) => [k, SPORTS.find((s) => s.id === id).page]));
  function betRow(ol, x, href, where) {
    const p = x.pick, li = el("li", null, ol, "td-prop");
    el("span", String(ol.children.length), li, "td-n");
    const name = el("div", null, li);
    const b = el(href ? "a" : "b", p.label, name);
    if (href) b.href = href;
    el("small", [where, x.start && K.when(Date.parse(x.start))].filter(Boolean).join(" · "), name);
    const nums = el("div", null, li, "td-pnums");
    el("b", p.odds || "—", nums);
    if (Number.isFinite(p.own)) el("small", pct(p.own) + " our chance", nums);
    el("span", K.TIER[x.call], li, "gc-tag gc-" + x.call).title = x.reason || "";
    return li;
  }
  // Today's Locks: every Best Pick still to start, strongest first. With none, say so and show the closest leans.
  function drawLocks(results, games) {
    const box = $("td-locks");
    box.replaceChildren();
    const open = results.flatMap(({ sport, rows }) => rows.map((r) => ({ sport, r }))).filter(({ r }) => r.rec && r.state === "pre" && r.start > Date.now());
    const by = (call) => open.filter(({ r }) => r.rec.call === call).sort((a, b) => (b.r.rec.pick?.own ?? 0) - (a.r.rec.pick?.own ?? 0));
    const best = by("best");
    if (!best.length) {
      const leans = by("lean").slice(0, 2);
      const none = el("div", null, box, "td-nolock");
      el("b", !games ? "No games today" : open.length ? "No Best Pick right now" : "No Best Pick left today", none);
      const next = R ? ["nfl", "nba", "cfb", "epl", "laliga", "cdl"].flatMap((k) => R.games(k)).filter((x) => x.call === "best" && localDate(new Date(x.start)) > today()).sort((a, b) => a.start.localeCompare(b.start) || b.pick.own - a.pick.own) : [];
      el("p", !games ? "The next game day for each sport is below." : !open.length ? "Every game with a result has started." : leans.length ? "Nothing meets every rule, so we wouldn’t bet. These come closest." : "Nothing meets every rule, so we wouldn’t bet. Passing is a real answer.", none);
      if (next.length) {
        el("h3", "Next Best Picks", box, "td-next");
        const ol = el("ol", null, box, "td-props");
        for (const x of next.slice(0, 5)) betRow(ol, x, PAGES[x.sport], x.away_name + " at " + x.home_name);
      }
      if (!leans.length) return;
      best.push(...leans);
    }
    const grid = el("div", null, box, "grid");
    for (const { sport, r } of best) card(grid, sport, r);
  }
  // Today's parlay, or a line that says there isn't one (parlay_card.js draws it).
  const LEAGUE = { nfl: "NFL", nba: "NBA", cfb: "NCAAF", epl: "EPL", laliga: "La Liga" };
  // Parlays made until v0.21.54 that were under the usual standard.
  const WEAK = {
    legs: "at least one leg is under our Take it cutoff.",
    any: "today’s picks to win don’t pay about 2x together, so it uses other bets too.",
    payout: "today’s strong picks don’t add up to about 2x.", // the last two were made until v0.21.53
    thin: "it’s the best of a thin day.",
  };
  async function drawParlay(day, d, rows) {
    const box = $("td-parlay"),
      card = { title: "Parlay of the day", sport: "mixed" };
    const p = d?.date === day ? d.parlay : null;
    if (!p?.legs) {
      window.JLParlayCard.draw(box, { ...card, none: !d ? "The parlay can’t be loaded right now. Try again in a minute." : d.date === day ? d.parlay_note : "Today’s parlay isn’t out yet. It appears after the first price update of the day." });
      return;
    }
    const games = p.legs.map((l) => rows.find((r) => r.key === l.key));
    const toWin = (l) => l.kind === "moneyline" && l.side === "yes";
    // A pick to win is graded from the score here; any other bet by Kalshi's result in the Pick tracker.
    const begun = p.legs.some((l) => !toWin(l) && Date.parse(l.starts) <= Date.now());
    const ledger = begun ? (await file("tracker"))?.ledger : null;
    const kept = ledger?.find((x) => x.category === "parlay" && x.sport === "mixed" && x.date === d.date && x.legs.length === p.legs.length && x.legs.every((a) => p.legs.some((b) => a.ticker === b.ticker && a.side === b.side)));
    const marks = p.legs.map((l, i) => {
      if (toWin(l)) return games[i]?.wonBy ? (games[i].wonBy === l.team ? "hit" : "miss") : "";
      return { won: "hit", lost: "miss" }[kept?.legs.find((x) => x.ticker === l.ticker && x.side === l.side)?.result] || "";
    });
    const over = marks.includes("miss") || marks.every((m) => m === "hit");
    const notes = [];
    const from = Object.entries(p.considered || {}).sort((a, b) => b[1] - a[1]);
    if (from.length) notes.push("Picked from " + from.reduce((n, x) => n + x[1], 0) + " bets on today’s games (" + from.map(([s, n]) => (LEAGUE[s] || s) + " " + n).join(", ") + "): winners, spreads, totals and props. It stays the same all day.");
    if (p.price_now && Math.abs(p.price_now - p.price_product) >= 0.02) notes.push("The prices are from when we picked it. At the latest ones it pays about " + (1 / p.price_now).toFixed(1) + "x.");
    if (!over && p.changed.length) notes.push("Our pick has changed since: " + p.changed.join(", ") + ". We would skip it now.");
    window.JLParlayCard.draw(box, {
      ...card, parlay: p, marks, notes,
      warn: WEAK[p.step] ? ["Below our usual standard: " + WEAK[p.step]] : [],
      name: (l, i) => (toWin(l) && games[i]?.names?.[l.team] ? games[i].names[l.team] + " to win" : ""),
      state: (l, i) => (games[i]?.state === "in" ? "Live" : marks[i] ? "Final" : ""),
      more: { href: "#builder", text: "Bet Builder →" },
    });
  }
  function draw(day, results) {
    const all = results.flatMap((r) => r.rows);
    const count = (f) => all.filter(f).length;
    const live = count((r) => r.state === "in"),
      done = count((r) => r.completed);
    const right = count((r) => r.main?.result === "hit"),
      wrong = count((r) => r.main?.result === "miss");
    $("td-date").textContent = new Date(day + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    $("td-summary").textContent = [
      all.length || !results.some((r) => r.sport.failed) ? plural(all.length, "game") : "",
      live ? live + " live" : "",
      done ? done + " final" : "",
      right + wrong ? "our picks: " + right + " right, " + wrong + " wrong" : "",
    ].filter(Boolean).join(" · ");
    drawLocks(results, all.length);
    const list = $("td-list");
    list.replaceChildren();
    const rank = (r) => [r.teams.some((t) => t.fav && K.isFav(t.fav)) ? 0 : 1, r.state === "in" ? 0 : r.completed ? 2 : 1, r.start];
    const order = (a, b) => { const x = rank(a), y = rank(b), i = x.findIndex((v, n) => v !== y[n]); return i < 0 ? 0 : x[i] - y[i]; };
    for (const { sport, rows } of results) {
      if (!rows.length) continue;
      const sec = el("section", null, list, "td-sport");
      const head = el("div", null, sec, "dayhead");
      el("h3", sport.label, head);
      el("a", "All " + sport.label + " games →", head, "td-more").href = sport.page;
      const box = el("div", null, sec, "grid");
      for (const r of [...rows].sort(order)) card(box, sport, r);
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
    el("h3", "No games today", box);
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

  // ------------------------------------------------------------ player props
  // recommend.js lists the props that beat Kalshi's price. The rest of the priced props are a Pass, closest to
  // beating the price first, one line per player.
  const PROPS_SHOWN = 8;
  async function drawProps() {
    const box = $("td-props");
    const [nfl, nba] = await Promise.all([file("daily_picks"), file("nba_picks"), R?.ready()]);
    const now = Date.now(), seen = new Set(), list = [];
    const add = (sport, x) => {
      const who = sport + "|" + x.player;
      if (Date.parse(x.start) <= now || seen.has(who)) return;
      seen.add(who);
      list.push({ ...x, sport });
    };
    const pool = [["nfl", "NFL", nfl], ["nba", "NBA", nba]].flatMap(([k, sport, d]) => {
      const props = (d?.parlay_pool || []).filter((l) => l.kind === "prop");
      const byTicker = new Map(props.map((l) => [l.ticker, l]));
      for (const x of [...(R?.props(k) || [])].sort((a, b) => b.pick.own - a.pick.own)) add(sport, { ...x, player: x.player || byTicker.get(x.pick.ticker)?.player || x.pick.label });
      return props.map((l) => ({ sport, gap: l.model_prob - l.cost, call: "pass", reason: "Our number doesn’t beat the price after Kalshi’s fee.", player: l.player || l.label, game: l.game, start: l.starts, pick: { label: l.label, odds: L.american(l.ask), own: l.model_prob } }));
    });
    for (const x of pool.sort((a, b) => b.gap - a.gap)) add(x.sport, x);
    box.replaceChildren();
    if (!list.length) {
      el("p", "No player props are priced for the next games yet.", box, "empty");
      return;
    }
    if (!list.some((x) => x.call !== "pass")) el("p", "No prop beats Kalshi’s price after the fee right now. The closest come first.", box, "td-parlaynote");
    const ol = el("ol", null, box, "td-props");
    list.forEach((x, i) => (betRow(ol, x, null, x.sport + " · " + x.game).hidden = i >= PROPS_SHOWN));
    if (list.length > PROPS_SHOWN) {
      const b = el("button", "Show all " + list.length, box, "td-all");
      b.type = "button";
      b.onclick = () => { for (const li of ol.children) li.hidden = false; b.remove(); };
    }
  }

  // ------------------------------------------------------------ bet builder: every sport's priced bets in one pool
  async function drawBuilder() {
    const FILES = { NFL: "daily_picks", NBA: "nba_picks", NCAAF: "cfb_picks", EPL: "epl", LALIGA: "laliga" };
    const ids = Object.keys(FILES), pools = {};
    const raw = {};
    await Promise.all(ids.map(async (id) => (pools[id] = PB[id === "EPL" || id === "LALIGA" ? "fromSoccer" : "fromPicksFile"]((raw[id] = await file(FILES[id]))))));
    // v0.21.52 Rate my bet: every open bet for the Kalshi sports (their menu files), the soccer legs as they are.
    const MENUS = { NFL: "model/nfl_menu_results.json", NBA: "model/nba_menu_results.json", NCAAF: "model/cfb_menu_results.json" };
    const menuOf = (id) => (MENUS[id] ? PB.loadMenu(MENUS[id], raw[id]) : Promise.resolve(pools[id]));
    const field = el("label", "Sports ", $("td-builder"), "td-pick");
    const pick = el("select", null, field);
    for (const [v, t] of [["", "All sports"], ...SPORTS.filter((s) => FILES[s.id]).map((s) => [s.id, s.label])]) el("option", t, pick).value = v;
    const b = PB.mount($("td-builder"), { sport: "Today", legs: () => (pick.value ? pools[pick.value] : ids.flatMap((id) => pools[id])),
      menu: () => (pick.value ? menuOf(pick.value) : Promise.all(ids.map(menuOf)).then((m) => m.flat())), empty: "No bets are priced for that sport right now." });
    pick.onchange = () => b.run();
  }

  // ------------------------------------------------------------ model performance: the headline of the full page
  async function drawRecord() {
    const box = $("td-record"), h = (await file("performance"))?.headline;
    box.replaceChildren();
    if (!h) {
      el("p", "The full record of every pick is on the Model performance page.", box, "td-parlaynote");
      return;
    }
    const wl = (x) => (x ? x.won + "–" + x.lost + (x.push ? "–" + x.push : "") : "—");
    const signed = (x, d, unit) => (Number.isFinite(x) ? (x < 0 ? "−" : "+") + Math.abs(x).toFixed(d) + unit : "—");
    const grid = el("div", null, box, "td-stats");
    const stat = (v, k) => { const c = el("div", null, grid); el("b", v, c); el("span", k, c); };
    stat(wl(h.record), "wins and losses");
    stat(signed(h.units, 1, "u"), "units won or lost");
    stat(signed(Number.isFinite(h.roi) ? h.roi * 100 : NaN, 1, "%"), "return on each bet");
    stat(Number.isFinite(h.clv?.beat_rate) ? pct(h.clv.beat_rate) : "—", "beat the closing price");
    const day = (d) => new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
    const said = [h.since && h.through ? "Picks saved before each game, " + day(h.since) + " to " + day(h.through) + "." : "", h.note].filter(Boolean);
    if (said.length) el("p", said.join(" "), box, "td-parlaynote");
  }

  // ------------------------------------------------------------ sections
  const NAMES = ["locks", "games", "props", "builder", "record"];
  const shell = (() => { try { return window.parent !== window ? window.parent.JLShell : null; } catch { return null; } })();
  let want = null; // the section asked for; kept in place while the page above it loads, until the reader scrolls
  const place = () => { if (want) want === "locks" ? scrollTo(0, 0) : $(want).scrollIntoView(); };
  function open(name) {
    if (!NAMES.includes(name)) return;
    want = name;
    place();
  }
  for (const e of ["wheel", "touchmove", "keydown", "pointerdown"]) addEventListener(e, () => (want = null), { passive: true });
  addEventListener("scroll", () => {
    if (want || !shell) return;
    const end = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
    shell.seen(end ? NAMES.at(-1) : NAMES.findLast((n) => $(n).getBoundingClientRect().top < innerHeight / 3) || NAMES[0]);
  }, { passive: true });

  let shownDay = null;
  async function show() {
    const mine = ++token,
      day = today();
    await RES.load(); // the saved games, for parlay legs too
    const [parlay, ...results] = await Promise.all([file("mixed_picks"), ...SPORTS.map(async (sport) => ({ sport, rows: await rowsFor(sport, day) }))]);
    if (mine !== token) return;
    draw(day, results);
    drawParlay(day, parlay, results.flatMap((r) => r.rows));
    place();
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

  window.JLToday = { refresh, games, open };
  open(shell?.route()?.section || location.hash.slice(1) || "locks");
  for (const f of [drawProps, drawBuilder, drawRecord]) f().then(place, (e) => console.warn(e.message));
  // v0.21.31 live scores: read again on its own while a game is on (live_scores.js).
  async function readLive(list) {
    const states = () => games().map((g) => g.id + g.state).join();
    const was = states();
    await refresh(list);
    if (was === states()) return;
    await Promise.all([RES.reload(), R?.reload()]); // a game started or ended: use the pick saved at kickoff
    await show();
  }
  $("td-reload").onclick = () => refresh().catch(() => {});
  refresh().catch((e) => {
    if (!$("td-list").children.length) $("td-status").textContent = "Today’s games can’t be loaded right now. Try again in a minute.";
    console.warn(e.message);
  });
  if (window.JLLive) window.JLLive.watch({ games, fetch: readLive, note: $("td-live") });
})();
