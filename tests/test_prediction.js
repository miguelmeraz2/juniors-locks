// v0.21.15 "Our pick": the pick box leads with the blended forecast and labels the raw team model.
const assert = require("node:assert/strict");
global.window = {};
require("../prediction.js");
const P = window.JLPrediction;

// Dec 18 Indiana @ BYU (college football file): blend Indiana by 0.6, team model alone BYU by 8.6.
const byu = {
  away: "IND", home: "BYU", away_name: "Indiana", home_name: "BYU",
  line: { spread_home: -1.5, total: 44.5, provider: "DraftKings" },
  model: { home_win: 0.4834, home_margin: -0.6359, total: 44.7487 },
  team_model: { home_margin: 8.5615, total: 47.0249, home_win: 0.7055 },
  outlook: { favourite: "Indiana", favourite_win: 0.5166, margin: 0.6359, total: 44.7487 },
  best_leg: { kind: "spread", team: "BYU", side: "yes", label: "BYU wins by 4+" },
};
let p = P.fromCFB(byu, { calibration: { weights: { margin: 0.0859 } } });
assert.equal(p.favName, "Indiana");
assert.equal(Math.round(p.prob * 100), 52);
assert.equal(p.margin.toFixed(1), "0.6");
// v0.21.22: the college football pick never carries the team model alone.
assert.equal(p.raw, null);
assert.equal(p.rawDisagrees, false);
assert.doesNotMatch(p.basis, /team model/i);
assert.match(p.best, /not a call that BYU wins/);
assert.match(P.summary(p), /^Our pick: Indiana by 0\.6, 52%/);
assert.ok(Math.abs(p.awayScore - p.homeScore - 0.6359) < 1e-9);

// No sportsbook line: the pick follows Kalshi's price, spread and total (never the team model alone).
const noLine = {
  away: "IND", home: "BYU", away_name: "Indiana", home_name: "BYU", line: null, model: null,
  kalshi_home_win: 0.495, kalshi_spread: { team: "IND", points: 1.5 }, kalshi_total: 45.5,
};
p = P.fromCFB(noLine, {});
assert.equal(p.favName, "Indiana");
assert.equal(Math.round(p.prob * 100), 51);
assert.equal(p.margin, 1.5);
assert.equal(p.total, 45.5);
assert.equal(p.raw, null);
assert.match(p.basis, /follows Kalshi/);
// Neither a line nor a Kalshi price: no pick at all.
assert.equal(P.fromCFB({ ...noLine, kalshi_home_win: null }, {}), null);
assert.deepEqual(P.fromCFB({ ...byu, flags_soft: ["Bowl/playoff game: teams have had weeks off."] }, {}).notes, ["Bowl/playoff game: teams have had weeks off."]);
// On a college football card with no picks-file match, no team-model fallback.
const cg = { home: { team: { abbreviation: "H", displayName: "Home" } }, away: { team: { abbreviation: "A", displayName: "Away" } } };
assert.equal(P.forSlate(cg, "NCAAF", { home_score: 30, away_score: 20, home_win_probability: 0.7 }), null);

// NBA with model weight 0: the pick follows Kalshi's win chance, spread and total.
const nba = {
  away: "OKC", home: "CHA", model: { home_margin: -3.6, total: 212.8, home_win: 0.3664 },
  kalshi_home_win: 0.3889, blend_home_win: 0.3889, kalshi_total: 212.5, kalshi_spread: { team: "OKC", points: 4.5 },
};
p = P.fromNBA(nba, { model: { w: 0 } });
assert.equal(p.fav, "OKC");
assert.equal(Math.round(p.prob * 100), 61);
assert.equal(p.margin, 4.5);
assert.equal(p.total, 212.5);
assert.equal(p.rawDisagrees, false);
assert.match(p.basis, /Follows Kalshi/);

// NFL: blended margin from the file; a NO on the favourite's spread is not flagged as a contradiction... a YES on the dog is.
const nfl = {
  away: "SEA", home: "PHI", line_spread_home: -11.5, line_total: 38.5,
  model: { home_margin: -7.8, total: 43.5 }, blend: { home_margin: -11.5, total: 39.0 },
  outlook: { favourite: "SEA", favourite_win: 0.8421 },
  best_leg: { kind: "spread", team: "PHI", side: "yes", label: "Philadelphia wins" },
};
p = P.fromNFL(nfl, { calibration: { nfl_team: { weights: { margin: 0 } } } });
assert.equal(p.fav, "SEA");
assert.equal(p.margin, 11.5);
assert.match(p.market, /SEA −11\.5/);
assert.match(p.best, /PHI|Philadelphia|not a call/);
nfl.best_leg = { kind: "total", label: "Over 38.5" };
assert.equal(P.fromNFL(nfl, {}).best, null);

// Slate fallback without a picks file: clearly the team model only.
const g = { home: { team: { abbreviation: "H", displayName: "Home" } }, away: { team: { abbreviation: "A", displayName: "Away" } } };
p = P.forSlate(g, "NFL", { home_score: 24, away_score: 20, home_win_probability: 0.62 });
assert.equal(p.source, "model");
assert.match(P.summary(p), /^Our pick: Home by 4\.0, 62%/);
console.log("Prediction (Our pick) tests passed");

// v0.21.19: the box shows our moneyline, spread and total (fair odds from our chance).
assert.equal(P.american(0.59), "−144");
assert.equal(P.american(0.41), "+144");
assert.equal(P.american(0.5), "−100");
console.log("Our pick moneyline tests passed");
