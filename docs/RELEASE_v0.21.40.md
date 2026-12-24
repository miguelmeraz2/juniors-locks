# v0.21.40: Better NFL receiving yards and receptions

- **New projections for the coming week's receiving yards and receptions.** They use recent targets and snaps, who is on the active roster and how targets split among them, the starting quarterback's form, the defence's record against that position, the injury report, and the game's spread and total. Before, they used only a player's recent box scores, with all positions pooled.
- **By position.** Wide receivers have their own receiving-yards model. Tight ends and running backs share one that knows the position, because fully separate models were no more accurate. Tight end receptions keep the older model: the new one was not clearly better.
- **Tested on 2026 weeks 1-15, which played no part in building it.** Average miss on the same 2,214 player games: receiving yards 16.7 (old model 17.4, last five games 17.7), receptions 1.20 (old 1.26, last five 1.27).
- **It still does not beat Kalshi's price,** so picks keep the same mix: 90% Kalshi, 10% our model. Don't expect more or better bets from this.
- **The Player projections page** shows each player's position, which week is projected, and which week the data runs through.
- **Rushing and passing are unchanged.** Splitting running backs from quarterbacks, and adding pressure, blitz, sack and EPA data, made no reliable difference.

Files: `model/nfl_receiving.py` (new), `model/nfl_yards.py`, `model/nfl_player_forecast.py`, `player_forecast.html`, `player_forecast.js`, tests.
