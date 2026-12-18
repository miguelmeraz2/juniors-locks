# Junior's Locks v0.21.13: skill-or-luck check, parlay cost line, one stake cap per game

Date: 2026-12-18. Ideas from "The Quantitative Edge in Sports Pricing" (sections 07, 09 and 11).

## What changed
- **Pick tracker → "Skill or luck?"** A new table and headline stat run a one-sided t-test on profit per $1 and on closing-price value. t must reach 2.33 before a record counts as more than luck, which luck alone would do about 1 time in 100. For each row it also shows how many picks it would take to confirm the current average, and to confirm a 2% edge: n = (2.33 × spread ÷ edge)².
  - On today's live record (47 settled singles): profit t = −0.71, "No edge yet". Closing price t = +0.40, "Could be luck". Parlays: t = −2.58, "Losing for real".
- **Parlay cards → "Built-in cost".** Each parlay card (NFL, NBA, college football, compact and full) shows how much of the stake Kalshi's fees and spread take across all legs, measured against Kalshi's own combined chance: 1 − Π(Kalshi chance) ÷ Π(price + fee). It also shows the average per leg. Today's NBA 2-leg parlay comes to about 5.9%.
- **One stake cap per game.** Single picks on the same game win or lose together, so their suggested stakes now share one 2% cap.
  - In the tracker, a new pick only gets the room its game has left. A pick already listed somewhere else keeps its stake, and recorded stakes are never changed. On Dec 18, CIN @ ALA had 5.55% across 4 picks.
  - In pick tables and Best plays, stakes for the same game in one list are scaled down together and marked "game cap".
- **Closing-price tracking** was already on the tracker (v0.21.11). It now feeds the luck check.
- The college football Kalshi page now loads the shared stake and parlay-cost script. Page versions were bumped to 0.21.13 so phones don't show cached scripts.

## Verification (2026-12-18)
- `python -m pytest tests`: **103 passed**. That's 92 earlier tests plus 10 new ones in tests/test_tracker_edge_checks.py and 1 new JS/Python constant check. The Node tests (test_evaluation.js, test_references.js) passed too.
- The site was served with `serve.command`, using live data copied from the published site. These pages were loaded in headless Chrome, in light and dark mode: tracker.html, index.html#/tracker (also at phone size), slate.html for NFL, NBA and NCAAF, kalshi_picks.html, nba_kalshi.html and cfb_picks.html.
  - There were no script errors. The only failures were requests to ESPN, which this sandbox blocks, and model/nba_results.json and cfb_results.json, which weren't copied into the test folder.
  - The NFL card was checked with the Dec 14 file, because today's NFL file has no parlay.
- The game cap was checked in the browser: two bets on one game at 2% each were cut to 1% each, the same bet listed twice counted once, and changing the bankroll kept the cap.
