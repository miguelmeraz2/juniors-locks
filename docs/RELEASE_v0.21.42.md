# v0.21.42: Better NBA player projections, and an 8-hour paper test

- **NBA player projections are now for each player's next real game.** They use who is out, how many minutes and shots that frees up, each player's recent role, the opponent, rest and travel. Players listed as out show no projection.
- **They miss by less than the old ones.** Replayed on 1,545 past games in order, with each game's last injury report before tip-off:

| Average miss | Old | New |
|---|---|---|
| Minutes | 4.90 | 4.42 |
| Points | 4.56 | 4.37 |
| Rebounds | 1.87 | 1.82 |
| Assists | 1.33 | 1.30 |
| Threes | 0.89 | 0.87 |
| Points + rebounds + assists | 5.97 | 5.65 |

- **They still don't beat Kalshi.** Bets with a 3¢ edge at tip-off lost about 1% after fees on those games, so the projections don't feed any pick, lean or parlay. The page says so.
- **New paper test on the Pick tracker: NBA player bets 8 hours before tip-off.** On past games those bets made a small profit, which could have been luck. No money is bet and nothing counts in the record. The rules were fixed first, in `docs/NBA_EARLY_PAPER.md`.
- **Injuries come from the NBA's official report,** which updates every 15 minutes, with ESPN's list as the backup.
- Picking another opponent on the player page still works, using the old simpler model.

**Refreshes:** both jobs run with every quick and full refresh. The model retrains once a week in the early-morning refresh (about 6 to 10 minutes). The first refresh after this release also downloads four seasons of box scores.

**On a Mac:** the new model needs `libomp` and the official injury report needs `pdftotext` (Homebrew has both, as `libomp` and `poppler`). Without `pdftotext` the site uses ESPN's list and the paper test skips its look. The hosted site installs it.

Files: `model/nba_next_features.py`, `model/nba_next_forecast.py`, `model/nba_early_paper.py`, `nba_player_model.js`, `player_forecast.*`, `slate.js`, `tracker.js`, `model/refresh_all.py`, `site.yml`, tests, docs.
