# v0.21.37: Today's parlay comes from any of today's games

- **The Today page shows the best parlay from all of today's games,** from one sport or several. It no longer has to mix two sports.
- **The usual standard is the same as before:** every leg is our own pick to win, at or above that sport's Take it cutoff, and the parlay pays about 2x. The most likely set to hit wins.
- **On weaker days it still shows the best one available,** marked as below our usual standard, with the reason, its chance and its payout.
- **Past games since August 2025:**

| Kind of day | Parlays | Hit | The prices expected |
|---|---|---|---|
| Usual standard | 85 | 48 (56%) | 53% |
| Strong picks, but the payout isn't about 2x | 11 | 7 (64%) | 55% |
| A leg under its cutoff | 16 | 8 (50%) | 49% |
| Best of a thin day | 18 | 3 (17%) | 44% |

- The usual parlays were about break-even after fees. The page says to skip the thin-day ones.
- **It stays for the day once picked.** Only a below-standard parlay can give way to a usual one, and only before its first game starts. The Pick tracker then records both.
- A day with fewer than two usable games still has no parlay, and the page says so.

Files: `model/mixed_parlay.py`, `model/mixed_picks_results.json`, `today.js`, `today.html`, `today.css`, `tracker.js`, `units.js`, tests, all pages (version stamps 0.21.37).
