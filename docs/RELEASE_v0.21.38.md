# v0.21.38: Kalshi prices after fees

- **New Kalshi prices tab** for NFL, NBA and college football: moneyline, spread and total for every game in the next 7 days.
- **The odds include Kalshi's fee,** worked out for a 10-contract order. The price and the fee are shown under each one.
- **Near even money filter:** shows only prices from −120 to +120 after the fee.
- **Every market shows its source, when it was checked, and whether you can buy it.** "No seller" means nobody is offering that side. "Few contracts" means fewer than 10 are for sale at that price. Prices over an hour old say so.
- **Game cards:** "Kalshi prices" replaces "Market comparison", which showed ESPN's sportsbook lines.
- Prices refresh with the picks, about every 30 minutes.

Files: `model/kalshi_prices.py`, `model/kalshi_prices_results.json`, `kalshi_prices.html`, `kalshi_prices.js`, `kalshi_prices.css`, `slate.js`, `slate.html`, `shell.js`, `model/refresh_all.py`, `model/cloud.py`, `tests/test_kalshi_prices.py`, all pages (version stamps 0.21.38).

# v0.21.38: One result per game, the same on every page

- **Every game now gets one result: Best Pick, Lean or Pass.** The game cards, Today, the soccer and CDL pages and the three Kalshi pages all show the same one. A Pass says "No qualifying pick" first, with the reason.
- **Why pages disagreed before:** three separate lists each chose their own bets. For Texans at Eagles, 73% was the chance to win, 45% was our own model's chance to win by 5 or more, and "Over 38.5" came from a third list. The card now explains that in one sentence and passes.
- **The rules:**

| Result | When |
|---|---|
| Best Pick | Our own model gives the bet at least 60% and more than its price plus Kalshi's fee, the price is under 3 hours old, nothing needs checking (such as a quarterback who is out), and the sport's past picks under this rule hit 60% or more over at least 100 picks |
| Lean | Our own number beats the price and fee, but one of the other checks is missing |
| Pass | No bet from −150 to +150 is for sale, or our own number doesn't beat the price and fee |

- **Past games under the Best Pick rule:**

| Sport | Picks | Hit | Best Picks allowed |
|---|---|---|---|
| NFL | 479 | 294 (61%) | Yes |
| College football | 282 | 176 (62%) | Yes |
| NBA | 218 | 115 (53%) | No, Lean at most |
| CDL | 17 | 9 (53%) | No, too few |
| Soccer | none | | No, no old prices to test on |

- The prices averaged about 58%, so this is about break-even to a small gain after fees. Some of the old spread prices are worked out, not recorded, so it isn't proof of profit.
- **Player props are Leans at most,** because no prop test has beaten Kalshi's prices.
- **Parlays get a Lean or a Pass too,** and a parlay can't include a leg that bets against our own pick on that game.
- **A result is frozen when the game starts.** Today counts right and wrong for Best Picks and Leans, not for games we passed on.
- The Pick tracker still records its old lists in this version.

Files: `model/recommend.py`, `model/recommendations_results.json`, `recommend.js` (replaces `confidence.js` and `fair_price.js`), `model/confidence.py`, `model/refresh_all.py`, `model/kalshi.py`, the picks files, every page that shows a pick, `.github/workflows/site.yml`, tests, all pages (version stamps 0.21.38).
