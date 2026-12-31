// v0.21.18 Parlay builder: the most likely parlay that pays at least the chosen odds.
const assert = require("node:assert/strict");
global.window = {};
require("../parlay_builder.js");
const PB = window.JLParlayBuilder;

const NOW = Date.parse("2026-12-20T16:00:00Z");
const leg = (id, game, price, prob, extra = {}) => Object.assign({ id, label: id, game, group: game, kind: "game", start: null, price, ask: price, prob, market: price, url: null, priced: true }, extra);

// Odds helpers.
assert.equal(PB.decOf(100), 2);
assert.equal(PB.decOf(500), 6);
assert.equal(PB.amOf(2), "+100");
assert.equal(PB.amOf(11), "+1000");
assert.equal(PB.amOf(1.5), "−200");

// Simple case: +100 with 2 legs. Two ~71% legs pay 1/0.71^2 = 1.98 (< 2), so not allowed;
// 0.70 x 0.70 pays 2.04 and is the most likely pair that reaches +100.
let legs = [leg("a", "G1", 0.7, 0.7), leg("b", "G2", 0.7, 0.7), leg("c", "G3", 0.71, 0.71), leg("d", "G4", 0.5, 0.5), leg("e", "G5", 0.3, 0.3)];
let r = PB.build(legs, { target: 100, n: 2, now: NOW });
assert.ok(!r.error, r.error);
assert.equal(r.legs.length, 2);
assert.ok(r.decimal >= 2 - 1e-9);
assert.ok(Math.abs(r.prob - 0.7 * 0.71) < 1e-9, "best pair is 0.70 x 0.71 = pays 2.012");

// One leg per game, even when the same game has the two best legs.
legs = [leg("a1", "G1", 0.7, 0.75), leg("a2", "G1", 0.7, 0.74), leg("b", "G2", 0.7, 0.6), leg("c", "G3", 0.7, 0.55)];
r = PB.build(legs, { target: 100, n: 2, now: NOW });
assert.deepEqual(r.legs.map((l) => l.game).sort(), ["G1", "G2"]);

// Started games and flagged price ranges are left out; too few games gives a clear message.
legs = [leg("a", "G1", 0.5, 0.5, { start: NOW - 60e3 }), leg("b", "G2", 0.5, 0.5), leg("c", "G3", 0.99, 0.99)];
r = PB.build(legs, { target: 100, n: 2, now: NOW });
assert.ok(r.error && /Only 1 game/.test(r.error), r.error);

// Bet-type filter.
legs = [leg("p1", "G1", 0.5, 0.55, { kind: "prop" }), leg("p2", "G2", 0.5, 0.55, { kind: "prop" }), leg("g1", "G3", 0.5, 0.6), leg("g2", "G4", 0.5, 0.6)];
r = PB.build(legs, { target: 100, n: 2, kinds: "prop", now: NOW });
assert.deepEqual(r.legs.map((l) => l.id).sort(), ["p1", "p2"]);
r = PB.build(legs, { target: 100, n: 2, now: NOW });
assert.deepEqual(r.legs.map((l) => l.id).sort(), ["g1", "g2"]);

