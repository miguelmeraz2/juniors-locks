# v0.21.30: Take it or skip it

- **Every winner pick now says Take it or Skip it**, with our confidence and a one-line reason. This covers NFL, NBA, college football, CDL, La Liga and Premier League cards, plus the "Our picks" tables on the NBA and CDL tabs. It replaces the old Strong / Lean box.
- **The confidence is our own model's chance for the picked side.** Kalshi's price is not in it. The pick itself is unchanged, so when our own data leans to the other side the card says Skip it and why.
- **Take it starts at the level where our past picks held up** (every level from there up hit at least 2 in 3):

| Sport | Take it from | Past picks at or above it | Below it |
|---|---|---|---|
| NFL | 70% | 328 of 431 hit (76%) | 505 of 875 (58%) |
| NBA | 65% | 1,065 of 1,421 (75%) | 849 of 1,462 (58%) |
| College football | 70% | 415 of 500 (83%) | 262 of 462 (57%) |
| CDL | 70% | 322 of 406 (79%) | 269 of 488 (55%) |
| La Liga + Premier League | 60% | 168 of 223 (75%) | 146 of 252 (58%, picks at 50% to 60%) |

- These are predictions of games the model had not seen. The cutoffs were chosen on the same games, so expect a little less going forward.
- Take it means the pick is likely to hit. It does not mean the price is good: favorites are often priced for it.
- Spreads and totals get no call. Our own data picks those right about 51% of the time.
- Only 18 past bowl games reached the college cutoff (13 hit), so bowl calls rest on little history.

Files: `confidence.js`, `model/confidence.py`, `model/confidence.json`, `prediction.js`, `slate.js`, `cdl.js`, `soccer.js`, `kalshi_sport.js`, `theme.css`, `daily_picks.css`, tests, all pages (version stamps 0.21.30).
