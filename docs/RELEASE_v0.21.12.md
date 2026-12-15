# Junior's Locks v0.21.12: finished games show the result and whether the model was right

Date: 2026-12-15.

## What changed
- **Finished games** no longer say "Unavailable". Each card shows the final score, the pregame market line and model line, and the model's three calls with ✓ Hit, ✗ Miss or Push:
  - **Moneyline:** the side the model gives the higher win chance, with Kalshi's price. A call priced worse than −150 is marked "info only".
  - **Spread:** the side the model says covers the market line.
  - **Total:** over or under the market total.
  - Any Kalshi pick the site published for that game (Model picks, Best plays, props included) with its Won or Lost result from the Pick tracker.
- **Games in progress** show the live score and the pregame calls as pending.
- **Upcoming games** show the same winner, spread and total calls under the model outlook, so the outlook covers the point total too.
- **Model picks are capped at −150:** Kalshi price 35–60¢ (about +185 to −150) for NFL, NBA and college football. Before it was 40–60¢.
- **NBA Kalshi line** now shows Kalshi's own strike ("SAS −5.5" for "wins by over 5.5"), not "−6".

## How the record stays honest
- New cloud job `picks-results` (model/game_results.py) saves each game's model prediction and lines into `model/game_results.json`, but only from files generated before kickoff. After kickoff it is frozen, and a graded game can never change.
- Final scores come from ESPN's scoreboard. If ESPN can't be reached, the game stays pending.
- NFL lines are sportsbook lines (nflverse). NBA and college football lines are Kalshi's main spread and total.
- The record starts with Monday Dec 14 (11 NBA games and PIT @ JAX), from the pregame files saved that day.
- Quarter and halftime markets are not included: the models don't project them, so there is no data-backed call to make.
