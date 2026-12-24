# v0.21.46: New NFL, NBA and college game models

- **NFL** forecasts now know the starting quarterback, rate each team's offence and defence against its schedule, and use the wind for totals.
- **NBA** forecasts now use the injury report, refreshed every 30 minutes, plus schedule-adjusted ratings and pace. Cards show them up to three days ahead.
- **College** forecasts add scoring ratings adjusted for opponents, and count games against FCS teams.
- **Average miss on the 2026 games kept aside until the end** (new model, with the old one in brackets):

| Sport | Games | Margin | Total |
|---|---|---|---|
| NFL | 224 | 9.46 (9.66) | 10.92 (11.51) |
| NBA | 451 | 11.24 (11.38) | 14.78 (14.92) |
| College | 569 | 12.26 (12.34) | 12.89 (12.97) |

- **College note:** the bigger college mix we had planned to use picked winners slightly worse on the 2026 games, so it was dropped. The site uses the single best addition from the earlier seasons instead.
- **They still don't beat the sportsbook line or Kalshi on their own.** How much the picks lean on our model against Kalshi's price is worked out the same way as before; for NBA it is still zero.
- **Past games under the Best Pick rule, new models:** NFL 299 of 486 (61.5%), college 154 of 257 (59.9%), NBA 110 of 208 (52.9%). College is just under the 60% rule, so college games are a Lean at most until that record improves.
- `model/benchmarks.json` has our past results next to the line, Kalshi, the favorite and Elo on the same games.
- The first refresh after this goes live runs the NFL model once and downloads past seasons, so it takes a few minutes longer.

Files: `model/nfl_model.py`, `model/nba_model.py`, `model/walkforward.py` (new), `model/cfb.py`, `model/cfb_research.py`, `model/cfb_picks.py`, `model/nba_picks.py`, `model/daily_picks.py`, `model/ensemble.py`, `model/confidence.py`, `model/recommend.py`, `model/game_results.py`, `model/refresh_all.py`, `model/cloud.py`, `slate.js`, `kalshi_sport.js`, tests, all pages (version stamps 0.21.46).

## Model performance page
- The past-game comparison above replaces the short table of old model tests.
- Live numbers against the market follow the model in use: once the new models have 30 finished games, only those are shown. Until then the page says how many came from the older ones.
- The NBA player bets paper test is listed with the other paper tests.
