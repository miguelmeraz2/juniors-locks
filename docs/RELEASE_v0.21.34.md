# v0.21.34: Better NFL rushing and passing yards

- **New projections for the coming week's rushing and passing yards.** They use recent carries and snaps, who is on the active roster, the depth chart, the injury report, the opponent, and the game's spread and total. Before, they used only a player's recent yardage.
- **Tested on 13,521 settled Kalshi markets** from 2025 (weeks 6-18) and 2026 (weeks 6-15), predicting each week from earlier games only. Error score (log loss, lower is better): old model 0.557, new model 0.532, Kalshi 0.518. It beat the old model in both seasons.
- **It still does not beat Kalshi,** so picks keep the same mix: 90% Kalshi's price, 10% our model. Don't expect more or better bets from this.
- **The Player projections page** lists each player's opponent and sorts the week's projections from highest to lowest.
- **Updates once a day** with the full refresh. If its data can't be downloaded, or it is for a different week, picks use the older estimate.
- **Not included:** game-day inactives, which the free data feed only has after the game. The picks still leave out props with injury or role flags.
- Receiving yards and receptions are unchanged.

Files: `model/nfl_yards.py`, `model/nfl_yards_results.json`, `model/daily_picks.py`, `model/nfl_player_forecast.py`, `model/refresh_all.py`, `player_forecast.html`, `player_forecast.js`, `shell.js`, tests, all pages (version stamps 0.21.34).