// Matches a brute-force search on random slates, for every target and leg count.
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const gap = (legs) => {
  const w = legs.map((l) => (1 - l.price) / l.price);
  return Math.max(...w) / Math.min(...w);
};
function brute(legs, target, n, hi, most = Infinity) {
  const lo = PB.decOf(target);
  legs = legs.filter((l) => l.ask >= 0.12 && l.ask <= 0.9); // the builder's price range
  const games = [...new Set(legs.map((l) => l.group))];
  let best = null;
  const rec = (gi, chosen) => {
    if (chosen.length === n) {
      const d = chosen.reduce((a, l) => a / l.price, 1);
      const p = chosen.reduce((a, l) => a * l.prob, 1);
      if (d >= lo - 1e-9 && d <= hi && (!best || p > best) && gap(chosen) <= most + 1e-9) best = p;
      return;
    }
    if (gi >= games.length || games.length - gi < n - chosen.length) return;
    rec(gi + 1, chosen);
    for (const l of legs.filter((x) => x.group === games[gi])) rec(gi + 1, chosen.concat(l));
  };
  rec(0, []);
  return best;
}
const ODDS = [-1000, -500, -300, -200, -150, -110, 100, 150, 200, 300, 500, 750, 1000];
for (let t = 0; t < 120; t++) {
  const slate = [];
  const ng = 5 + Math.floor(rnd() * 4);
  for (let g = 0; g < ng; g++)
    for (let k = 0; k < 1 + Math.floor(rnd() * 3); k++) {
      const price = 0.08 + rnd() * 0.85;
      slate.push(leg("L" + g + "_" + k, "G" + g, +price.toFixed(2), Math.min(0.97, Math.max(0.03, price + (rnd() - 0.5) * 0.1))));
    }
  const target = ODDS[Math.floor(rnd() * ODDS.length)];
  const n = 1 + Math.floor(rnd() * 5);
  const r = PB.build(slate, { target, n, now: NOW });
  const hi = PB.hiOf(PB.decOf(target));
  // v0.21.55: legs with similar odds first (1.5 times the profit, then 2), any legs only when there are none.
  const near = n > 1 ? brute(slate, target, n, hi, 1.5) || brute(slate, target, n, hi, 2) : null;
  if (near) assert.ok(gap(r.legs) <= 2 + 1e-9 && !r.uneven, "similar odds");
  else if (n > 1 && !r.error) assert.ok(r.uneven, "says when they aren't");
  const b = near || brute(slate, target, n, hi) || brute(slate, target, n, 1e9);
  if (b == null) assert.ok(r.error, "expected no parlay");
  else {
    assert.ok(!r.error, r.error);
    assert.ok(r.decimal >= PB.decOf(target) - 1e-9, "pays at least the target");
    assert.ok(r.prob >= b * 0.995, "within 0.5% of the best possible chance: " + r.prob + " vs " + b);
    assert.equal(new Set(r.legs.map((l) => l.group)).size, n);
  }
}

// v0.21.20 typed odds: American odds from −1000 to +1000.
assert.deepEqual(PB.parseOdds("+200"), { odds: 200 });
assert.deepEqual(PB.parseOdds("200"), { odds: 200 });
assert.deepEqual(PB.parseOdds(" -150 "), { odds: -150 });
assert.deepEqual(PB.parseOdds("−150"), { odds: -150 });
assert.deepEqual(PB.parseOdds("-100"), { odds: 100 });
assert.deepEqual(PB.parseOdds("even"), { odds: 100 });
assert.deepEqual(PB.parseOdds("+1000"), { odds: 1000 });
assert.deepEqual(PB.parseOdds("-1000"), { odds: -1000 });
for (const bad of ["+1001", "-1500", "50", "-99", "", "abc", "+2x"]) assert.ok(PB.parseOdds(bad).error, bad);

// One leg (a single bet): the most likely bet that pays at least the odds.
legs = [leg("a", "G1", 0.3, 0.31), leg("b", "G2", 0.33, 0.33), leg("c", "G3", 0.4, 0.42), leg("d", "G4", 0.6, 0.6)];
r = PB.build(legs, { target: 200, n: 1, now: NOW }); // needs price <= 1/3
assert.equal(r.legs.length, 1);
assert.equal(r.legs[0].id, "b");
assert.equal(r.american, "+203");
// A favourite: −150 needs a price of at most 60¢.
r = PB.build(legs, { target: -150, n: 1, now: NOW });
assert.equal(r.legs[0].id, "d");
assert.equal(r.american, "−150");
// Negative odds with two legs: two 80¢ legs pay 1.5625 (−178), which beats −200.
legs = [leg("a", "G1", 0.8, 0.8), leg("b", "G2", 0.8, 0.8), leg("c", "G3", 0.5, 0.5)];
r = PB.build(legs, { target: -200, n: 2, now: NOW });
assert.deepEqual(r.legs.map((l) => l.id).sort(), ["a", "b"]);
assert.equal(r.american, "−178");

// When every bet pays too much to land near the target, return the closest and say so.
legs = [leg("a", "G1", 0.5, 0.5), leg("b", "G2", 0.5, 0.5), leg("c", "G3", 0.5, 0.5)];
r = PB.build(legs, { target: 100, n: 3, now: NOW });
assert.equal(r.american, "+700");
assert.equal(r.closest, true);
assert.equal(PB.build(legs, { target: 300, n: 2, now: NOW }).closest, false);

