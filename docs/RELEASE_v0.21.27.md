# v0.21.27 — Picks that match everywhere

- **Game cards (NFL, NBA, college football):** before kickoff the card shows the exact spread and total it will be graded on, e.g. "KC to win · 83% chance" with "NE +10.5" and "Over 36.5". Before, the card could show KC −10.5 and then grade NE +10.5. The NBA "Our picks" table shows the same sides. How games are graded has not changed. If the picks file has moved on to the next day, the card keeps showing the saved pick. A game with no saved line yet still shows our own numbers.
- **CDL:** the "Our picks" table shows the same pick as the match card (the winner). It still lists only picks from −150 to +150; the other matches have their pick on their card.
- **NFL Best plays:** only bets with an edge left after Kalshi's fee, one per player or game market. A player already shown that day keeps the first bet, so the Pick tracker can't count several lines on one player. Some days will have no best plays. Picks already in the tracker are unchanged.
- **Tests:** `tests/test_graded_lines.js` is new. The soccer lines test no longer fails while a match is being played.

Files: `results.js`, `prediction.js`, `slate.js`, `kalshi_sport.js`, `cdl.js`, `model/daily_picks.py`, tests, version stamps 0.21.27.
