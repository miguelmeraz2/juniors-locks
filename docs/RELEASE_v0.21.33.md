# v0.21.33: Mixed parlay of the day

- **The Today page has one parlay across sports,** for example an NBA and a college football pick together. It appears only on days when a set of today's games meets every rule below. On other days one line says there isn't one.
- **The rule:** each leg is our own pick to win, with our own data at or above that sport's Take it cutoff for a pick to win (NFL and college football 70%, NBA 65%). There are 2 to 4 legs from at least two sports, and together they cost 44¢ to 54¢, so the parlay pays about 2x. Of the sets that fit, it takes the one most likely to hit.
- **How that rule did on past games since August 2025:** 35 parlays, 19 hit (54%). The prices expected 53%. After fees that is about break-even, not a profit. Legs below the cutoffs did much worse (13 of 37).
- **It stays the same all day,** at the price it had when it was picked. The page says what it pays now if the price has moved, and says so if our pick on a leg has changed since.
- **It is graded:** legs get a check or a cross on the Today page when their games end, and the Pick tracker records one mixed parlay per day under "Mixed parlay".
- CDL and soccer are left out because they were not in the test.

Files: `model/mixed_parlay.py`, `model/mixed_picks_results.json`, `model/refresh_all.py`, `today.html`, `today.js`, `today.css`, `tracker.js`, `units.js`, tests, all pages (version stamps 0.21.33).
