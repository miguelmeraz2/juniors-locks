# Junior's Locks v0.21.15: one clear "Our pick" on every game

Date: 2026-12-18. This came from Indiana @ BYU. The college football card showed "BYU −8.5", which is the raw team model on its own. The site's actual forecast blends that model with the sportsbook line, and it had Indiana by 0.6 at 52%.

## What changed
- **Our pick box on every game, every sport.** It shows who wins, by how much, the chance and the total, plus the market line next to it. You'll find it on:
  - NFL, NBA and college football game cards (Games & picks)
  - every game row on the three Kalshi picks pages
  - the one-line game rows, which now start with "Our pick: Indiana by 0.6, 52%"
- **Big projected scores** on game cards now match the pick (blend), so a card can't show two different winners.
- **The raw team model is labelled "Team model alone"** everywhere: the line box, the outlook, the graded calls, the Kalshi strip and the "why" lines under bets. The pick box gives its weight in the blend. When it picks a different winner, an amber line says so: "It picks a different winner, so it is not our pick."
- **Best bets that go against the pick are explained.** For example, "BYU wins by 4+" when the pick is Indiana is a price bet, not a call that BYU wins.
- **No market price loaded?** The box says "Team model only (no market blend)", in a dashed outline.
- NBA follows Kalshi (the model's weight is 0), and the box says so.

## Verification (2026-12-18)
- `python -m pytest tests`: 126 passed, including the new tests/test_prediction.js (Indiana @ BYU, NBA weight 0, NFL, and the no-market fallback).
- The site was served with `serve.command`, using live data from the published site. ESPN is blocked in the cloud, so game cards were rendered from schedules built out of the picks files. Pages checked in headless Chrome (light, dark and phone width): slate.html for NFL, NBA and NCAAF, kalshi_picks.html, nba_kalshi.html, cfb_picks.html, index, tracker, performance and references.
  - There were no script errors. The only failed requests were to ESPN and to data files that weren't copied into the test folder.
- Known gap: the NFL game card's team model (nfl_results.json) is a different NFL model from the one in the Kalshi picks file. Each page's "team model alone" line matches the numbers on that page, but the two pages can show different raw NFL numbers. The pick itself is the same on both.
