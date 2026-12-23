// v0.21.31: when the page re-reads ESPN's scoreboard, and what happens when a read fails.
const assert = require("node:assert/strict");
const L = require("../live_scores.js");

const at = (s) => Date.parse(s);
const game = (date, state, completed = false) => ({ date, state, completed });
const tip = "2026-12-23T00:00:00Z"; // 7 PM Eastern on Dec 22

// ESPN files games under the Eastern date, whatever the visitor's time zone.
assert.equal(L.espnDay(tip), "2026-12-22");
assert.equal(L.espnDay("2026-12-23T05:30:00Z"), "2026-12-23");
assert.equal(L.espnDay("2026-07-05T03:30:00Z"), "2026-07-04"); // daylight time

// Nothing on: no requests.
assert.equal(L.plan([], at(tip), 0), null);
assert.equal(L.plan([game(tip, "pre")], at("2026-12-22T23:00:00Z"), 0), null);
assert.equal(L.plan([game(tip, "post", true)], at("2026-12-23T03:00:00Z"), 0), null);
assert.equal(L.plan([game(tip, "post", false)], at("2026-12-23T03:00:00Z"), 0), null); // postponed
assert.equal(L.plan([game("", "in")], at(tip), 0), null);

// Start time reached (ESPN may still say "pre"), or live: every 20 seconds, only the days needed.
const now = at("2026-12-23T01:00:00Z");
assert.deepEqual(L.plan([game(tip, "pre"), game(tip, "in"), game("2026-12-24T00:00:00Z", "pre")], now, 0), { days: ["2026-12-22"], wait: 20e3 });
// Failed reads back off, to five minutes at most.
assert.equal(L.plan([game(tip, "in")], now, 2).wait, 80e3);
assert.equal(L.plan([game(tip, "in")], now, 50).wait, 300e3);
// A game stuck unfinished since yesterday is only checked every ten minutes.
assert.equal(L.plan([game(tip, "in")], at("2026-12-24T00:00:00Z"), 0).wait, 600e3);

// watch(): reads while live and on screen, reports failures, recovers, stops at the final.
(async () => {
  let clock = now, games = [game(tip, "in")], reads = 0, fail = false;
  global.window = { addEventListener() {}, frameElement: null };
  global.document = { visibilityState: "visible", addEventListener() {} };
  global.setInterval = () => 0;
  Date.now = () => clock;
  const note = { textContent: "", hidden: true };
  const w = L.watch({ games: () => games, note, fetch: async (days) => { reads++; assert.deepEqual(days, ["2026-12-22"]); if (fail) throw Error("down"); } });
  await new Promise(setImmediate);
  assert.equal(reads, 1);
  assert.match(note.textContent, /^Live scores · updated /);
  await w.check();
  assert.equal(reads, 1); // too soon
  clock += 20e3;
  document.visibilityState = "hidden";
  await w.check();
  document.visibilityState = "visible";
  window.frameElement = { hidden: true }; // another tab of the site is showing
  await w.check();
  assert.equal(reads, 1);
  window.frameElement.hidden = false;
  fail = true;
  await w.check();
  assert.equal(reads, 2);
  assert.match(note.textContent, /aren’t loading right now.*last update/);
  clock += 20e3;
  await w.check();
  assert.equal(reads, 2); // backing off
  clock += 20e3;
  fail = false;
  await w.check();
  assert.equal(reads, 3);
  assert.match(note.textContent, /^Live scores · updated /);
  games = [game(tip, "post", true)];
  clock += 60e3;
  await w.check();
  assert.equal(reads, 3);
  assert.equal(note.hidden, true);

  // results.js reload(): picks up newer files, and keeps the old ones if a read fails.
  const R = require("../results.js");
  const g = { id: "1", state: "in", date: tip, away: { team: { abbreviation: "NE" } }, home: { team: { abbreviation: "KC" } } };
  const rec = { sport: "nfl", away: "NE", home: "KC", kickoff: tip, market: {}, model: {} };
  const serve = (games) => async () => ({ ok: true, json: async () => ({ games }) });
  R.setData({ games: [] });
  await R.reload(serve([rec]));
  assert.ok(R.saved("NFL", g));
  await R.reload(async () => { throw Error("down"); });
  assert.ok(R.saved("NFL", g));
  console.log("Live score tests passed.");
})().catch((e) => { console.error(e); process.exit(1); });
