# v0.21.32: One main pick per game, and take it or skip it

- **One main pick per game, priced from −150 to +150.** It is our pick to win when Kalshi sells that for 40¢ to 60¢. When the winner costs more than −150, it is the same team on the Kalshi spread closest to −150 without going past it (Washington −7.5 instead of Washington at −287).
- **The main pick is saved before kickoff and graded.** The first one found stays until the game starts, at the price it had then. If its price later moves past −150, the card says Skip it.
- **Take it or Skip it, with a confidence meter,** on every NFL, NBA, college football, CDL, La Liga and Premier League card. The confidence is our own model's chance for that exact bet, so for a spread it is the chance to cover. Kalshi's price is not in it.
- **Take it needs 60% from our own data,** which is what a −150 bet needs to break even, and a sport only says Take it once its past Takes at these prices hit 60% over at least 100 picks:

| Sport | Past picks at 60% or higher | Below 60% | Says Take it |
|---|---|---|---|
| NFL | 294 of 476 hit (62%) | 494 of 830 (60%) | Yes |
| College football | 175 of 282 (62%) | 387 of 680 (57%) | Yes |
| NBA | 114 of 217 (53%) | 111 of 196 (57%) | Not yet |
| CDL | 8 of 16 | 25 of 38 | Not yet |
| Soccer | no past prices to test | | Not yet |

- **The Today page shows the same main pick and meter on every game.** A game with nothing from −150 to +150 says why instead. After the start it shows the saved pick, its price and the result, and the day's tally counts these picks.
- These prices average about −140, so 62% is close to break-even after fees. It is not a proven profit.
- The old spread prices were worked out from each game's own market, because Kalshi's past spread ladders were not saved.
- CDL has no spread for sale on Kalshi, so a big CDL favorite has no main pick.
- NFL and NBA games more than a few days out have no Kalshi price in our files yet. Those cards show our pick to win and say so.
- Soccer: when the club we pick costs more than −150, the Pick tracker now records that club to win by 2 or more, the same bet as the card.
- This version also joins v0.21.30 (one bet per market, Today page) and v0.21.31 (live scores).

Files: `model/game_results.py`, `model/kalshi.py`, `model/daily_picks.py`, `model/nba_picks.py`, `model/cfb_picks.py`, `model/tracker.py`, `model/confidence.py`, `model/confidence.json`, `confidence.js`, `prediction.js`, `results.js`, `slate.js`, `soccer.js`, `cdl.js`, `cdl_pick.js`, `kalshi_sport.js`, `today.html`, `today.js`, `today.css`, `theme.css`, tests, all pages (version stamps 0.21.32).
