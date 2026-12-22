# v0.21.28 — Real spreads only, soccer and CDL tracked, less text

- **Spreads and totals (NFL, NBA, college football):** cards and tables only show a line that is really posted: the one saved for grading, then the picks file's, then the sportsbook line on ESPN's schedule. Before, a game with no saved line showed our own projected margin as a spread (e.g. −1.8). With no line anywhere the card says "Not posted yet".
- **NBA:** when Kalshi has priced the winner but not the spread or total, the card shows the winner and chance only. No more "to win by 5.1" next to a 51% chance.
- **Soccer cards:** expected goals are gone. They came from the goals model alone and could favour the other team than the pick.
- **Pick tracker and units:** La Liga, Premier League and CDL match picks are recorded, one per match, at Kalshi's price on the first refresh in the last 24 hours before the start. A match Kalshi hasn't priced can't be recorded. Picks already in the tracker are unchanged.
- **Less text:** the NFL, NBA, college football and CDL notes are one line or gone, "Pass" confidence boxes are hidden, and the "LOCAL EDITION" labels are removed. Finished games list the Kalshi picks one short line each with a tally; every result is still there.
- **Tests:** `tests/test_tracker_matches.py` is new; `tests/test_graded_lines.js` covers the posted lines.

Files: `results.js`, `prediction.js`, `slate.js`, `slate.css`, `kalshi_sport.js`, `daily_picks.js`, `fair_price.js`, `confidence.js`, `soccer.js`, `soccer_lines.js`, `cdl.js`, `tracker.js`, `model/tracker.py`, `model/refresh_all.py`, tests, all pages (version stamps 0.21.28).
