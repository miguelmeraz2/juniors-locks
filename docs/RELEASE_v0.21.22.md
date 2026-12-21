# Junior's Locks v0.21.22: the finished-game board grades Our pick

Date: 2026-12-20.

## What changed
- **Finished games are graded on Our pick**, the same blended prediction shown in the "Our pick" box. The team model's own calls are no longer graded.
  - **Moneyline:** the side our pick gives the higher win chance.
  - **Spread and total:** the side our number leans to against the market line and total.
  - **No call** when our number equals the line. This happens when the blend gives the model no weight there: the NFL margin, and all NBA numbers, follow the market.
- Each game saves a `pick` (home win chance, margin and total) in model/game_results.json.
  - Games saved before this change have no `pick`, so theirs is rebuilt from the market prices saved before kickoff, which is what the blend followed.
  - Pending games saved before this change take their pick from the same pregame file.
- results.js grades the same way (predictions(), grade(), ourPick() and blend() match the Python code), and its labels say "Our pick".

## Why
Walk-forward over 1,038 NFL games (2023–2026), against closing lines, the raw team model called spreads right 49% of the time and totals 52.5%, which is coin-flip territory. Grading three of those calls per game turned one day of correlated results into 8–18.

On the live archive, our pick's moneyline is 44–25 (64%), with 1 push.

## Verification
- `python -m pytest tests`: all pass. The Python and JS grading match on 125 cases.
- Ran against today's published data files, offline: the archive validates, and no graded final or price changed.
