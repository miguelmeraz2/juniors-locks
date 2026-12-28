# v0.21.54: Parlay of the day is back on top

- **Why it went missing:** the parlays were still made every half hour, but the Dec 24 redesign (v0.21.43) moved them below everything else. On Today it sat under Player Props in the Bet Builder section, and on the NFL, NBA and NCAAF pages under the last game.
- **Now it is the first thing on every section:** Today, NFL, NBA, NCAAF, CDL, EPL and La Liga, and on the "Kalshi picks & parlay" tabs. One card, the same look everywhere (`parlay_card.js`).
- **Best Picks stays on Today** under its own heading, right below the parlay, also on days without one.
- **Today mixes any sport. Each section uses only its own sport's bets:** winners, spreads, totals and player props.
- **It pays about 2x, with as many legs as it takes.** The old limits were 4 or 5 legs. From the sets that pay 1.98x to 2.27x it takes the one most likely to hit, one leg per game (`model/parlay.py`). On days with a single NFL or NBA game the legs share that game, and the card says so.
- **Today's parlay of our own picks to win can pay 1.85x to 2.27x,** the range it was tested at. On past games since August 2025:

| Range | Parlays | Hit | The prices expected | Units after fees |
|---|---|---|---|---|
| 1.85x to 2.27x (used) | 85 | 48 (56%) | 53% | -0.4 |
| 1.98x to 2.27x | 84 | 39 (46%) | 50% | -11.6 |

- **More legs did not help on past games:** up to nine legs gave the same 48 of 85 as up to four.
- **Weak days on Today:** when our picks to win can't pay about 2x, it uses other bets from any sport, and says it is below our usual standard. That step is not tested. It replaces one that hit 3 of 18 and often paid far from 2x.
- **New: EPL and La Liga parlays,** from the next match day's Kalshi prices. The Pick tracker records and grades them.
- **CDL** has a card that says why it is empty. Its parlay starts once Kalshi prices at least two matches on a day (the season opens Jan 15). It takes the teams Kalshi favours, because Kalshi beat our CDL model.
- **Every card shows Lean or Pass.** Most sport parlays are a Pass: after fees they cost more than their chance is worth.

Files: `model/parlay.py`, `model/mixed_parlay.py`, `model/daily_picks.py`, `model/nba_picks.py`, `model/cfb_picks.py`, `model/recommend.py`, `model/tracker.py`, `model/refresh_all.py`, `parlay_card.js`, `daily_picks.*`, `kalshi_sport.js`, `cfb_picks.*`, `soccer.js`, `cdl.*`, `today.*`, `slate.html`, `epl.html`, `laliga.html`, `kalshi_picks.html`, `nba_kalshi.html`, `theme.css`, tests, all pages (version stamps 0.21.54).
