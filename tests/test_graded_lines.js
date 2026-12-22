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
// Nothing saved to grade yet: our own numbers, as before.
R.setData({ games: [] });
assert.equal(R.graded("NFL", g), null);
text = P.banner(new Node("div"), pred, null).textContent;
assert.match(text, /KC to win by 10\.5/);
assert.match(text, /Spread KC −10\.5/);

console.log("All graded line tests passed.");
