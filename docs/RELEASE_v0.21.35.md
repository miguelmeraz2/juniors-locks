# Junior's Locks v0.21.35: NBA player props in the Bet Builder

Date: 2026-12-23.

## Why "Player props only" didn't work for NBA
The NBA picks script only downloaded Kalshi's game markets (winner, spread, total), so the NBA picks file had no player props at all. Choosing "Player props only" in the Bet Builder always came back empty.

## What changed
- **NBA player props.** model/nba_picks.py now also downloads Kalshi's NBA player props: points, rebounds, assists, threes and points + rebounds + assists. On the Dec 23 slate that was about 3,000 contracts across 15 games.
  - The props go only into `parlay_pool`, which is what the Bet Builder reads. They stay out of picks, leans, best plays and the parlay of the day.
  - No NBA prop model has been tested against Kalshi, so each prop's chance is Kalshi's own mid price. No edge is claimed.
  - Labels read like "Cooper Flagg: 20+ points" and "Walker Kessler: under 10 rebounds". The player's team comes from the ticker.
- **The leg pool now has underdog legs.** When a leg's chance is just Kalshi's price (NBA game lines and NBA props), the pool keeps both sides of each contract. The old rule kept only the side with the most chance per cent of price, and that is always the favourite, so the pool had almost no legs under 50¢. NFL and college football legs, which carry a model view, are unchanged. Player props and game bets also get separate price bands per game.
- One leg per game still applies, so the chance shown for a parlay is the legs' chances multiplied together. On a normal NBA night (10+ games) that allows up to 5 player legs.

## Verification
- `python -m pytest tests`: 208 passed. New tests: tests/test_nba_picks.py (props reach the pool only, labels, teams) and tests/test_parlay_pool.py (both sides kept for market-only legs).
- I downloaded the live Kalshi NBA props for Dec 23 and built the pool: 494 prop legs across 15 games, spread over every price band from 12¢ to 90¢. Some results with player props only:
  - +200, 1 leg: +208 (Walker Kessler under 10 rebounds)
  - +300, 2 legs: +301
  - +600, 3 legs: +602
  - +1000, 4 legs: +1003
  - −150, 2 legs: −150
- In headless Chrome, nba_kalshi.html with that pool returned +301 for +300 with 3 player legs, with no script errors.
- The full picks build wasn't run in the cloud, because it needs the NBA game logs. The next site refresh will build it.