// Picks file adapter: dedupes the same contract, skips flagged legs, finds start times.
const file = {
  picks: [
    { ticker: "T1", side: "yes", label: "Over 45.5", game: "DAL @ LA", game_key: "k1", kind: "total", ask: 0.5, fee: 0.02, cost: 0.52, model_prob: 0.55, market_prob: 0.49, url: "u1" },
    { ticker: "T2", side: "yes", label: "Player 50+ yards", game: "DET @ MIN", game_key: "k2", kind: "prop", ask: 0.4, fee: 0.02, model_prob: 0.45, market_prob: 0.39, flags: ["thin book"] },
  ],
  best_plays: [{ ticker: "T1", side: "yes", label: "Over 45.5", game: "DAL @ LA", ask: 0.5, model_prob: 0.55 }],
  games: [{ away: "DAL", home: "LA", kickoff_utc: "2026-12-21T01:20:00Z", legs: [{ ticker: "T3", side: "no", label: "LA does not win by 7+", game: "DAL @ LA", game_key: "k1", kind: "spread", ask: 0.6, fee: 0.02, model_prob: 0.62 }] }],
};
const fl = PB.fromPicksFile(file);
assert.deepEqual(fl.map((l) => l.id).sort(), ["T1|yes", "T3|no"]);
assert.equal(fl.find((l) => l.id === "T1|yes").price, 0.52);
assert.equal(fl.find((l) => l.id === "T3|no").price, 0.62);
assert.equal(fl[0].start, Date.parse("2026-12-21T01:20:00Z"));

// La Liga adapter: started matches are skipped; price = ask + fee; Kalshi chance = mid.
const ll = PB.fromLaLiga({
  upcoming: [
    { home_short: "Alavés", away_short: "Elche", date: "2026-12-20", kickoff: "2026-12-20T17:30:00Z", event_ticker: "E1", started: false, markets: [{ label: "Draw", ticker: "E1-TIE", model: 0.25, ask: 0.27, bid: 0.26, fee: 0.0138 }] },
    { home_short: "A", away_short: "B", date: "2026-12-19", event_ticker: "E0", started: true, markets: [{ label: "A wins", ticker: "E0-A", model: 0.5, ask: 0.5, bid: 0.49, fee: 0.0175 }] },
  ],
});
assert.equal(ll.length, 2, "YES and NO side of the one open match");
assert.ok(Math.abs(ll[0].price - 0.2838) < 1e-9);
assert.equal(ll[0].market, 0.265);
assert.equal(ll[0].game, "Alavés vs Elche");
// Chance = Kalshi mid + 10% of the model's gap (Kalshi beat every model in the backtests).
assert.ok(Math.abs(ll[0].prob - (0.265 + 0.1 * (0.25 - 0.265))) < 1e-9);
// NO side: costs 1 − bid plus fee, label reads naturally.
assert.equal(ll[1].label, "No draw");
assert.equal(ll[1].ask, 0.74);
assert.ok(Math.abs(ll[1].price - (0.74 + 0.0135)) < 1e-9, "fee at 74¢ is 1.35¢: " + ll[1].price);
assert.ok(Math.abs(ll[1].prob + ll[0].prob - 1) < 1e-9);
const ll2 = PB.fromLaLiga({ upcoming: [{ home_short: "A", away_short: "B", event_ticker: "E", markets: [
  { label: "Over 2.5 goals", ticker: "o", model: 0.5, ask: 0.5, bid: 0.49 },
  { label: "A wins by 2+", ticker: "s", model: 0.3, ask: 0.3, bid: 0.29 },
  { label: "B wins", ticker: "w", model: 0.3, ask: 0.3, bid: 0.29 },
  { label: "Both teams score", ticker: "b", model: 0.5, ask: 0.5, bid: 0.49 },
] }] }).map((l) => l.label);
assert.deepEqual(ll2.filter((x, i) => i % 2), ["Under 2.5 goals", "A does not win by 2+", "B does not win", "Not both teams score"]);

// Best-props rules: no long shots under 12¢ (Kalshi's cheap contracts hit less often than priced),
// and no books wider than 6¢. Here the 10¢ and wide-book legs would make the most likely +400.
legs = [
  leg("cheap", "G1", 0.1, 0.1, { ask: 0.1, bid: 0.09 }),
  leg("wide", "G2", 0.45, 0.47, { ask: 0.45, bid: 0.35 }),
  leg("ok1", "G3", 0.45, 0.45, { ask: 0.45, bid: 0.44 }),
  leg("ok2", "G4", 0.45, 0.45, { ask: 0.45, bid: 0.44 }),
];
r = PB.build(legs, { target: 300, n: 2, now: NOW });
assert.deepEqual(r.legs.map((l) => l.id).sort(), ["ok1", "ok2"]);
// A cheap leg's book may be at most a quarter of its ask wide (15¢ ask, 9¢ bid is out; 15/13 is in),
// and legs over 90¢ are left out.
legs = [
  leg("w15", "G1", 0.15, 0.15, { ask: 0.15, bid: 0.09 }),
  leg("t15", "G2", 0.15, 0.14, { ask: 0.15, bid: 0.13 }),
  leg("sure", "G3", 0.94, 0.95, { ask: 0.94, bid: 0.93 }),
  leg("m", "G4", 0.6, 0.6, { ask: 0.6, bid: 0.59 }),
];
r = PB.build(legs, { target: 900, n: 2, now: NOW });
assert.deepEqual(r.legs.map((l) => l.id).sort(), ["m", "t15"]);

