// v0.21.21 soccer card numbers: one pick plus our moneyline, spread and total.
const assert = require("node:assert/strict");
global.window = {};
const L = require("../soccer_lines.js");
require("../parlay_builder.js");
const PB = window.JLParlayBuilder;
const fs = require("node:fs");
const path = require("node:path");

const close = (a, b, msg) => assert.ok(Math.abs(a - b) < 1e-9, msg + ": " + a + " vs " + b);

// Fair American odds.
assert.equal(L.american(0.5), "\u2212100");
assert.equal(L.american(0.8), "\u2212400");
assert.equal(L.american(0.2), "+400");

// A match Kalshi hasn't priced: the goals model as it is.
const bare = {
  home_short: "Home", away_short: "Away", markets: [],
  model: { home: 0.5, draw: 0.3, away: 0.2, xg_home: 1.5, xg_away: 1.0,
    over: { "1.5": 0.7, "2.5": 0.45, "3.5": 0.25 },
    home_by: { "1": 0.5, "2": 0.25, "3": 0.1 }, away_by: { "1": 0.2, "2": 0.06, "3": 0.02 } },
};
let n = L.numbers(bare);
assert.equal(n.priced, false);
close(n.home, 0.5, "home"); close(n.draw + n.home + n.away, 1, "sums to 1");
assert.equal(n.pick.who, "home"); assert.equal(n.pick.name, "Home");
// Home −0.5 is 50% exactly: the nearest line to 50%.
assert.deepEqual([n.spread.team, n.spread.line], ["Home", "\u22120.5"]);
// Over 2.5 at 45% is shown as Under 2.5 at 55%.
assert.equal(n.total.side, "Under"); assert.equal(n.total.line, "2.5"); close(n.total.prob, 0.55, "under");

// With home_by 2 at 0.45 the nearest line is home −1.5 at 45%, shown from the favourite's side.
n = L.numbers(Object.assign({}, bare, { model: Object.assign({}, bare.model, { home: 0.7, draw: 0.2, away: 0.1, home_by: { "1": 0.7, "2": 0.45, "3": 0.2 }, away_by: { "1": 0.1 } }) }));
assert.deepEqual([n.spread.team, n.spread.line], ["Home", "\u22121.5"]); close(n.spread.prob, 0.45, "home -1.5");
// Away favoured: home +0.5 (1 − 0.45 = 55%) is nearest... shown as Away −0.5 at 45%.
n = L.numbers(Object.assign({}, bare, { model: Object.assign({}, bare.model, { home: 0.3, draw: 0.25, away: 0.45, home_by: { "1": 0.3, "2": 0.1 }, away_by: { "1": 0.45, "2": 0.2 } }) }));
assert.deepEqual([n.spread.team, n.spread.line], ["Away", "\u22120.5"]); close(n.spread.prob, 0.45, "away -0.5");

// Every match in both league files: numbers are sane, and each priced market's chance matches
// the Bet Builder's (so the card and the builder agree).
for (const lg of ["laliga", "epl"]) {
  const d = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "model", lg + "_results.json"), "utf8"));
  const legs = PB.fromSoccer(d);
  for (const u of d.upcoming) {
    const x = L.numbers(u);
    close(x.home + x.draw + x.away, 1, lg + " result sums to 1");
    for (const p of [x.pick.prob, x.spread.prob, x.total.prob]) assert.ok(p >= 0 && p <= 1);
    assert.ok(x.total.prob >= 0.5, "total shows the side at 50%+");
    assert.equal(x.spread.team, x.home >= x.away ? u.home_short : u.away_short, "spread is the favourite's line");
    assert.ok(x.pick.prob === Math.max(x.home, x.draw, x.away));
    assert.ok(/^[+\u2212]\d+\.5$/.test(x.spread.line), x.spread.line);
    for (const m of u.markets || []) {
      if (!/goals$/.test(m.label) || m.bid == null) continue;
      const leg = legs.find((l) => l.id === m.ticker);
      if (!leg) continue;
      const mid = (m.ask + m.bid) / 2;
      close(leg.prob, mid + L.MODEL_WEIGHT * (m.model - mid), lg + " " + m.label + " same as Bet Builder");
    }
  }
  // If Kalshi priced the match, the result chances moved toward Kalshi.
  // (A match that has kicked off ignores live prices on purpose; see below.)
  const u = d.upcoming.find((v) => !v.started && (v.markets || []).some((m) => m.label === "Draw" && m.bid != null));
  if (u) assert.equal(L.numbers(u).priced, true);
}

// Started matches use pregame numbers only (no in-play prices).
const live = Object.assign({}, bare, { started: true, markets: [{ label: "Home wins", ask: 0.95, bid: 0.94, model: 0.5 }] });
assert.equal(L.numbers(live).priced, false);
close(L.numbers(live).home, 0.5, "started ignores live price");

console.log("All soccer lines tests passed.");
