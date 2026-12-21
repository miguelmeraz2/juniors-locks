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
function brute(legs, target, n, hi) {
  const lo = PB.decOf(target);
  legs = legs.filter((l) => l.ask >= 0.12 && l.ask <= 0.9); // the builder's price range
  const games = [...new Set(legs.map((l) => l.group))];
  let best = null;
  const rec = (gi, chosen) => {
    if (chosen.length === n) {
      const d = chosen.reduce((a, l) => a / l.price, 1);
      const p = chosen.reduce((a, l) => a * l.prob, 1);
      if (d >= lo - 1e-9 && d <= hi && (!best || p > best)) best = p;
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
  const b = brute(slate, target, n, PB.hiOf(PB.decOf(target))) || brute(slate, target, n, 1e9);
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

console.log("All parlay builder tests passed.");
