"use strict";
/* v0.21.18 Parlay builder, v0.21.20 Bet Builder. The user types the odds they want (American,
   −1000 to +1000) and picks 1 to 5 legs; the builder returns the single bet or combination of
   legs most likely to hit (by the site's own chance for each leg) that pays at least that much.

   window.JLParlayBuilder
     .parseOdds(text)                  "+200", "200", "-150", "−150" -> {odds} or {error}
     .build(legs, {target, n, kinds})  pure search, returns {legs, prob, market, decimal, american} or {error}
     .fromPicksFile(data)              legs from a Kalshi picks file (NFL, NBA, college football)
     .fromSoccer(data)                 legs from a soccer league file (model/laliga_results.json, model/epl_results.json); fromLaLiga is the same
     .fromCDL(R, forecast)             legs from model/cdl_results.json (model only, no prices)
     .mount(root, {sport, legs, note}) the builder card

   A leg: {id, label, game, group, kind:"prop"|"game", start (ms or null), price (0-1, what one
   contract costs including Kalshi's fee; the fair price when there is no market),
   prob (our chance), market (Kalshi's chance or null), url, priced (bool)}.
   One leg per game, so the legs do not depend on each other and their chances multiply. */
(function () {
  const TARGETS = [100, 150, 200, 250, 300, 400, 500, 600, 700, 800, 900, 1000]; // examples only
  const MAX_ODDS = 1000; // the box takes −1000 to +1000
  // v0.21.18 leg rules from the 2026 Kalshi backtests (model-tuning-2026-12-14, 16,530 settled
  // NFL markets): Kalshi's cheap contracts hit less often than priced (props 5-10¢ won 6.0% vs
  // 7.5% priced; 0-5¢ won 2.9% vs 3.5%; game markets 10-20¢ won 14.3% vs 16.1%), and on a cheap
  // contract the bid-ask gap is a big share of the price. Near-certain legs ran a little rich too
  // (game markets 80-90¢ won 81.6% vs 84.8% priced; props 90-95¢ won 89.8% vs 91.7%) and add
  // almost no payout. Legs priced 12-90¢ were priced fairly, so the builder works in that range.
  const MIN_PRICE = 0.12; // Kalshi ask: long shots under 12¢ are overpriced
  const MAX_PRICE = 0.9; // near-certain legs: slightly overpriced, and they add fees but little payout
  // Skip wide books: the bid-ask gap is a hidden cost. At most 6¢, and at most a quarter of the
  // ask on cheap legs (a 9-15¢ book costs 40% of the price), with 2¢ always allowed.
  const maxGap = (ask) => Math.min(0.06, Math.max(0.02, 0.25 * ask));
  const LALIGA_MODEL_WEIGHT = 0.1; // La Liga leg chance = Kalshi + 10% of the model's gap (as NFL)
  const BAND = 1.4; // prefer profits within 1.4x of the target's, so +200 does not return +450
  const hiOf = (lo) => 1 + (lo - 1) * BAND; // decimal odds: −200 (1.5) allows up to 1.7 (−143)
  const STEP = 0.004; // payout grid for the search (log scale, 0.4%)

  const decOf = (am) => (am >= 100 ? 1 + am / 100 : 1 + 100 / Math.abs(am));
  // American odds typed by the user. −100 and +100 are the same (even money); anything between
  // −100 and +100 isn't American odds.
  function parseOdds(text) {
    const t = String(text == null ? "" : text).trim().replace(/[−–—]/g, "-").replace(/\s+/g, "").toLowerCase();
    if (t === "even" || t === "ev" || t === "evens") return { odds: 100 };
    if (!/^[+-]?\d+(\.\d+)?$/.test(t)) return { error: "Type American odds, like +200 or −150." };
    const v = Math.round(+t);
    if (Math.abs(v) > MAX_ODDS) return { error: "Odds go up to +" + MAX_ODDS + " and down to −" + MAX_ODDS + "." };
    if (Math.abs(v) < 100) return { error: "American odds start at ±100 (even money). Try +" + Math.max(100, Math.abs(v)) + " or −" + Math.max(100, Math.abs(v)) + "." };
    return { odds: v === -100 ? 100 : v };
  }
  const amOf = (d) => (d >= 2 ? "+" + Math.round((d - 1) * 100) : "−" + Math.round(100 / (d - 1)));
  const pct = (x, d = 0) => (x == null || !Number.isFinite(+x) ? "—" : (x * 100).toFixed(d) + "%");
  const cents = (x) => (x == null ? "—" : Math.round(x * 100) + "¢");

  // Best combination of exactly n legs, at most one per group, with payout >= target decimal
  // and <= hi, maximising the product of chances. Dynamic programme over groups.
  function search(groups, n, lo, hi) {
    const L = Math.log(hi),
      B = Math.ceil(L / STEP) + 1;
    // dp[k] = Map(bucket -> {lp, ld, legs})
    const dp = Array.from({ length: n + 1 }, () => new Map());
    dp[0].set(0, { lp: 0, ld: 0, legs: [] });
    for (const g of groups) {
      for (let k = n - 1; k >= 0; k--) {
        if (!dp[k].size) continue;
        for (const s of dp[k].values())
          for (const l of g) {
            const ld = s.ld + l.ld;
            if (ld > L + 1e-12) continue;
            const b = Math.min(B, Math.floor(ld / STEP));
            const lp = s.lp + l.lp;
            const cur = dp[k + 1].get(b);
            if (!cur || lp > cur.lp + 1e-12 || (Math.abs(lp - cur.lp) <= 1e-12 && ld > cur.ld)) dp[k + 1].set(b, { lp, ld, legs: s.legs.concat(l) });
          }
      }
    }
    let best = null;
    const need = Math.log(lo) - 1e-9;
    for (const s of dp[n].values()) if (s.ld >= need && (!best || s.lp > best.lp)) best = s;
    return best;
  }

  // v0.21.55 (junior, Dec 31): a parlay's legs have similar odds, as in model/parlay.py. The best-paying
  // leg's profit is at most 1.5 times the least-paying one's; if no set does that, at most 2 times.
  const SIMILAR = [1.5, 2];
  const profit = (price) => (1 - price) / price;
  function searchSimilar(groups, n, lo, hi) {
    const prices = [...new Set(groups.flat().map((l) => l.price))].sort((a, b) => a - b);
    for (const most of SIMILAR) {
      let best = null,
        last = 0;
      for (const low of prices) {
        const high = Math.max(...prices.filter((p) => p >= low && profit(low) <= most * profit(p) + 1e-9));
        if (high <= last) continue; // inside the range before it
        last = high;
        const near = groups.map((g) => g.filter((l) => l.price >= low && l.price <= high)).filter((g) => g.length);
        const s = near.length >= n ? search(near, n, lo, hi) : null;
        if (s && (!best || s.lp > best.lp)) best = s;
      }
      if (best) return best;
    }
    return null;
  }

  const inRange = (p) => p >= MIN_PRICE - 1e-9 && p <= MAX_PRICE + 1e-9;

  function build(all, opt) {
    let target = Math.round(+opt.target || 100);
    if (Math.abs(target) < 100) target = 100;
    target = Math.max(-MAX_ODDS, Math.min(MAX_ODDS, target));
    const n = Math.min(5, Math.max(1, Math.round(+opt.n || 1)));
    const what = n === 1 ? "single bet" : n + "-leg parlay";
    const kinds = opt.kinds || "all";
    const now = opt.now != null ? opt.now : Date.now();
    const lo = decOf(target);
    const legs = (all || []).filter(
      (l) =>
        l && Number.isFinite(l.prob) && l.prob > 0 && l.prob < 1 && Number.isFinite(l.price) &&
        inRange(Number.isFinite(l.ask) && l.ask > 0 ? l.ask : l.price) &&
        !(Number.isFinite(l.ask) && Number.isFinite(l.bid) && l.bid > 0 && l.ask - l.bid > maxGap(l.ask) + 1e-9) &&
        (kinds === "all" || l.kind === kinds) && !(l.start && l.start < now),
    );
    const byGroup = new Map();
    for (const l of legs) {
      const g = l.group || l.game || l.id;
      if (!byGroup.has(g)) byGroup.set(g, []);
      byGroup.get(g).push(Object.assign({}, l, { lp: Math.log(l.prob), ld: -Math.log(l.price) }));
    }
    if (byGroup.size < n)
      return {
        error: byGroup.size
          ? "Only " + byGroup.size + " game" + (byGroup.size === 1 ? "" : "s") + " with open bets right now, so a " + what + " can’t be built (one leg per game). Try fewer legs."
          : "No open bets right now" + (kinds === "all" ? "" : " of that type") + ". Every game may have started, or prices aren’t loaded yet.",
      };
    const groups = [...byGroup.values()];
    const even = n > 1 ? searchSimilar(groups, n, lo, hiOf(lo)) : null;
    const best = even || search(groups, n, lo, hiOf(lo)) || search(groups, n, lo, 1000);
    if (!best) return { error: "No " + what + " pays " + amOf(lo) + " or more with the bets open now. " + (n < 5 ? "Try more legs or smaller odds." : "Try smaller odds.") };
    const picked = best.legs.slice().sort((a, b) => (a.start || 0) - (b.start || 0) || b.prob - a.prob);
    const decimal = Math.exp(best.ld);
    const prob = Math.exp(best.lp);
    const market = picked.every((l) => l.market != null) ? picked.reduce((a, l) => a * l.market, 1) : null;
    const closest = decimal > hiOf(lo) + 1e-9; // nothing in today's bets lands near the target
    return { legs: picked.map(({ lp, ld, ...l }) => l), prob, market, decimal, american: amOf(decimal), target, targetText: amOf(lo), n, pool: legs.length, games: byGroup.size, closest, uneven: n > 1 && !even };
  }

  // ------------------------------------------------------------- adapters
  // A leg's start time: its own, else its game's in the picks file.
  function starter(d) {
    const games = (d && d.games) || [];
    return (l) => {
      if (l.starts) return Date.parse(l.starts);
      const g = games.find((x) => (l.game_key && (x.key === l.game_key || x.game_key === l.game_key)) || (x.away && x.home && l.game === x.away + " @ " + x.home));
      const s = g && (g.kickoff_utc || g.start);
      return s ? Date.parse(s) : null;
    };
  }
  function fromPicksFile(d) {
    if (!d) return [];
    const games = d.games || [];
    const startOf = starter(d);
    const out = new Map();
    const add = (l) => {
      if (!l || !l.ticker || l.ask == null || l.model_prob == null) return;
      if ((l.flags || []).length) return;
      const id = l.ticker + "|" + (l.side || "yes");
      if (out.has(id)) return;
      out.set(id, {
        id,
        label: l.label,
        game: l.game,
        group: l.game_key || l.game,
        kind: l.kind === "prop" ? "prop" : "game",
        start: startOf(l),
        price: l.cost != null ? +l.cost : +l.ask + (+l.fee || 0),
        ask: +l.ask,
        bid: l.bid != null ? +l.bid : null,
        prob: +l.model_prob,
        market: l.market_prob != null ? +l.market_prob : null,
        url: l.url || null,
        player: l.player || null,
        priced: true,
      });
    };
    // v0.21.18: parlay_pool is every clean leg the picks script priced (model.kalshi.parlay_pool):
    // prices from 12¢ to 97¢, so low payouts with many legs can land near the target.
    for (const l of d.parlay_pool || []) add(l);
    for (const k of ["picks", "leans", "top_picks", "best_plays"]) for (const l of d[k] || []) add(l);
    for (const k of ["parlay", "parlay_alt"]) for (const l of (d[k] && d[k].legs) || []) add(l);
    for (const g of games) {
      for (const l of g.legs || []) add(l);
      for (const l of g.top_props || []) add(l);
      add(g.best_leg);
      add(g.best_even_leg);
    }
    return [...out.values()];
  }

  function fromLaLiga(d) {
    const out = [];
    for (const u of (d && d.upcoming) || []) {
      if (u.started) continue;
      const game = u.home_short + " vs " + u.away_short;
      const start = u.kickoff ? Date.parse(u.kickoff) : null;
      for (const m of u.markets || []) {
        if (m.ask == null || m.model == null) continue;
        const ask = +m.ask,
          bid = m.bid != null ? +m.bid : null;
        const mid = bid != null ? (ask + bid) / 2 : ask;
        // Kalshi beat every model we backtested, so the chance leans on Kalshi's price.
        const blend = (mkt, mod) => mkt + LALIGA_MODEL_WEIGHT * (mod - mkt);
        const base = { game, group: u.event_ticker || game + u.date, kind: "game", start, url: m.url || u.url || null, priced: true };
        out.push(Object.assign({}, base, { id: m.ticker, label: m.label, price: ask + (m.fee != null ? +m.fee : fee(ask)), ask, bid, prob: blend(mid, +m.model), market: mid }));
        // The NO side costs 1 − bid (e.g. "Under 2.5 goals"); it is often the likely leg a low payout needs.
        if (bid != null && bid > 0) {
          const nAsk = +(1 - bid).toFixed(4);
          out.push(
            Object.assign({}, base, { id: m.ticker + "|no", label: noLabel(m.label), price: nAsk + fee(nAsk), ask: nAsk, bid: +(1 - ask).toFixed(4), prob: blend(1 - mid, 1 - m.model), market: 1 - mid }),
          );
        }
      }
    }
    return out;
  }

  // Kalshi taker fee per contract on a 100-contract order (as model/kalshi.fee_per_contract).
  function fee(p) {
    return p > 0 && p < 1 ? Math.ceil(Math.round(0.07 * 100 * p * (1 - p) * 100 * 1e6) / 1e6) / 100 / 100 : 0;
  }
  function noLabel(lab) {
    let m;
    if ((m = /^Over (.+)$/.exec(lab))) return "Under " + m[1];
    if ((m = /^(.+) wins$/.exec(lab))) return m[1] + " does not win";
    if ((m = /^(.+) wins by (.+)$/.exec(lab))) return m[1] + " does not win by " + m[2];
    if (lab === "Draw") return "No draw";
    if ((m = /^Both teams score$/i.exec(lab))) return "Not both teams score";
    return "No: " + lab;
  }

  // CDL has no Kalshi prices for every bet type, so each leg is priced at the model's fair odds.
  function fromCDL(R, forecast) {
    const out = [];
    if (!R || !forecast) return out;
    const now = Date.now();
    for (const m of R.upcoming || []) {
      if (!m.date || Date.parse(m.date) < now || (R.data_through && m.date <= R.data_through)) continue;
      let f;
      try {
        f = forecast(m);
      } catch {
        continue;
      }
      if (!f || !Number.isFinite(f.p_win)) continue;
      const need = (m.best_of + 1) / 2;
      const sc = Object.entries(f.scores || {}).map(([k, v]) => [k.split("-").map(Number), v]);
      const sum = (fn) => sc.filter(([s]) => fn(s[0], s[1])).reduce((a, [, v]) => a + v, 0);
      const game = m.team1 + " vs " + m.team2;
      const group = m.match_id || game + m.date;
      const start = Date.parse(m.date);
      const leg = (label, p, k) =>
        p > 0 && p < 1 && out.push({ id: group + "|" + k, label, game, group, kind: "game", start, price: p, ask: null, prob: p, market: null, url: null, priced: false });
      leg(m.team1 + " wins the series", f.p_win, "w1");
      leg(m.team2 + " wins the series", 1 - f.p_win, "w2");
      if (sc.length) {
        leg(m.team1 + " −1.5 maps", sum((a, b) => a === need && b <= need - 2), "c1");
        leg(m.team2 + " −1.5 maps", sum((a, b) => b === need && a <= need - 2), "c2");
        leg(m.team1 + " +1.5 maps", 1 - sum((a, b) => b === need && a <= need - 2), "p1");
        leg(m.team2 + " +1.5 maps", 1 - sum((a, b) => a === need && b <= need - 2), "p2");
        leg("Goes the full " + m.best_of + " maps", sum((a, b) => a + b === m.best_of), "full");
      }
    }
    return out;
  }


  // ------------------------------------------------------------- v0.21.52 Rate my bet
  // The menu (model/<sport>_menu_results.json, model.kalshi.bet_menu) lists every clean contract,
  // both sides, as rows. fromMenu turns them into legs, adding any leg of the picks file it lacks.
  function fromMenu(menu, picks) {
    const base = fromPicksFile(picks);
    if (!menu || !Array.isArray(menu.legs) || !Array.isArray(menu.fields)) return base;
    const startOf = starter(picks);
    const ix = Object.fromEntries(menu.fields.map((f, i) => [f, i]));
    const out = new Map();
    for (const r of menu.legs) {
      const v = (f) => r[ix[f]];
      const g = (menu.games || [])[v("game")] || [];
      const ask = +v("ask"),
        bid = v("bid") != null ? +v("bid") : null;
      const id = v("ticker") + "|" + (v("side") || "yes");
      if (!Number.isFinite(ask) || v("model_prob") == null) continue;
      out.set(id, {
        id,
        label: v("label"),
        game: g[1] || "",
        group: g[0] || g[1] || id,
        kind: v("kind") === 1 ? "prop" : "game",
        start: g[2] ? Date.parse(g[2]) : startOf({ game_key: g[0], game: g[1] }),
        price: ask + (+v("fee") || 0),
        ask,
        bid,
        prob: +v("model_prob"),
        market: v("market_prob") != null ? +v("market_prob") : null,
        url: (menu.urls || [])[v("url")] || null,
        player: v("player") || null,
        alone: ix.model_alone != null && v("model_alone") != null ? +v("model_alone") : null,
        flag: ix.flag != null && v("flag") ? String(v("flag")) : null, // why the site left it out of its own picks
        team: ix.team != null ? v("team") || null : null,
        priced: true,
      });
    }
    for (const l of base) if (!out.has(l.id)) out.set(l.id, l);
    return [...out.values()];
  }
  // Fetches a menu file; falls back to the picks file's own legs if it is missing.
  const menus = {};
  function loadMenu(file, picks) {
    if (!menus[file])
      menus[file] = fetch(file, { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    return menus[file].then((m) => fromMenu(m, picks));
  }

  // v0.21.53: team nicknames for the search ("giants", "jaguars", "lakers"); bets name teams by
  // city or code. Keys are the codes in a leg's game ("NYG @ DET").
  const NICK = {
    nfl: "ARI Cardinals,ATL Falcons,BAL Ravens,BUF Bills,CAR Panthers,CHI Bears,CIN Bengals,CLE Browns,DAL Cowboys,DEN Broncos,DET Lions,GB Packers Green Bay,HOU Texans,IND Colts,JAX Jaguars Jags Jacksonville,KC Chiefs Kansas City,LV Raiders Las Vegas,LAC Chargers,LA Rams,LAR Rams,MIA Dolphins,MIN Vikings,NE Patriots New England,NO Saints New Orleans,NYG Giants,NYJ Jets,PHI Eagles,PIT Steelers,SF 49ers Niners San Francisco,SEA Seahawks,TB Buccaneers Bucs Tampa Bay,TEN Titans,WAS Commanders Washington",
    nba: "ATL Hawks,BOS Celtics,BKN Nets,CHA Hornets,CHI Bulls,CLE Cavaliers Cavs,DAL Mavericks Mavs,DEN Nuggets,DET Pistons,GSW Warriors Golden State,HOU Rockets,IND Pacers,LAC Clippers,LAL Lakers,MEM Grizzlies,MIA Heat,MIL Bucks,MIN Timberwolves Wolves,NOP Pelicans,NYK Knicks,OKC Thunder,ORL Magic,PHI 76ers Sixers,PHX Suns,POR Trail Blazers,SAC Kings,SAS Spurs San Antonio,TOR Raptors,UTA Jazz,WAS Wizards",
  };
  const NICKS = {};
  for (const [sp, list] of Object.entries(NICK))
    for (const t of list.split(",")) {
      const [code, ...rest] = t.split(" ");
      NICKS[sp + ":" + code] = rest.join(" ");
    }
  // The bet's own words, with its team's nickname ("New York G wins" + "giants").
  function labelText(l) {
    const sp = String(l.group || "").split(":")[0];
    return words(l.label + " " + (l.team ? NICKS[sp + ":" + l.team] || "" : ""));
  }
  function searchText(l) {
    const sp = String(l.group || "").split(":")[0];
    const codes = String(l.game || "").split(/\s*(?:@|vs\.?)\s*/);
    return words(l.label + " " + l.game + " " + (l.player || "") + " " + codes.map((c) => NICKS[sp + ":" + c] || "").join(" "));
  }
  const GOOD = 0.97; // expected return within 3% of the best open bet at this payout
  const OK = 0.9; // within 10%
  const BETTER = 1.03; // a suggestion must return at least 3% more than the user's bet
  const LONG_SHOT_HIT = 0.8; // under 12c: won 6.0% where 7.5% was priced (NFL props 5-10c, 2026)
  const RANK = { good: 2, ok: 1, bad: 0 };
  const worse = (a, b) => (RANK[a] <= RANK[b] ? a : b);
  const groupOf = (l) => l.group || l.game || l.id;
  const tidy = (l) => {
    const { lp, ld, ...x } = l;
    return x;
  };
  const words = (t) =>
    String(t || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();

  // Best set of n legs from cands (one per game, no game in `skip`) whose payout times `mult`
  // lands in [lo, hi]. Returns {legs, lp, ld} or null.
  function bestOf(cands, n, lo, hi, skip, mult) {
    if (n === 0) return lo <= mult + 1e-9 && mult <= hi + 1e-9 ? { legs: [], lp: 0, ld: 0 } : null;
    const by = new Map();
    for (const l of cands) {
      const g = groupOf(l);
      if (skip.has(g)) continue;
      if (!by.has(g)) by.set(g, []);
      by.get(g).push(l);
    }
    if (by.size < n) return null;
    return search([...by.values()], n, lo / mult, hi / mult);
  }

  /* rate(mine, pool, {now, priced}): is the user's own bet worth it, and is there a better one?
     The verdict is the one junior asked for (Dec 27): good or bad with the chance and the odds the
     bet would need to pay, the weak leg and why, a better combination, and a final call that can
     still be a pass.
       grade "good": pays at least its fair odds (our chance x payout >= 1) and nothing is wrong
             "ok":   within 5% of fair ("close call"), or good but with same-game legs we can't price
             "bad":  anything worse, or a bet that can't be placed
     Returns {legs, n, decimal, american, prob, market, alone, fair, ev, grade, headline, call,
     weak, notes: [{level, text}], best, more, ratio, suggestion, sameGame, kind} or {error}.
     suggestion: {legs, kept, added, dropped, prob, decimal, american, fair, ev, alone, more, sameGame}. */
  // junior (Dec 27): suggest a leg "even though there is not enough contracts for it". A leg left
  // out only for a thin market can be suggested, with a warning; other reasons (injury news, the
  // model far from Kalshi) only when nothing else fits.
  const thinOnly = (f) => /^thin market[^.]*\.$/i.test(String(f).trim());
  const CLOSE = 0.95; // a close call: our chance x payout within 5% of fair
  const NEAR = 0.95; // a similar bet may pay up to 5% less profit than the user's ("almost the same")
  function rate(mine, pool, opt) {
    opt = opt || {};
    const now = opt.now != null ? opt.now : Date.now();
    const legs = (mine || []).filter((l) => l && Number.isFinite(l.price) && l.price > 0 && l.price < 1 && Number.isFinite(l.prob));
    if (!legs.length) return { error: "Add at least one bet." };
    if (legs.length > 5) return { error: "Five legs at most." };
    const n = legs.length;
    const notes = [];
    let cap = "good";
    const note = (level, text) => {
      notes.push({ level, text });
      if (level !== "info") cap = worse(cap, level);
    };
    const contract = (l) => String(l.id).split("|")[0];
    const contracts = new Map();
    for (const l of legs) contracts.set(contract(l), (contracts.get(contract(l)) || 0) + 1);
    const both = [...contracts.values()].some((c) => c > 1);
    if (both) note("bad", "It has both sides of the same bet, so one of them always loses and the parlay can’t hit.");
    const started = legs.filter((l) => l.start && l.start < now);
    for (const l of started) note("bad", l.label + ": the game has started, so this price is out of date and the bet may be closed.");
    const askOf = (l) => (Number.isFinite(l.ask) ? l.ask : l.price);
    for (const l of legs) {
      if (opt.priced !== false && askOf(l) < MIN_PRICE - 1e-9)
        note("bad", l.label + " is a long shot at " + cents(askOf(l)) + ". In our 2026 Kalshi backtests, contracts this cheap won less often than their price said (props at 5–10¢ won 6.0% of the time, priced at 7.5%).");
      else if (opt.priced !== false && askOf(l) > MAX_PRICE + 1e-9)
        note("ok", l.label + " costs " + cents(askOf(l)) + ": it raises the payout only " + Math.round((1 / l.price - 1) * 100) + "% but you still pay the fee, and in our backtests legs this dear won a little less often than priced.");
      if (Number.isFinite(l.ask) && Number.isFinite(l.bid) && l.bid > 0 && l.ask - l.bid > maxGap(l.ask) + 1e-9)
        note("ok", l.label + ": the gap between Kalshi’s buy and sell price is " + cents(l.ask - l.bid) + ", a hidden cost on a " + cents(l.ask) + " bet.");
    }
    for (const l of legs) if (l.flag) note("ok", l.label + ": we left this out of our own picks. " + l.flag);
    const games = new Map();
    for (const l of legs) games.set(groupOf(l), (games.get(groupOf(l)) || []).concat(l));
    const same = [...games.values()].filter((g) => g.length > 1);
    const sameGroups = new Set(same.map((g) => groupOf(g[0])));
    for (const g of same)
      note(
        "ok",
        g.map((l) => l.label).join(" and ") + " are from the same game (" + g[0].game + "). We multiply their chances as if they were unrelated, which can be off: a team’s win and one receiver’s yards barely move together, but a player’s points and assists can move together a lot.",
      );

    const prodOf = (ls, f) => (ls.every((l) => f(l) != null) ? ls.reduce((a, l) => a * f(l), 1) : null);
    const decimal = legs.reduce((a, l) => a / l.price, 1);
    const prob = legs.reduce((a, l) => a * l.prob, 1);
    const market = prodOf(legs, (l) => l.market);
    const alone = prodOf(legs, (l) => l.alone);
    const broken = both || started.length > 0;
    const ev = broken ? 0 : prob * decimal;
    // For comparisons, a long shot's chance is cut to what such contracts actually won in the
    // backtests (6.0% where 7.5% was priced, so x0.8); the chance shown stays the site's own.
    const evCmp = legs.reduce((a, l) => a * (opt.priced !== false && askOf(l) < MIN_PRICE - 1e-9 ? LONG_SHOT_HIT : 1), ev);
    const fair = prob > 0 ? 1 / prob : null; // the decimal odds this chance deserves

    // The weak leg: the least chance per cent of price, by our model alone where it has a view
    // (that is where the price and the model disagree most), else by the site's chance.
    let weak = null;
    if (!broken) {
      const score = (l) => (l.alone != null ? l.alone : l.prob) / l.price;
      const w = legs.slice().sort((a, b) => score(a) - score(b))[0];
      if (n > 1 || score(w) < 1) weak = w;
    }

    // Candidates: the builder's own legs (12–90¢, tight books, not started), the same kinds of
    // bet as the user's (props for an all-props bet), plus the user's own.
    const kinds = new Set(legs.map((l) => l.kind));
    const kind = kinds.size === 1 ? [...kinds][0] : "all";
    const fine = (l) =>
      l && Number.isFinite(l.prob) && l.prob > 0 && l.prob < 1 && Number.isFinite(l.price) && inRange(Number.isFinite(l.ask) && l.ask > 0 ? l.ask : l.price) &&
      !(Number.isFinite(l.ask) && Number.isFinite(l.bid) && l.bid > 0 && l.ask - l.bid > maxGap(l.ask) + 1e-9) && !(l.start && l.start < now) && (!l.flag || thinOnly(l.flag));
    // Same sport(s) as the user's legs ("nfl:2026-12-28:NYGDET" -> nfl), so an NFL parlay on the
    // Today page isn't answered with a college game.
    const sportOf = (l) => (String(groupOf(l)).includes(":") ? String(groupOf(l)).split(":")[0] : null);
    const sports = new Set(legs.map(sportOf));
    const sameSport = (l) => sports.has(null) || sports.has(sportOf(l));
    const ids = new Set();
    const cands = [];
    for (const l of (pool || []).concat(legs))
      if (!ids.has(l.id) && fine(l) && (kind === "all" || l.kind === kind) && sameSport(l)) {
        ids.add(l.id);
        cands.push(Object.assign({}, l, { lp: Math.log(l.prob), ld: -Math.log(l.price) }));
      }
    const lo = decimal * (1 - 1e-9),
      hi = Math.max(hiOf(decimal), decimal * 1.000001);
    const pack = (r) => {
      if (!r) return null;
      const d = Math.exp(r.ld),
        p = Math.exp(r.lp),
        ls = r.legs.map(tidy);
      return { legs: ls, prob: p, decimal: d, american: amOf(d), fair: 1 / p, ev: p * d, alone: prodOf(ls, (l) => l.alone), market: prodOf(ls, (l) => l.market) };
    };
    // The best bet open now with as many legs (one per game) that pays at least as much.
    let best = pack(bestOf(cands, n, lo, hi, new Set(), 1));
    const ratio = best && best.ev > 0 ? Math.min(1, evCmp / best.ev) : broken ? 0 : null;
    // Nothing in the builder's range pays this much with n legs (a long shot single, say):
    // compare with n + 1 legs instead, which can reach the payout without the long shot.
    let more = false;
    if (!best && n < 5) {
      best = pack(bestOf(cands, n + 1, lo, hi, new Set(), 1));
      more = !!best;
    }

    // Similar bet: keep as many of the user's legs as possible (largest first) and fill the rest
    // from the candidates, paying at least about as much (up to 5% less profit). Games where the
    // user picked several legs stay open for a swap within that game, as a person would do it.
    let suggestion = null;
    const keepable = legs.filter((l) => fine(l) && !started.includes(l) && contracts.get(contract(l)) === 1);
    const N = more ? n + 1 : n;
    // One pass of the search: the best similar bet keeping k of the user's legs, largest k first.
    // accept(sg) says whether a result is good enough; the first k with one wins.
    const similar = (pool, lo2, hi2, accept) => {
      for (let k = Math.min(N - 1, keepable.length); k >= 0; k--) {
        let top = null;
        const pick = (from, chosen) => {
          if (chosen.length === k) {
            const kept = new Set(chosen.map(groupOf));
            if (chosen.length - kept.size > 0 && ![...kept].every((g) => sameGroups.has(g))) return;
            const skip = new Set([...kept].filter((g) => !sameGroups.has(g)));
            const used = new Set(chosen.map(contract));
            const mult = chosen.reduce((a, l) => a / l.price, 1);
            const r = bestOf(pool.filter((c) => !used.has(contract(c)) && !legs.some((x) => x.id === c.id && !chosen.includes(x))), N - k, lo2, hi2, skip, mult);
            if (!r) return;
            const all = chosen.map((l) => Object.assign({}, l, { lp: Math.log(l.prob), ld: -Math.log(l.price) })).concat(r.legs);
            const lp = all.reduce((a, l) => a + l.lp, 0),
              ld = all.reduce((a, l) => a + l.ld, 0);
            if (!top || lp + ld > top.lp + top.ld) top = { legs: all, lp, ld, kept: chosen };
            return;
          }
          for (let i = from; i < keepable.length; i++) pick(i + 1, chosen.concat(keepable[i]));
        };
        pick(0, []);
        if (!top) continue;
        const sg = pack(top);
        sg.sameGame = new Set(sg.legs.map(groupOf)).size < sg.legs.length;
        const keptIds = new Set(top.kept.map((l) => l.id));
        sg.kept = sg.legs.filter((l) => keptIds.has(l.id));
        sg.added = sg.legs.filter((l) => !keptIds.has(l.id));
        sg.dropped = legs.filter((l) => !keptIds.has(l.id)).map(tidy);
        sg.more = more;
        sg.flagged = sg.legs.filter((l) => l.flag);
        sg.better = sg.ev > evCmp * (1 + 1e-9);
        if (!accept(sg)) continue;
        return sg;
      }
      return null;
    };
    const loNear = 1 + (decimal - 1) * NEAR;
    // Better means it returns clearly more (3%). One that removes every problem the user's bet
    // has (same-game guess, long shot, dear leg) only has to be about as good as the best.
    const strict = (sg) => {
      const clean = !sg.sameGame && cap !== "good";
      const bar = clean && best ? Math.min(evCmp * BETTER, best.ev * GOOD) : evCmp * BETTER;
      return sg.ev >= bar - 1e-12;
    };
    // Legs with no warning first; thin markets only if that finds nothing.
    const plain = cands.filter((c) => !c.flag);
    suggestion = similar(plain, loNear, hi, strict) || (plain.length < cands.length ? similar(cands, loNear, hi, strict) : null);
    // v0.21.52 (junior, Dec 27: "i want it to give a suggested pick"): always show one. If no bet
    // passes the rules above, show the closest similar bet anyway, labelled for what it is: legs
    // the site left out of its picks (thin markets...) are allowed, the payout band is a little
    // wider, and the page says whether it beats the user's bet and whether it is still a pass.
    if (!suggestion && !broken) {
      const loose = [];
      const seen = new Set(cands.map((c) => c.id));
      for (const l of pool || [])
        if (!seen.has(l.id) && l.flag && fine(Object.assign({}, l, { flag: null })) && (kind === "all" || l.kind === kind) && sameSport(l)) {
          seen.add(l.id);
          loose.push(Object.assign({}, l, { lp: Math.log(l.prob), ld: -Math.log(l.price) }));
        }
      const all = cands.concat(loose);
      const band = (a, b) => similar(all, 1 + (decimal - 1) * a, Math.max(hi, 1 + (decimal - 1) * b), () => true);
      // Clean and thin-market legs first; legs left out for other reasons only if nothing else fits.
      const better = (sg) => sg.better;
      suggestion =
        similar(plain, loNear, hi, better) || similar(cands, loNear, hi, better) || similar(all, loNear, hi, better) ||
        similar(plain, loNear, hi, () => true) || similar(cands, loNear, hi, () => true) || similar(all, loNear, hi, () => true) || band(0.85, 1.6) || band(0.5, 2.5);
      if (suggestion) suggestion.fallback = true;
    } else if (suggestion) suggestion.fallback = false;
    if (!best && !suggestion && !broken) {
      const open = new Set(cands.map(groupOf)).size;
      notes.push({
        level: "info",
        text:
          open < n
            ? "Only " + open + " game" + (open === 1 ? " has" : "s have") + " open bets right now, so there is no version of this bet with one leg per game to compare it with."
            : "Nothing else open now pays " + amOf(decimal) + " with " + n + (n === 1 ? " leg" : " legs") + " inside our price rules (12–90¢ legs, tight books), so there is nothing to compare it with.",
      });
    }

    let grade = broken ? "bad" : evCmp >= 1 - 1e-9 ? "good" : evCmp >= CLOSE ? "ok" : "bad";
    grade = worse(grade, cap);
    const what = n === 1 ? "single bet" : n + "-leg parlay";
    const word = grade === "good" ? "Good bet" : grade === "ok" ? "Close call" : "Bad bet";
    const headline = broken
      ? "Bad bet: it can’t be placed as it stands."
      : word + " at " + amOf(decimal) + ". We give it a " + pct(prob, prob < 0.1 ? 1 : 0) + " chance, so it " + (grade === "good" ? "only needs to pay " : "would need to pay ") + amOf(fair) + " or better.";
    let call;
    if (broken) call = suggestion ? "Take the bet below instead." : "Fix the legs noted below first.";
    else if (grade === "good") call = "Worth a bet at this price" + (suggestion && suggestion.better ? ", though the one below is better." : ".");
    else if (suggestion && suggestion.better)
      call =
        "The " + (suggestion.kept.length ? "swap" : "bet") + " below is better" +
        (suggestion.ev >= 1 - 1e-9 ? " and worth a bet." : ", but still a pass unless your app pays " + amOf(suggestion.fair) + " or more.");
    else
      call =
        "Pass unless your app pays " + amOf(fair) + " or more." +
        (suggestion ? " Nothing similar open now beats your bet; the closest option is below." : "");
    return { legs: legs.map(tidy), n, what, decimal, american: amOf(decimal), prob, market, alone, fair, ev, grade, word, headline, call, weak: weak && tidy(weak), notes, best, more, ratio, suggestion, sameGame: same.length > 0, kind };
  }

  // ------------------------------------------------------------- view
  function el(tag, txt, parent, cls) {
    const n = document.createElement(tag);
    if (txt != null) n.textContent = txt;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function select(parent, label, options, value) {
    const lab = el("label", null, parent, "pb-field");
    el("span", label, lab);
    const s = el("select", null, lab);
    for (const [v, t] of options) {
      const o = el("option", t, s);
      o.value = String(v);
    }
    s.value = String(value);
    return s;
  }
  function copyText(text, done) {
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => {});
  }
  const when = (ms) => (ms ? new Date(ms).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");

  // opts: {sport, legs: () => leg[] , note, priced (bool)}
  function mount(root, opts) {
    if (!root) return null;
    const box = el("div", null, root, "pb");
    box.dataset.sport = opts.sport || "";
    const head = el("div", null, box, "picks-head");
    el("h2", "Bet Builder", head);
    const sub = el("span", "", head);
    // v0.21.52: two modes. Build it for me (the search below) and Rate my bet (the user's own legs).
    const canRate = opts.priced !== false; // fair-odds legs (CDL) all return the same, so there is nothing to rate
    const tabs = el("div", null, box, "pb-modes");
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", "Bet Builder mode");
    const autoBox = el("div", null, box, "pb-mode");
    const mineBox = el("div", null, box, "pb-mode");
    const SUBS = {
      auto: "Type the odds you want and pick 1 to 5 legs. We find the bet most likely to hit that pays at least that much.",
      mine: "Pick your own legs (1 to 5). We tell you if it’s a good or bad bet for its payout, and suggest a similar one that rates better.",
    };
    const form = el("form", null, autoBox, "pb-form");
    form.setAttribute("aria-label", "Bet Builder settings");
    const store = "jl-pb:" + (opts.sport || "");
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem(store) || "{}") || {};
    } catch {}
    // v0.21.20: the odds are typed (−1000 to +1000), not picked from a list.
    const oLab = el("label", null, form, "pb-field");
    el("span", "Odds (−1000 to +1000)", oLab);
    const tIn = el("input", null, oLab, "pb-odds");
    tIn.type = "text";
    tIn.autocomplete = "off";
    tIn.spellcheck = false;
    tIn.placeholder = "+200";
    tIn.setAttribute("aria-describedby", "pb-hint-" + (opts.sport || "").replace(/\W/g, ""));
    const start = parseOdds(saved.target);
    tIn.value = start.odds ? amOf(decOf(start.odds)).replace("−", "-") : "+200";
    const nSel = select(form, "Legs", [1, 2, 3, 4, 5].map((n) => [n, n === 1 ? "1 leg (single bet)" : n + " legs"]), [1, 2, 3, 4, 5].includes(+saved.n) ? saved.n : 1);
    const kSel = select(form, "Bet types", [["all", "All bets"], ["prop", "Player props only"], ["game", "Game bets only"]], ["all", "prop", "game"].includes(saved.kinds) ? saved.kinds : "all");
    const go = el("button", "Build bet", form);
    go.type = "submit";
    const hint = el("p", "Examples: +200 pays $20 profit on $10. −150 means you risk $15 to win $10.", autoBox, "picks-note pb-hint");
    hint.id = "pb-hint-" + (opts.sport || "").replace(/\W/g, "");
    const out = el("div", null, autoBox, "pb-out");
    out.setAttribute("aria-live", "polite");
    function run() {
      const odds = parseOdds(tIn.value);
      out.replaceChildren();
      tIn.toggleAttribute("aria-invalid", !!odds.error);
      if (odds.error) {
        el("p", odds.error, out, "picks-note dp-warn");
        return;
      }
      const o = { target: odds.odds, n: +nSel.value, kinds: kSel.value };
      try {
        localStorage.setItem(store, JSON.stringify(o));
      } catch {}
      const all = opts.legs() || [];
      if (!all.length) {
        el("p", opts.empty || "No bets are loaded for this sport right now.", out, "picks-note");
        return;
      }
      const r = build(all, o);
      if (r.error) {
        el("p", r.error, out, "picks-note dp-warn");
        return;
      }
      if (r.closest)
        el(
          "p",
          (r.n === 1 ? "No single bet open now pays close to " : "The bets open now can’t make " + r.n + " legs pay as little as ") + r.targetText + ", so this is the closest: " + r.american + "." +
            (r.n > 1 ? " Try fewer legs for smaller odds." : ""),
          out,
          "picks-note dp-warn",
        );
      if (r.uneven && !r.closest) el("p", "No " + r.n + " legs with similar odds pay this much right now, so these legs’ odds are further apart.", out, "picks-note dp-warn");
      const sum = el("div", null, out, "dp-sum");
      const stat = (v, k, big) => {
        const d = el("div", null, sum, "dp-stat" + (big ? " dp-big" : ""));
        el("b", v, d);
        el("span", k, d);
      };
      stat(r.american, (r.n === 1 ? "single bet · " : r.n + "-leg parlay · ") + (opts.priced === false ? "fair odds (no market price)" : "on Kalshi prices, after fees"), true);
      stat(pct(r.prob, r.prob < 0.1 ? 1 : 0), opts.priced === false ? "model chance to hit" : "our chance to hit");
      if (r.market != null) stat(pct(r.market, r.market < 0.1 ? 1 : 0), "Kalshi’s chance");
      stat("$" + (10 * r.decimal).toFixed(2), "back on a $10 bet if it hits");
      const ol = el("ol", null, out, "pb-legs");
      for (const l of r.legs) {
        const li = el("li", null, ol);
        el("strong", l.label, li);
        const bits = [l.game];
        if (l.start) bits.push(when(l.start));
        bits.push((l.priced ? "Kalshi " + cents(l.ask) + " (" + amOf(1 / l.price) + ")" : "fair " + amOf(1 / l.price)));
        bits.push((opts.priced === false ? "model " : "our chance ") + pct(l.prob));
        if (l.market != null) bits.push("Kalshi " + pct(l.market));
        el("span", " · " + bits.join(" · ") + " ", li, "pb-leg-meta");
        if (l.url) {
          const a = el("a", "Open ↗", li, "dp-link");
          a.href = l.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
      }
      const act = el("div", null, out, "dp-actions");
      const msg = el("span", "", act, "dp-mini-msg");
      if (r.legs.some((l) => l.url)) {
        const openAll = el("button", r.legs.length === 1 ? "Open on Kalshi" : "Open all on Kalshi", act);
        openAll.type = "button";
        openAll.onclick = () => {
          let blocked = 0;
          const urls = [...new Set(r.legs.map((l) => l.url).filter(Boolean))];
          for (const u of urls) if (!window.open(u, "_blank", "noopener")) blocked++;
          msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s); allow pop-ups or use the Open links." : "Opened " + urls.length + " Kalshi page" + (urls.length === 1 ? "" : "s") + ".";
        };
      }
      const copy = el("button", "Copy", act);
      copy.type = "button";
      copy.onclick = () =>
        copyText(
          (opts.sport || "") + (r.n === 1 ? " bet, " : " parlay, ") + r.american + " (" + r.legs.length + (r.n === 1 ? " leg" : " legs") + "):\n" + r.legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ")" + (l.url ? " " + l.url : "")).join("\n"),
          () => (msg.textContent = "Copied."),
        );
      act.insertBefore(msg, null);
      el(
        "p",
        "Picked from " + r.pool + " bets across " + r.games + " games" + (r.n > 1 ? ", one leg per game, so the chances multiply. " + (r.uneven ? "" : "The legs have similar odds. ") : ". ") +
          (opts.priced === false
            ? "No sportsbook prices are loaded here, so the odds are the model’s fair odds; a real book will pay less. "
            : "Payout uses each leg’s Kalshi ask plus the taker fee. Prices move: check each leg before you buy. ") +
          "Not a lock: it misses about " + Math.max(1, Math.round((1 - r.prob) * 10)) + " times in 10." + (opts.note ? " " + opts.note : ""),
        out,
        "picks-note",
      );
    }
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      run();
    });
    for (const s of [tIn, nSel, kSel]) s.addEventListener("change", run);

    const mine = canRate ? mountMine(mineBox, opts) : null;
    let mode = canRate && saved.mode === "mine" ? "mine" : "auto";
    const btns = {};
    function setMode(m) {
      mode = m;
      for (const [k, b] of Object.entries(btns)) b.setAttribute("aria-pressed", String(k === m));
      autoBox.hidden = m !== "auto";
      mineBox.hidden = m !== "mine";
      sub.textContent = SUBS[m];
      try {
        const cur = JSON.parse(localStorage.getItem(store) || "{}") || {};
        localStorage.setItem(store, JSON.stringify(Object.assign(cur, { mode: m })));
      } catch {}
      if (m === "mine") mine.show();
      else run();
    }
    if (canRate)
      for (const [k, t] of [["auto", "Build it for me"], ["mine", "Rate my bet"]]) {
        const b = el("button", t, tabs, "pb-modebtn");
        b.type = "button";
        b.onclick = () => setMode(k);
        btns[k] = b;
      }
    else tabs.hidden = true;
    setMode(mode);
    return { run: () => (mode === "mine" ? mine.show(true) : run()), box, mode: () => mode, setMode };
  }

  // v0.21.52 Rate my bet: search every open bet, add 1 to 5 legs, see the verdict.
  function mountMine(box, opts) {
    const store = "jl-pb-mine:" + (opts.sport || "");
    let menu = null, // legs the user can pick from
      loading = null,
      picked = [];
    try {
      picked = JSON.parse(localStorage.getItem(store) || "[]") || [];
    } catch {}
    if (!Array.isArray(picked)) picked = [];
    const find = el("div", null, box, "pb-find");
    const fLab = el("label", null, find, "pb-field pb-search");
    el("span", "Find a bet: player, team or game", fLab);
    const q = el("input", null, fLab);
    q.type = "search";
    q.autocomplete = "off";
    q.spellcheck = false;
    q.placeholder = "e.g. Jokić points, Jacksonville";
    const kSel = select(find, "Bet types", [["all", "All bets"], ["prop", "Player props"], ["game", "Game bets"]], "all");
    const status = el("p", "", box, "picks-note pb-status");
    status.setAttribute("aria-live", "polite");
    const list = el("ul", null, box, "pb-results");
    list.setAttribute("aria-label", "Matching bets");
    const yours = el("div", null, box, "pb-yours");
    const out = el("div", null, box, "pb-out");
    out.setAttribute("aria-live", "polite");
    const MAX_SHOWN = 30;

    const save = () => {
      try {
        localStorage.setItem(store, JSON.stringify(picked.map((l) => l.id)));
      } catch {}
    };
    const legMeta = (l) => {
      const bits = [l.game];
      if (l.start) bits.push(when(l.start));
      bits.push("Kalshi " + cents(l.ask) + " (" + amOf(1 / l.price) + ")");
      bits.push("our chance " + pct(l.prob));
      return bits.join(" · ");
    };

    function load(force) {
      if (menu && !force) return Promise.resolve(menu);
      if (!loading || force) {
        status.textContent = "Loading every open bet…";
        loading = Promise.resolve(opts.menu ? opts.menu() : opts.legs())
          .catch(() => opts.legs())
          .then((m) => {
            menu = (m || []).filter((l) => l && l.priced !== false && Number.isFinite(l.price));
            // Keep the saved picks that are still open, with today's prices.
            const ids = picked.map((x) => (typeof x === "string" ? x : x.id));
            picked = ids.map((id) => menu.find((l) => l.id === id)).filter(Boolean);
            status.textContent = menu.length ? menu.length.toLocaleString() + " bets open to pick from." : opts.empty || "No bets are loaded for this sport right now.";
            return menu;
          });
      }
      return loading;
    }
    function drawList() {
      list.replaceChildren();
      if (!menu) return;
      const terms = words(q.value).split(/\s+/).filter(Boolean);
      if (!terms.length) {
        if (menu.length) el("li", "Type a player, team or game to see its bets.", list, "pb-empty");
        return;
      }
      const now = Date.now();
      const hits = menu.filter(
        (l) => (kSel.value === "all" || l.kind === kSel.value) && !(l.start && l.start < now) && terms.every((t) => (l._q || (l._q = searchText(l))).includes(t)),
      );
      const inLabel = (l) => (terms.every((t) => (l._ql || (l._ql = labelText(l))).includes(t)) ? 0 : 1);
      hits.sort((a, b) => inLabel(a) - inLabel(b) || (a.start || 0) - (b.start || 0) || String(a.game).localeCompare(b.game) || String(a.label).localeCompare(b.label, undefined, { numeric: true }));
      if (!hits.length) {
        // Say why (junior searched Malik Nabers and saw nothing): started, or not in the list at all.
        const all = menu.filter((l) => terms.every((t) => (l._q || (l._q = searchText(l))).includes(t)));
        const days = [...new Set(menu.filter((l) => l.start && l.start >= now).map((l) => l.start).sort((x, y) => x - y).map((t) => new Date(t).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })))];
        el(
          "li",
          all.length
            ? "“" + q.value.trim() + "”: that game has started" + (kSel.value !== "all" ? " or these bets are another type" : "") + ", so Kalshi’s pregame bets on it are closed."
            : "No open bets match “" + q.value.trim() + "”. This list has Kalshi’s bets on games that haven’t started" + (days.length ? " (" + days.slice(0, 6).join(" · ") + (days.length > 6 ? " …" : "") + ")" : "") +
                ". The game may be over or not listed on Kalshi yet, the player may be out, or check the spelling.",
          list,
          "pb-empty",
        );
      }
      for (const l of hits.slice(0, MAX_SHOWN)) {
        const li = el("li", null, list);
        const b = el("button", null, li, "pb-add");
        b.type = "button";
        const on = picked.some((x) => x.id === l.id);
        b.disabled = on || picked.length >= 5;
        b.setAttribute("aria-label", (on ? "Added: " : "Add ") + l.label + ", " + l.game);
        el("strong", l.label, b);
        el("span", " · " + legMeta(l), b, "pb-leg-meta");
        if (l.flag) el("span", " ⚠ not in our picks", b, "pb-flagtag").title = l.flag;
        el("span", on ? " ✓ added" : " + add", b, "pb-addtag");
        b.onclick = () => {
          picked.push(l);
          save();
          drawList();
          doRate();
        };
      }
      if (hits.length > MAX_SHOWN) el("li", "Showing " + MAX_SHOWN + " of " + hits.length + ". Type more to narrow it down.", list, "pb-empty");
      if (picked.length >= 5) el("li", "Five legs is the most. Remove one to add another.", list, "pb-empty");
    }
    function legList(parent, legs, mark) {
      const ol = el("ol", null, parent, "pb-legs");
      for (const l of legs) {
        const li = el("li", null, ol);
        el("strong", l.label, li);
        if (mark && mark(l)) el("span", " " + mark(l), li, "pb-tag");
        el("span", " · " + legMeta(l) + (l.market != null && Math.abs(l.market - l.prob) >= 0.005 ? " · Kalshi " + pct(l.market) : "") + " ", li, "pb-leg-meta");
        if (l.url) {
          const a = el("a", "Open ↗", li, "dp-link");
          a.href = l.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
      }
      return ol;
    }
    function actions(parent, legs, what) {
      const act = el("div", null, parent, "dp-actions");
      const msg = el("span", "", act, "dp-mini-msg");
      const urls = [...new Set(legs.map((l) => l.url).filter(Boolean))];
      if (urls.length) {
        const b = el("button", urls.length === 1 && legs.length === 1 ? "Open on Kalshi" : "Open all on Kalshi", act);
        b.type = "button";
        b.onclick = () => {
          let blocked = 0;
          for (const u of urls) if (!window.open(u, "_blank", "noopener")) blocked++;
          msg.textContent = blocked ? "Your browser blocked " + blocked + " tab(s); allow pop-ups or use the Open links." : "Opened " + urls.length + " Kalshi page" + (urls.length === 1 ? "" : "s") + ".";
        };
      }
      const c = el("button", "Copy", act);
      c.type = "button";
      const d = legs.reduce((a, l) => a / l.price, 1);
      c.onclick = () =>
        copyText((opts.sport || "") + " " + what + ", " + amOf(d) + ":\n" + legs.map((l, i) => i + 1 + ". " + l.label + " (" + l.game + ")" + (l.url ? " " + l.url : "")).join("\n"), () => (msg.textContent = "Copied."));
      act.insertBefore(msg, null);
      return act;
    }
    function drawYours() {
      yours.replaceChildren();
      el("h3", "Your bet" + (picked.length ? " (" + picked.length + (picked.length === 1 ? " leg)" : " legs)") : ""), yours);
      if (!picked.length) {
        el("p", "No legs yet. Search above and tap a bet to add it.", yours, "picks-note");
        return;
      }
      const ul = el("ul", null, yours, "pb-mine");
      for (const l of picked) {
        const li = el("li", null, ul);
        el("strong", l.label, li);
        el("span", " · " + legMeta(l) + " ", li, "pb-leg-meta");
        const x = el("button", "Remove", li, "pb-remove");
        x.type = "button";
        x.setAttribute("aria-label", "Remove " + l.label);
        x.onclick = () => {
          picked = picked.filter((y) => y.id !== l.id);
          save();
          drawList();
          doRate();
        };
      }
      const clear = el("button", "Clear all", yours, "pb-remove");
      clear.type = "button";
      clear.onclick = () => {
        picked = [];
        save();
        drawList();
        doRate();
      };
    }
    function doRate() {
      drawYours();
      out.replaceChildren();
      if (!picked.length) return;
      const r = rate(picked, menu, { priced: opts.priced });
      if (r.error) {
        el("p", r.error, out, "picks-note dp-warn");
        return;
      }
      const v = el("div", null, out, "pb-verdict pb-" + r.grade);
      el("b", r.word, v, "pb-grade");
      el("span", r.headline.replace(/^(Good bet|Close call|Bad bet):?\s*/, ""), v);
      const sum = el("div", null, out, "dp-sum");
      const stat = (val, k, big) => {
        const d = el("div", null, sum, "dp-stat" + (big ? " dp-big" : ""));
        el("b", val, d);
        el("span", k, d);
      };
      const p1 = (x) => pct(x, x < 0.1 ? 1 : 0);
      stat(r.american, "pays, " + r.what + " on Kalshi prices after fees", true);
      stat(p1(r.prob), r.sameGame ? "our chance (same game: rough)" : "our chance to hit");
      if (r.fair) stat(amOf(r.fair), "should pay at least");
      if (r.alone != null) stat(p1(r.alone), "our model alone");
      if (r.market != null) stat(p1(r.market), "Kalshi’s chance");
      stat("$" + (10 * r.ev).toFixed(2), "back on $10, on average");
      if (r.weak) {
        const w = r.weak;
        const wp = el("p", null, out, "pb-weak");
        el("b", r.n > 1 ? "Weak leg: " : "The price: ", wp);
        el(
          "span",
          w.label + ". We give it " + pct(w.prob) + (w.alone != null ? " (our model alone " + pct(w.alone) + ")" : "") + ", but at " + cents(w.ask) + " plus the fee you’re paying for about " + pct(w.price) + "." +
            (w.market != null && w.alone == null ? " That chance is Kalshi’s own price; the fee and the buy-sell gap are the cost." : ""),
          wp,
        );
      }
      if (r.notes.length) {
        const ul = el("ul", null, out, "pb-notes");
        for (const x of r.notes) el("li", x.text, ul, "pb-note-" + x.level);
      }
      const sg = r.suggestion;
      if (sg) {
        const box2 = el("div", null, out, "pb-suggest");
        const kept = sg.kept.length;
        const title = sg.better
          ? sg.ev >= 1 - 1e-9
            ? "Suggested pick, worth a bet"
            : "Suggested pick: better than yours, still a pass"
          : "Suggested pick: the closest option, not better than yours";
        el("h3", title + " · " + sg.american + (sg.more ? " (" + sg.legs.length + " legs)" : kept ? " (keeps " + kept + " of your " + r.n + " legs)" : ""), box2);
        const s2 = el("div", null, box2, "dp-sum");
        const st = (val, k) => {
          const d = el("div", null, s2, "dp-stat");
          el("b", val, d);
          el("span", k, d);
        };
        const rel = (sg.decimal - r.decimal) / (r.decimal - 1);
        st(sg.american, Math.abs(rel) < 0.05 ? "pays (almost the same as yours)" : rel > 0 ? "pays (more than yours)" : "pays (less than yours, " + r.american + ")");
        st(p1(sg.prob), (sg.sameGame ? "our chance (same game: rough)" : "our chance") + " · yours " + p1(r.prob));
        st(amOf(sg.fair), "should pay at least");
        if (sg.alone != null) st(p1(sg.alone), "our model alone");
        // What to replace and why (junior, Dec 27): each dropped leg against the leg that takes its place.
        const left = sg.added.slice();
        const pairs = sg.dropped.map((d) => {
          let k2 = left.findIndex((a) => groupOf(a) === groupOf(d));
          if (k2 < 0) k2 = 0;
          return [d, left.splice(k2, 1)[0] || null];
        });
        for (const a of left) pairs.push([null, a]);
        const view = (l) => pct(l.prob) + (l.alone != null ? " (our model alone " + pct(l.alone) + ")" : "") + " for a price of about " + pct(l.price);
        const sw = el("ul", null, box2, "pb-swaps");
        for (const [d, a] of pairs) {
          const li = el("li", null, sw);
          if (d && a) {
            el("b", "Replace " + d.label + " with " + a.label + ". ", li);
            const gain = a.prob / a.price - d.prob / d.price;
            el(
              "span",
              "Why: we give " + a.label + " " + view(a) + ", against " + view(d) + " for " + d.label + "." +
                (gain > 0.001 ? " That is more chance for each dollar you put in." : gain < -0.001 ? " That is a little less chance per dollar, but it keeps the payout where you want it." : " About the same value per dollar.") +
                (d.alone != null && a.alone != null && a.alone - a.price > d.alone - d.price + 0.01 ? " Our model alone likes it more too, though that’s only a hint." : ""),
              li,
            );
          } else if (a) {
            el("b", "Add " + a.label + ". ", li);
            el("span", "Why: no single bet in our price rules pays " + r.american + " without a long shot, so a second leg gets there. We give it " + view(a) + ".", li);
          } else if (d) {
            el("b", "Drop " + d.label + ". ", li);
          }
          if (a && a.flag)
            el("span", " Heads up: " + a.flag + (thinOnly(a.flag) ? " With few contracts open, the price can move when you buy, so check it on Kalshi first." : " We left it out of our own picks for that reason."), li, "pb-flagnote");
        }
        const why = [];
        if (r.sameGame && !sg.sameGame) why.push("Its legs are from different games, so its chance isn’t a same-game guess.");
        if (!sg.better) why.push("Nothing open now that pays about " + r.american + " beats your bet, so this is the closest alternative, shown so you can compare.");
        if (why.length) el("p", why.join(" "), box2, "picks-note");
        const keptIds = new Set(sg.kept.map((l) => l.id));
        legList(box2, sg.legs, (l) => (keptIds.has(l.id) ? "yours" : "new"));
        const act = actions(box2, sg.legs, sg.legs.length === 1 ? "bet" : "parlay");
        const use = el("button", "Use this bet", act);
        use.type = "button";
        use.onclick = () => {
          picked = sg.legs.map((l) => menu.find((m) => m.id === l.id) || l);
          save();
          drawList();
          doRate();
        };
        act.insertBefore(use, act.firstChild);
      } else if (r.grade !== "good" && r.best)
        el("p", "No similar bet open now rates clearly better.", out, "picks-note");
      const cp = el("p", null, out, "pb-call pb-" + r.grade);
      el("b", "Our call: ", cp);
      el("span", r.call, cp);
      actions(out, picked, r.n === 1 ? "bet" : "parlay");
      el(
        "p",
        "How we rate it: a bet is good when it pays more than its chance says it should, and we look for a similar bet (your legs kept where we can, about the same payout, legs 12–90¢ with tight books) that does better. " +
          "Our player and game models have not beaten Kalshi’s prices in testing, so that chance is mostly Kalshi’s own (90% Kalshi, 10% our model; NBA player props: exactly Kalshi’s), and a model-alone number that disagrees is a small hint, not an edge. " +
          "“Should pay at least” is the payout that would make the bet break even at our chance. Kalshi’s fee and buy-sell gap mean most parlays pay a little less, which is why most of them are a pass. A real parlay quote on Kalshi or a sportsbook app can differ." +
          (opts.note ? " " + opts.note : ""),
        out,
        "picks-note",
      );
    }
    q.addEventListener("input", drawList);
    kSel.addEventListener("change", drawList);
    return {
      show(force) {
        load(force).then(() => {
          drawList();
          doRate();
        });
      },
    };
  }

  window.JLParlayBuilder = { build, rate, fromMenu, loadMenu, words, searchText, parseOdds, fromPicksFile, fromLaLiga, fromSoccer: fromLaLiga, fromCDL, mount, TARGETS, amOf, decOf, hiOf };
  if (typeof module !== "undefined") module.exports = window.JLParlayBuilder;
})();
