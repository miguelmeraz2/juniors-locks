# Junior's Locks v0.21.16: La Liga section with its own model

Date: 2026-12-19. Started from Barcelona vs Real Sociedad.

## What's new
- **La Liga tab** on the home page, next to CDL, with four views:
  - **Matches:** every La Liga match in the next 14 days. Each card shows home, draw and away chances, expected goals, "Our pick", the most likely scores, over 2.5 and both-teams-score. It also has a **Model vs Kalshi** table covering win/draw, margins ("wins by 2+"), totals and both-teams-score. Each row shows the model's chance, the Kalshi ask and the edge after Kalshi's fee. A **Best plays** box at the top lists one play per match when the model beats the ask by 3¢ or more. Once a match kicks off, edges are hidden because Kalshi's prices are in-play.
  - **Power ratings:** attack, defence, goals per 90 against an average team, the chance to beat an average team, and this season's record.
  - **Results:** this season's scores, with the model's pregame chances and whether its call was right.
  - **Validation:** the walk-forward test, calibration and the settings comparison.
- **Model (model/laliga.py):** each team gets an attack and a defence rating, plus a home boost. Goals are Poisson. Older matches count less (half-life 365 days), ratings are pulled toward average, and promoted teams start below average. The settings were chosen with a walk-forward test that refits every Monday using only earlier matches.
- **Data:**
  - Three past seasons come from openfootball/football.json on GitHub (public domain).
  - This season's scores come from Kalshi's settled "Correct Score" markets, because openfootball's current season is weeks behind.
  - Prices come from Kalshi.
  - football-data.co.uk is blocked in the cloud, so it isn't used. No key or secret is needed.
- **Refresh:** a new `laliga-team` job. It runs in the daily full refresh and in the 30-minute quick refresh, because prices move on match days. To run it on the Mac: `bash refresh_laliga.command` (add `--offline` to reuse the downloads).

## Results (2026-12-19)
- Data: 1,284 matches. 2 of this season's Kalshi matches have no final score on Kalshi yet, and they're retried once a day.
- Walk-forward test, 524 matches since July 2025:
  - Log loss: 0.960. A no-model baseline (long-run home/draw/away rates) scores 1.050.
  - Top pick right: 54%.
  - The settings it compared were all within 0.004 log loss of each other.
- Barcelona vs Real Sociedad (Dec 19): Barcelona 85%, draw 9%, Real Sociedad 6%, with expected goals of 3.7 to 1.0. Kalshi priced it within about 2¢ on every market, so the model shows no edge.

## Known gaps
- The model uses scores only. Lineups, injuries, rotation and red cards aren't in it, so check team news.
- The model hasn't been tested against Kalshi's historical prices yet. Treat the edges as leans.
- The calibration table shows the model is **too cautious on big favourites**. When it said 70-80%, the favourite won 87.5% of the time (40 matches). So underdog and draw "edges" against a heavy favourite, like Deportivo or the draw vs Real Madrid, are the least trustworthy. The next step is a calibration fix fitted on the walk-forward results.
- Kalshi rate-limits its public API. If a price call is refused, that market is missing until the next refresh. The page's Validation tab lists the notes.
- La Liga picks don't go into the Pick tracker yet.

## Verification
- `python -m pytest tests`: 137 passed, including the 11 new tests in tests/test_laliga.py (no look-ahead, fee maths, name mapping, in-play edge hiding, refresh validation). The Node tests passed too.
- The site was served with `serve.command`. These pages were loaded in headless Chrome: laliga.html (all four views, light, dark and phone width) and the home page's La Liga tabs. They had no console errors. ESPN (NFL tab) and cdl_results.json (not in this checkout) failed to load as before.