// The picks file's parlay_pool (every clean priced leg) is read, with its bid for the gap rule.
const pool = PB.fromPicksFile({ parlay_pool: [
  { ticker: "P1", side: "no", label: "Under 4.5 receptions", game: "A @ B", game_key: "g1", kind: "prop", ask: 0.85, bid: 0.84, cost: 0.86, model_prob: 0.86, market_prob: 0.845, starts: "2026-12-21T18:00:00Z" },
] });
assert.equal(pool.length, 1);
assert.equal(pool[0].bid, 0.84);
assert.equal(pool[0].kind, "prop");

// CDL adapter: model fair odds; −1.5 and +1.5 maps are complements across teams.
const R = { data_through: "2026-12-14T00:00:00Z", upcoming: [{ match_id: "M1", date: "2099-01-15T19:00:00Z", team1: "A", team2: "B", best_of: 5 }] };
const scores = { "3-0": 0.1, "3-1": 0.2, "3-2": 0.25, "2-3": 0.2, "1-3": 0.15, "0-3": 0.1 };
const cl = PB.fromCDL(R, () => ({ p_win: 0.55, scores }));
const get = (s) => cl.find((l) => l.label === s).prob;
assert.ok(Math.abs(get("A wins the series") - 0.55) < 1e-9);
assert.ok(Math.abs(get("A −1.5 maps") - 0.3) < 1e-9);
assert.ok(Math.abs(get("B +1.5 maps") - 0.7) < 1e-9);
assert.ok(Math.abs(get("Goes the full 5 maps") - 0.45) < 1e-9);
assert.ok(cl.every((l) => l.price === l.prob && !l.priced));


