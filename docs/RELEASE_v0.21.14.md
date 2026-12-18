# Junior's Locks v0.21.14: model picks on top for every sport

Date: 2026-12-18.

## What changed
- **Games & picks (NFL, NBA, college football):** Model picks now come first, with the parlay card right below it. This is the same order on every sport tab.
- **NBA → Kalshi picks & parlay:** opens with the NFL-style **Best plays today** box. It lists the model's top leans priced 35–60¢, one per game, each with its stake and an Open link. The bankroll line and the parlay come next.
  - "Every game" is now one tidy row per game, like the NFL page. Tap a row to see the model vs Kalshi breakdown and its confidence tier. This replaces the cramped grid of cards.
- **College football → Kalshi picks & parlay:** opens with the same **Best plays today** box. It shows the highest edges after Kalshi's fee with clean data, one per game, each with its stake and an Open link. The bankroll line sits under it.
- Page versions were bumped to 0.21.14 so phones don't show cached scripts.

## Verification (2026-12-18)
- `python -m pytest tests`: 125 passed. Node tests (test_evaluation.js, test_references.js) passed.
- The site was served with `serve.command`, using live data copied from the published site. These pages were loaded in headless Chrome: index.html, slate.html (NFL, NBA, NCAAF), kalshi_picks.html, nba_kalshi.html, cfb_picks.html, tracker.html, cdl.html and performance.html. Light, dark and phone width were checked.
  - There were no script errors. The only failed requests were to ESPN, which this sandbox blocks, and cdl_results.json, which wasn't copied into the test folder.
- Today's live NBA file was built before picks files had the `leans` list, so the NBA Best plays box says "Nothing is priced 35–60¢" until the next refresh. The box was also checked with a test file that has leans: 3 plays rendered with stakes and Open links.
