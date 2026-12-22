// v0.21.27: the card shows, before kickoff, the exact spread and total that Hit or Miss will use.
const assert = require("node:assert/strict");

// A tiny DOM: enough to read the text the page would show.
class Node {
  constructor(tag) { this.tag = tag; this.kids = []; this.style = {}; this.dataset = {}; this.className = ""; this.own = ""; }
  set textContent(t) { this.own = String(t); this.kids = []; }
  get textContent() { return this.own + this.kids.map((k) => (typeof k === "string" ? k : k.textContent)).join(" "); }
  appendChild(k) { this.kids.push(k); return k; }
  append(...k) { this.kids.push(...k); }
  replaceChildren(...k) { this.own = ""; this.kids = k; }
  setAttribute() {}
}
global.window = {};
global.document = { createElement: (t) => new Node(t) };
const R = require("../results.js");
require("../prediction.js");
const P = window.JLPrediction;

const team = (abbreviation) => ({ team: { abbreviation, displayName: abbreviation } });
const g = { id: "1", state: "pre", date: "2026-12-22T01:15:00Z", away: team("NE"), home: team("KC") };
const rec = {
  key: "nfl:2026-12-21:NE@KC", sport: "nfl", away: "NE", home: "KC", kickoff: g.date,
  model: { home_margin: 6, total: 40, home_win: 0.7 }, market: { spread_home: -10.5, total: 36.5, kalshi_home_win: 0.83 },
  pick: { home_win: 0.83, home_margin: 10.5, total: 37.1 }, final: null,
};
const pred = { homeFav: true, source: "blend", fav: "KC", favName: "KC", other: "NE", homeCode: "KC", awayCode: "NE", prob: 0.83, margin: 10.5, total: 37.1, market: "Sportsbook KC −10.5, total 36.5", notes: [] };

R.setData({ games: [rec] });
const shown = R.graded("NFL", g);
assert.deepEqual(shown, { spread: "NE +10.5", total: "Over 36.5" });
// Saved predictions (written by model/game_results.py) win, and the later grade uses the same sides.
for (const pr of R.grade(rec, { away: 10, home: 20 })) if (pr.market !== "winner") assert.equal(pr.label, shown[pr.market]);
rec.predictions = R.grade(rec, null);
assert.deepEqual(R.graded("NFL", g), shown);

let text = P.banner(new Node("div"), pred, shown).textContent;
assert.match(text, /KC to win · 83% chance/);
assert.match(text, /Spread NE \+10\.5/);
assert.match(text, /Total Over 36\.5/);
assert.doesNotMatch(text, /KC −10\.5/);
// The picks file no longer has the game: the card keeps the saved pick, not the model on its own.
const other = P.forSlate(g, "NFL", { home_score: 17, away_score: 20, home_win_probability: 0.4 });
assert.deepEqual([other.fav, other.prob, other.source], ["KC", 0.83, "blend"]);
// v0.21.28: nothing saved to grade yet. Only a real posted line is shown, never our own margin as a spread.
R.setData({ games: [] });
assert.equal(R.graded("NFL", g), null);
const model = P.forSlate(g, "NFL", { home_score: 20.9, away_score: 19.1, home_win_probability: 0.55 });
assert.deepEqual(P.lines(model, g, "NFL"), {});
text = P.banner(new Node("div"), model, P.lines(model, g, "NFL")).textContent;
assert.match(text, /KC to win · 55% chance/);
assert.match(text, /Spread — Not posted yet/);
assert.match(text, /Total — Not posted yet/);
assert.doesNotMatch(text, /1\.8|40\.0/);
// The sportsbook line on ESPN's schedule: our side of the real number.
const withLine = (line, total) => Object.assign({}, g, { reference: { provider: "DraftKings", line, total } });
assert.deepEqual(P.lines(model, withLine("KC -3", 41.5), "NFL"), { spread: "NE +3", total: "Under 41.5" });
assert.deepEqual(P.lines(model, withLine("KC -1.5", 38.5), "NFL"), { spread: "KC −1.5", total: "Over 38.5" });
assert.deepEqual(P.lines(model, withLine("KC -1.8", null), "NFL"), {}); // not a real line
// The picks file's own line comes before ESPN's; the NFL file stores the home margin, a spread is its negative.
const file = P.fromNFL({ home: "KC", away: "NE", line_spread_home: 10.5, line_total: 36.5, outlook: { favourite: "KC", favourite_win: 0.83 },
  model: { home_margin: 6, total: 40 }, blend: { home_margin: 10.5, total: 37.1 } }, {});
assert.deepEqual(P.lines(file, withLine("KC -9", 35.5), "NFL"), { spread: "NE +10.5", total: "Over 36.5" });

// NBA: Kalshi has priced the winner but not the spread or total. No margin or projected score of our own.
const nba = { away: "TOR", home: "WAS", kalshi_home_win: 0.495, blend_home_win: 0.495, model: { home_win: 0.33, home_margin: -5.1, total: 225 } };
let n = P.fromNBA(nba, { model: { w: 0 } });
assert.deepEqual([n.fav, n.margin, n.total, n.homeScore], ["TOR", null, null, undefined]);
assert.match(P.headline(n), /^TOR to win · 5[01]% chance$/);
n = P.fromNBA(Object.assign({}, nba, { kalshi_spread: { team: "TOR", points: 1.5 }, kalshi_total: 218.5 }), { model: { w: 0 } });
assert.deepEqual([n.margin, n.total, n.line], [1.5, 218.5, { spread_home: 1.5, total: 218.5 }]);
// The same for a pick kept from the last refresh.
R.setData({ games: [Object.assign({}, rec, { pick: { home_win: 0.52, home_margin: 5.1, total: 40 }, market: { kalshi_home_win: 0.52 }, predictions: undefined })] });
n = P.forSlate(g, "NFL", null);
assert.deepEqual([n.fav, n.prob, n.margin, n.total], ["KC", 0.52, null, null]);

console.log("All graded line tests passed.");
