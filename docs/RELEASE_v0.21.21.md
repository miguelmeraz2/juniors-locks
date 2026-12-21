# Junior's Locks v0.21.21: each parlay card counts once a day

Date: 2026-12-20.

## Why
The site refreshes about every 30 minutes, and each refresh re-picks the parlay cards as Kalshi prices move. The Pick tracker recorded every new version as a separate bet. One slate turned into up to 35 near-identical parlays, so one bad leg showed up as a dozen losses. For example, "Justin Herbert: under 275 passing yards" sank 11 recorded parlays, and on Dec 20 one NFL card showed 0 of 16.

On the live ledger, that made parlays look like **42–80 (−$29.95 at $1)**. Counted once per card per day, they are **12–10 (+$2.79)**, with 2 still open.

## What changed
- **Tracker (model/tracker.py):** every version is still kept in the ledger, and nothing recorded is edited. Only the first version of each card (sport, day, card name) counts in the record, profit, the luck check and the recap. Later versions get `repeat_of`. The first version is chosen by time only, never by result.
- **Tracker page:** re-picks are hidden from "Every pick" by default. A new filter, "Everything, with parlay re-picks", shows them, labelled "(re-pick, not counted)". The banner says how many re-picks there are. The recap notes how many times each card was re-picked.
- Page versions bumped to 0.21.21.

## What the record says about accuracy (Dec 13–20)
- Every distinct leg the site showed (243 graded): 150 won, against 156 expected from Kalshi's own prices (z = −0.9, normal noise). Brier score: ours 0.208, Kalshi 0.208.
- The models are about as accurate as Kalshi, and no better. Bad days come from correlated results. Dec 13 NFL games mostly went over, and Dec 20 games mostly went under.
- NFL team model alone, walk-forward over 2023–2026 (1,038 games against closing lines): totals called right 52.5% of the time and spreads 48.8%. Neither is better than a coin flip, and bigger disagreements with the line didn't do better. Its totals are compressed (spread of 3.3 points against the line's 4.4), so it mostly says "under" on high totals and "over" on low ones.

## Verification
- `python -m pytest tests`: 151 passed, including the new tests/test_tracker_parlay_repicks.py.
- The site was served with `serve.command`, using today's data files from the published site, with the tracker file rebuilt by the new code. tracker.html and index.html#/tracker were loaded in headless Chrome at 1280 and 390 px, light and dark, with no console errors or failed requests. Default list: 148 rows. With re-picks: 263. Parlays filter: 24.
