# Junior's Locks v0.21.17: Premier League section

Date: 2026-12-19.

## What's new
- **EPL tab** on the home page, next to La Liga. It has the same four views: Matches (model vs Kalshi, best plays), Power ratings, Results and Validation.
- **One soccer engine.** `model/laliga.py` became `model/soccer.py`, which takes a `--league` option. `model/laliga.py` and `model/epl.py` are small entry points that the refresh jobs run. The page script is now `soccer.js`/`soccer.css`, shared by `laliga.html` and `epl.html`.
- **Premier League data:** openfootball `en.1` covers three past seasons, and Kalshi's `KXEPLSCORE` settled markets cover this season's scores. Prices come from `KXEPLGAME`, `SPREAD`, `TOTAL` and `BTTS`. The new refresh job `epl-team` runs in both the full and the quick refresh. To run it on the Mac: `bash refresh_epl.command`.
- **Kalshi names:** these are now matched by how much of the Kalshi name appears in the club name, so "Brighton" maps to "Brighton & Hove Albion FC". "Manchester" on its own is left unmatched because it's ambiguous. Team codes that aren't 3+3 letters (HULLFC = HUL + LFC) are read from the market tickers.
- **Big gaps aren't plays (both leagues).** When the model and Kalshi differ by 10¢ or more, the market is tagged "Check news" and kept out of Best plays, and a note lists those matches. A gap that size usually means the model is missing something it can't see.
  - Today's example: Hull City. They were promoted, and their results put them 5th on goals, but Kalshi prices them far lower.
- Teams with two-word names get two-letter badges (MU and MC instead of two "MAN" badges).

## Results (2026-12-19)
- Premier League: 1,263 matches, and every Kalshi score for this season was found.
  - Walk-forward test, 503 matches: log loss 1.005, against 1.062 for the no-model baseline. The top pick was right 50.5% of the time.
  - The Premier League is harder to call than La Liga (0.960). The same settings are used for both leagues, and the alternatives were all within 0.002 log loss for the Premier League.

## Verification
- `python -m pytest tests`: 141 passed. tests/test_laliga.py became tests/test_soccer.py, with new tests for league switching, Premier League names, team codes and both refresh jobs. The Node tests passed.
- The site was served with `serve.command`. epl.html and laliga.html were each checked in headless Chrome in all four views, light, dark and phone width, and the home EPL and La Liga tabs were checked too. None had console errors. ESPN (NFL) and cdl_results.json failed to load, as before.
