# v0.21.39: The record, all in one place

- **Model performance is rebuilt around the recorded picks.** It shows won–lost, units, return and closing line value for 7 days, 2 weeks, 30 days, 90 days or the site's lifetime, for every sport together or one at a time.
- **It breaks the record down** by sport, by bet type and by the confidence we gave, with a range showing how much a small sample leaves open. Results from fewer than 30 picks are grey.
- **It compares our model with the market** on the same games: Kalshi, always picking the favorite, and the point spread.
- **Live picks, paper tests and tests on past games are in separate parts** and are never added together.
- **A new call log saves every Best Pick, Lean and Pass** before the game starts, with the price and time, and every later change. The first Best Pick on a game is the one that counts. It starts when the site's single call per game is live. Nothing is filled in for earlier games.
- **Our forecast and Kalshi's price are saved** about 72, 24, 6 and 1 hours before each NFL, NBA and college football game.
- **All of it is recorded by the site's own refresh.** The old journal that only worked in a visitor's browser is gone from this page.
- **11 picks no longer count.** They were shown before their games on Dec 13, but the tracker started that night and saved them after the games. They stay in the Pick tracker, marked as saved late. Single picks go from 74–91 to 70–86.
- **Average closing line value has two decimals** on the Pick tracker too.
- Once the site makes one call per game, the Pick tracker records Best Picks in place of the Model picks and Best plays lists. The old rows stay.

Files: `performance.html`, `track_record.js`, `track_record.css`, `tracker.js`, `model/performance.py`, `model/call_log.py`, `model/tracker.py`, `model/refresh_all.py`, tests, all pages (version stamps 0.21.39). Removed: `performance.js`, `units.js`.
