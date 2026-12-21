# Junior's Locks v0.21.20: Bet Builder (single bets and typed odds)

Date: 2026-12-21.

## What changed
- **Parlay builder is now the Bet Builder** on every sport: NFL, NBA and college football (on the Kalshi picks & parlay tab, under Best plays today), plus CDL, La Liga and Premier League (on their own tab).
- **Type the odds you want.** The payout dropdown has been replaced by a box. It accepts American odds from −1000 to +1000, such as +200, 200, −150 or "even". Anything else gets a plain message, for example "Odds go up to +1000 and down to −1000."
- **1 to 5 legs.** 1 leg means a single bet: the most likely single bet that pays at least the odds you typed. Negative odds work too. For example, −200 with 2 legs finds two favourites that together pay about −200.
- **Results stay close to what you asked for.** The result's profit stays within 1.4x of the profit you asked for. For example, +200 returns at most +280, and −200 returns at most −143. If nothing is that close, the builder shows the closest it can find and says so.

## Verification (2026-12-21)
- `python -m pytest tests`: 148 passed. tests/test_parlay_builder.js now checks the search against brute force on 120 random slates, covering odds from −1000 to +1000 and 1 to 5 legs. It also tests reading typed odds and single bets.
- Served with `serve.command`, using the newest data files from the site-data branch. In headless Chrome, every builder page tried +200 with 1 leg, −150 with 2 legs, +600 with 3 legs, 1500 (rejected) and −1000 with 1 leg. Phone width and dark mode were checked too, with no script errors.
  - The NFL page found only 1 game still open (the Sunday night game), so the 2-leg and 3-leg tries there said so instead of building.
