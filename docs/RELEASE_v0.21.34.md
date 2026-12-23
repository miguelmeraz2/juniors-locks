# v0.21.34: Paper test of NBA opening prices

- **The Pick tracker has a new section, "NBA opening prices (paper test)".** When Kalshi first opens an NBA game, about 4 days early, the site logs our chance against that price. No money is bet, and these picks don't count in the site's record.
- **Each pick is compared with Kalshi's price 1 hour before tip-off,** after the fee. The test is decided after 150 picks. The rules are fixed in `docs/NBA_OPEN_PAPER.md`.
- **It also logs how many contracts were for sale,** since early markets are thin.
- No pick, percentage or Take it call on the site changes.

Files: `model/nba_open_paper.py`, `model/nba_open_results.json`, `model/refresh_all.py`, `tracker.js`, `docs/NBA_OPEN_PAPER.md`, tests, all pages (version stamps 0.21.34).
