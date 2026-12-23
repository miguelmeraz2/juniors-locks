# v0.21.31 — Live scores

- **Scores update without a reload** on the NFL, NBA, college football, La Liga, Premier League and Today pages. While a game is on, the page re-reads ESPN's scoreboard every 20 seconds and changes only the cards that moved, so open panels, the search and the scroll position stay put.
- **Live label:** a red LIVE label shows the clock and period. When a game ends, its card switches to the final score and grades our pick.
- **Soccer cards** now show the live or final score above our pregame numbers.
- **No wasted requests:** nothing is read when no game is on, or when the page or its tab is hidden. If ESPN can't be reached, the last scores stay, a line says so, and the page keeps trying less often (every 5 minutes at most).
- **Not covered:** Call of Duty matches. The site has no live source for them.
- Picks, grades and models are unchanged.

Files: `live_scores.js` (new), `slate.js`, `soccer.js`, `today.js`, `results.js`, `slate.css`, pages, tests, version stamps 0.21.31.
