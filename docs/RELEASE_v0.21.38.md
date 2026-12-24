# v0.21.38: Kalshi prices after fees

- **New Kalshi prices tab** for NFL, NBA and college football: moneyline, spread and total for every game in the next 7 days.
- **The odds include Kalshi's fee,** worked out for a 10-contract order. The price and the fee are shown under each one.
- **Near even money filter:** shows only prices from −120 to +120 after the fee.
- **Every market shows its source, when it was checked, and whether you can buy it.** "No seller" means nobody is offering that side. "Few contracts" means fewer than 10 are for sale at that price. Prices over an hour old say so.
- **Game cards:** "Kalshi prices" replaces "Market comparison", which showed ESPN's sportsbook lines.
- Prices refresh with the picks, about every 30 minutes.

Files: `model/kalshi_prices.py`, `model/kalshi_prices_results.json`, `kalshi_prices.html`, `kalshi_prices.js`, `kalshi_prices.css`, `slate.js`, `slate.html`, `shell.js`, `model/refresh_all.py`, `model/cloud.py`, `tests/test_kalshi_prices.py`, all pages (version stamps 0.21.38).