// ------------------------------------------------------------- v0.21.52 Rate my bet
// Legs priced like Kalshi: price = ask + 1¢ fee, chance = the mid (bid 1¢ under the ask).
const kl = (id, game, ask, extra = {}) => leg(id, game, ask + 0.01, ask - 0.005, Object.assign({ ask, bid: ask - 0.01, market: ask - 0.005 }, extra));
{
  // The menu file's rows become legs; picks-file legs it lacks are added; starts come from the menu.
  const menu = { fields: ["ticker", "side", "label", "kind", "game", "ask", "bid", "fee", "market_prob", "model_prob", "url", "player"],
    games: [["nfl:1:JACDAL", "JAX @ DAL", "2026-12-28T01:20:00+00:00"]], urls: ["https://kalshi.com/x"],
    legs: [["W50", "yes", "Parker Washington: 50+ receiving yards", 1, 0, 0.6, 0.59, 0.017, 0.595, 0.6, 0, "Parker Washington"]] };
  const m = PB.fromMenu(menu, { parlay_pool: [{ ticker: "ML", side: "yes", label: "Jacksonville wins", game: "JAX @ DAL", game_key: "nfl:1:JACDAL", kind: "moneyline", ask: 0.63, bid: 0.62, cost: 0.647, model_prob: 0.621, market_prob: 0.625 }] });
  assert.equal(m.length, 2);
  const w = m.find((l) => l.id === "W50|yes");
  assert.equal(w.kind, "prop");
  assert.equal(w.group, "nfl:1:JACDAL");
  assert.equal(w.start, Date.parse("2026-12-28T01:20:00Z"));
  assert.ok(Math.abs(w.price - 0.617) < 1e-9);
  assert.equal(w.url, "https://kalshi.com/x");
  assert.equal(PB.fromMenu(null, { parlay_pool: [] }).length, 0); // no menu file: the picks file's legs
  assert.equal(PB.words("Nikola Jokić"), "nikola jokic");
  // Team nicknames find a team's bets (junior: "giants").
  assert.ok(PB.searchText({ label: "New York G wins", game: "NYG @ DET", group: "nfl:2026-12-28:NYGDET" }).includes("giants"));
  assert.ok(PB.searchText({ label: "LeBron James: 25+ points", game: "LAL @ BOS", group: "nba:2026-12-28:LALBOS", player: "LeBron James" }).includes("lakers"));
}
{
  // Graded against fair odds: our chance x payout. Kalshi's fee and spread make a plain bet a
  // little worse than fair, so the honest answer for most parlays is "bad" or "close call".
  const menu = [kl("a", "G1", 0.5), kl("b", "G2", 0.5), kl("c", "G3", 0.5)];
  let r = PB.rate([menu[0]], menu, { now: NOW });
  assert.equal(r.grade, "ok", r.headline); // 49.5% for 1/0.51: 97% of fair
  assert.ok(Math.abs(r.ev - 0.495 / 0.51) < 1e-9);
  assert.equal(PB.amOf(r.fair), "+102");
  assert.match(r.headline, /^Close call at −104\. We give it a 50% chance, so it would need to pay \+102 or better\.$/);
  r = PB.rate([menu[0], menu[1]], menu, { now: NOW });
  assert.equal(r.grade, "bad"); // 0.94 of fair
  assert.match(r.call, /^Pass unless your app pays \+308 or more\./);
  // A leg the model likes (55% on a 51¢ cost) makes a good bet.
  const edge = kl("e", "G4", 0.5, { prob: 0.56 });
  r = PB.rate([edge], menu.concat(edge), { now: NOW });
  assert.equal(r.grade, "good");
  assert.equal(r.call, "Worth a bet at this price.");
}
{
  // The weak leg, and a similar bet that keeps the good leg and swaps the weak one.
  const menu = [kl("a", "G1", 0.5), kl("b", "G2", 0.5), kl("c", "G3", 0.5, { prob: 0.51 }), kl("weak", "G4", 0.5, { prob: 0.4 })];
  const r = PB.rate([menu[0], menu[3]], menu, { now: NOW });
  assert.equal(r.grade, "bad");
  assert.equal(r.weak.id, "weak");
  assert.ok(r.suggestion, "a similar bet");
  assert.deepEqual(r.suggestion.kept.map((l) => l.id), ["a"]);
  assert.deepEqual(r.suggestion.added.map((l) => l.id), ["c"]);
  assert.ok(r.suggestion.ev > r.ev * 1.03);
  assert.match(r.call, /^The swap below is better, but still a pass unless your app pays \+\d+ or more\.$/);
  // A wide book is called out.
  const w = PB.rate([kl("wide", "G1", 0.5, { bid: 0.42 })], menu, { now: NOW });
  assert.ok(w.notes.some((x) => /gap between/.test(x.text)));
}
{
  // Junior's example (Dec 27): Jaguars to win plus Parker Washington 50+ receiving yards, the
  // only game left. The weak leg is the yards; the swap stays in that game (Jakobi Meyers 25+)
  // and pays almost the same.
  const g = "JAX @ DAL";
  const ml = kl("JAX ML", g, 0.62, { kind: "game", prob: 0.61, alone: 0.57 });
  const yds = kl("Washington 50+", g, 0.74, { kind: "prop", prob: 0.73, alone: 0.64, player: "Parker Washington" });
  const meyers = kl("Meyers 25+", g, 0.76, { kind: "prop", prob: 0.78, alone: 0.8, player: "Jakobi Meyers" });
  const others = [kl("Washington 40+", g, 0.85, { kind: "prop", prob: 0.84 }), kl("DAL total", g, 0.5, { kind: "game", prob: 0.49 })];
  const r = PB.rate([ml, yds], [ml, yds, meyers, ...others], { now: NOW });
  assert.equal(r.sameGame, true);
  assert.equal(r.grade, "bad");
  assert.equal(r.weak.id, "Washington 50+");
  assert.ok(Math.abs(r.alone - 0.57 * 0.64) < 1e-9);
  assert.ok(r.notes.some((x) => /same game \(JAX @ DAL\)/.test(x.text)));
  assert.ok(r.suggestion, "a swap within the game");
  assert.deepEqual(r.suggestion.kept.map((l) => l.id), ["JAX ML"]);
  assert.deepEqual(r.suggestion.added.map((l) => l.id), ["Meyers 25+"]);
  assert.ok(r.suggestion.decimal < r.decimal && r.suggestion.decimal >= 1 + (r.decimal - 1) * 0.95, "almost the same payout");
  assert.equal(r.suggestion.sameGame, true);
  assert.match(r.call, /still a pass unless your app pays/);
  // Nothing better open: no suggestion, and the reason.
  const lone = PB.rate([ml, yds], [ml, yds], { now: NOW });
  assert.equal(lone.suggestion, null);
  // junior (Dec 27): always give a suggested pick, even on a thin market. A thin-market leg is
  // suggested like any other, with the warning; one left out for another reason only as the
  // closest option when nothing else fits.
  const thin = kl("Meyers 25+", g, 0.76, { kind: "prop", prob: 0.78, flag: "Thin market: 25 contracts open." });
  const t = PB.rate([ml, yds], [ml, yds, thin], { now: NOW });
  assert.deepEqual(t.suggestion.added.map((l) => l.id), ["Meyers 25+"]);
  assert.equal(t.suggestion.fallback, false);
  assert.equal(t.suggestion.flagged.length, 1);
  const flagged = kl("Meyers 25+", g, 0.76, { kind: "prop", prob: 0.78, flag: "Model 80% vs Kalshi 75%: gap too large." });
  const f = PB.rate([ml, yds], [ml, yds, flagged], { now: NOW });
  assert.equal(f.suggestion.fallback, true);
  assert.equal(f.suggestion.better, true);
  assert.deepEqual(f.suggestion.dropped.map((l) => l.id), ["Washington 50+"]);
  // Nothing beats the user's bet: the closest is still shown, marked not better.
  const worse2 = kl("Washington 40+", g, 0.85, { kind: "prop", prob: 0.8 });
  const nb = PB.rate([ml, yds], [ml, yds, worse2], { now: NOW });
  assert.ok(nb.suggestion && nb.suggestion.better === false && nb.suggestion.fallback === true);
  assert.match(nb.call, /Nothing similar open now beats your bet; the closest option is below\./);
  const f2 = PB.rate([ml, flagged], [ml, yds, flagged], { now: NOW });
  assert.ok(f2.notes.some((x) => /left this out of our own picks\. Model 80%/.test(x.text)));
  assert.notEqual(f2.grade, "good");
  assert.ok(lone.notes.some((x) => /Only 1 game has open bets/.test(x.text)), JSON.stringify(lone.notes));
  assert.match(lone.call, /^Pass unless your app pays/);
}
{
  // Suggestions stay in the user's sport (the Today page pools every sport).
  const nfl1 = kl("N1", "nfl:1:AB", 0.5, { group: "nfl:1:AB", prob: 0.4 }), nfl2 = kl("N2", "nfl:1:CD", 0.5, { group: "nfl:1:CD" });
  const cfb = kl("C1", "cfb:1:XY", 0.5, { group: "cfb:1:XY", prob: 0.6 });
  const r = PB.rate([nfl1, nfl2], [nfl1, nfl2, cfb, kl("N3", "nfl:1:EF", 0.5, { group: "nfl:1:EF", prob: 0.49 })], { now: NOW });
  assert.ok(r.suggestion && r.suggestion.legs.every((l) => l.group.startsWith("nfl:")), JSON.stringify(r.suggestion && r.suggestion.legs.map((l) => l.id)));
}
{
  // Long shots, near-certain legs, both sides of one bet, and started games.
  const shot = kl("shot", "G1", 0.08);
  const menu = [shot, kl("p", "G2", 0.28), kl("q", "G3", 0.29), kl("r", "G4", 0.27)];
  let r = PB.rate([shot], menu, { now: NOW });
  assert.equal(r.grade, "bad");
  assert.ok(r.notes.some((x) => /long shot at 8¢/.test(x.text)));
  assert.ok(r.suggestion && r.suggestion.more && r.suggestion.legs.length === 2, "no single pays this much in range, so two legs");
  r = PB.rate([kl("sure", "G1", 0.95, { prob: 0.99 })], menu, { now: NOW });
  assert.ok(r.notes.some((x) => /raises the payout only/.test(x.text)));
  assert.notEqual(r.grade, "good");
  r = PB.rate([kl("T|yes", "G1", 0.5), kl("T|no", "G1", 0.51)], menu, { now: NOW });
  assert.equal(r.grade, "bad");
  assert.ok(r.notes.some((x) => /both sides/.test(x.text)));
  r = PB.rate([kl("late", "G1", 0.5, { start: NOW - 60000 })], menu, { now: NOW });
  assert.equal(r.grade, "bad");
  assert.equal(r.headline, "Bad bet: it can’t be placed as it stands.");
  assert.equal(PB.rate([], menu).error, "Add at least one bet.");
}

console.log("All parlay builder tests passed.");
