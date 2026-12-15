# Junior's Locks v0.21.11: the NFL parlay aims for about 2x

Date: 2026-12-14.

## What changed
- **NFL Parlay of the day now targets about 2x** (it pays 1.85x–2.30x on Kalshi's prices). The builder looks at every combination of 2–5 legs and picks the one most likely to hit inside that payout range. Before, it took the single safest leg from each game. On a Monday with one game left, that gave a 1-leg "parlay" paying 1.09x.
- **Same rules for every leg:**
  - no data flags
  - model chance 50% or more
  - model at least Kalshi's price plus fee, minus 2¢
  - priced 5–92¢
  - 50 or more contracts open
- **One leg per game** whenever two or more games are left.
- **When only one game is left** (Monday night), the legs come from that game. Each player appears at most once, with at most one spread, total or winner leg. The card says "Same game", because these legs move together and the combined chance is only a rough estimate. Check Kalshi's own combo price before buying.
- **Bigger-payout version** now aims for about 3x (2.70x–3.60x).
- **No forced parlay.** If no set of legs pays about 2x, the card says so instead of showing a smaller payout.

## Verification
- `python -m pytest tests`: 64 passed. That's 62 earlier tests plus 2 new ones: about 2x with one leg per game, and the same-game case.
- `model/daily_picks.py` ran on live Kalshi prices on Dec 15 at 00:19 UTC. With only PIT @ JAX left, it built 3 legs: Over 22.5, DK Metcalf under 6 receptions and Germie Bernard 2+ receptions. It pays about 1.85x, and the model gives it 54% to hit (Kalshi 53%). No 3x version was possible.
- The site was served with `model/serve_site.py` and checked in headless Chrome, in light and dark mode:
  - `slate.html?sport=NFL`, `kalshi_picks.html` and `index.html#/nfl` showed the new card and the "Same game" note.
  - There were no script errors. The only failures were ESPN requests, which are blocked in the sandbox.
