# v0.21.29 — The side on the card is always the side we grade

- **One source per game (NFL, NBA, college football):** once a game's pick is saved, the winner, chance, spread and total on its card all come from that saved record, which is also what Hit or Miss uses. The finished card grades those saved sides and never works them out again. The NBA "Our picks" table uses the same pick as the card.
- **Gaps closed:**
  - NFL cards took the winner from the sportsbook line while grading used Kalshi's price, so a near 50/50 game could show one team and grade the other.
  - An exact 50/50 with nothing to break the tie now says "Too close to call".
  - When a posted line drops out of the data before kickoff, the side we had against it can no longer flip.
  - Neutral-site games that ESPN lists the other way round now find their saved pick.
  - College football games against a team we don't model showed a pick that was never saved. It is now saved and graded.
  - College football spreads and totals are graded on the sportsbook line until Kalshi posts one, so the card can show them.
- **Stress test:** `tests/test_shown_vs_graded.py` runs 2,100 made-up games through three refreshes each, plus every finished game in the record, and fails if the side shown, the side saved and the grade ever disagree. It runs with every full test run.
- Past grades are unchanged.

Files: `prediction.js`, `results.js`, `kalshi_sport.js`, `model/game_results.py`, tests, version stamps 0.21.29.
