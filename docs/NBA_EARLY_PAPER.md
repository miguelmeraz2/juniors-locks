# NBA player bets 8 hours early: rules fixed Dec 24, 2026, before any game in it was played

No real money is placed. The question is whether our NBA player model can beat Kalshi's price if it bets 8 hours before tip-off.

## Why this one case
On past games the model lost to Kalshi's last price before tip-off. At 8 hours before, using only the injury report out at that time, bets with a 3¢ edge returned +4.7% last season and +1.1% this season (+2.4% together, range +0.3% to +4.5%). It was one of five times checked, so it could be luck. Prices did move toward our side afterward, but by less than the bets cost.

## Rules
- **One look per game:** the first refresh 8 to 6 hours before tip-off, once both teams are on the NBA's official injury report. The game is never looked at again. Games too early in the day for a refresh in that window are skipped.
- **One line per player and stat** (points, rebounds, assists, threes, points + rebounds + assists): the line nearest his recent average, with a bid and an ask 10¢ apart or less.
- **Pick:** the side where our chance beats the ask plus Kalshi's fee by 3¢ or more.
- **Our chance:** the next-game model (`model/nba_next_forecast.py`), from finished games and that injury report. The model was improved in v0.21.50, before the first game was looked at.
- **Grading:** what Kalshi pays, including players who end up not playing. The past-games test left those out, so this is slightly stricter.
- **Judged once,** on the first 600 games. It passes only if the return after fees is above zero and so is the low end of its 95% range, resampled by game. Before that it is not a reason to bet.

## Running it
The `nba-early-picks` job runs with every refresh, quick and full, after `nba-lineup-projections`. It writes `model/nba_early_results.json`, shown on the Pick tracker page. The refresh refuses a run that drops or edits a look.
