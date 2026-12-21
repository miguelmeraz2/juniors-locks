# v0.21.25 — Units tracker on Model performance

**Where:** Model performance → Performance, new "Units tracker" panel at the top of the page.

- Shows how many units the site's picks are up or down for **7 days, 2 weeks, 30 days, or everything recorded**.
- Pick a sport: **All sports, NFL, NBA, College football, CDL** (any sport the Pick tracker has picks for). It starts on the page's own sport picker and follows it.
- Big number: units up or down, plus record, return per unit (ROI) and how many picks are graded or still open.
- Split into single picks (model picks and best plays, a pick in both lists counts once) and parlays (each card once a day, same rule as the Pick tracker since v0.21.21).
- A bar chart of units per day (blue up, red down) and a table comparing every sport for the same span.
- The chosen time span is remembered in the browser.

**How it's counted:** 1 unit = $1 on every pick, the same flat stake the Pick tracker uses. Profit is after Kalshi's fee and graded by Kalshi's own settlement. Spans count game days in Pacific time ending on the day of the last tracker refresh.

**Data:** `model/tracker.py` now writes a `units` block into `model/tracker_results.json`. Until the tracker refreshes once (`bash refresh_tracker.command`, or any picks refresh), the panel says so instead of showing numbers.

Files: `model/tracker.py`, `units.js` (new), `performance.html`, `tests/test_tracker_units.py` (new), version stamps 0.21.25.
