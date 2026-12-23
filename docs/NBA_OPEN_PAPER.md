# NBA opening prices: rules fixed Dec 23, 2026, before any game in it was played

No real money is placed. The question is whether our NBA model gets a better price than the market settles on, if it picks when Kalshi first opens a game (about 4 days ahead).

## Why this one case
On past games, betting our gaps lost money at Kalshi's prices from 72 hours before tip-off onwards. At 84 hours it paid 1.3¢ less than the price 1 hour before tip-off, after the fee (154 picks, range 0.0 to +2.5¢). Applying the exact rule below to those same past games gives a smaller number: +0.7¢ on 179 picks (range -0.6 to +1.9¢), and those bets lost 8%. So this is a lead, not an edge.

## Rules
- **One look per game:** the first refresh that finds both teams' markets with a bid and an ask 10¢ apart or less, at least 84 hours before tip-off. The game is never looked at again.
- **Pick:** the side where our chance beats the ask plus Kalshi's fee by more than 3¢. Otherwise the game is logged with no pick.
- **Our chance:** the site's NBA score model on games finished by then. No injuries.
- **Later price:** the middle of Kalshi's bid and ask 1 hour before tip-off. Gain = later price minus cost.
- **Judged once,** on the first 150 picks with a later price. It passes only if the average gain is above zero. Before that it is not a reason to bet.
- **Contracts for sale** at the ask are recorded with each pick, because very few are offered this early.

## Running it
The `nba-open-picks` job runs with every refresh, quick and full. It writes `model/nba_open_results.json`, shown on the Pick tracker page. The refresh refuses a run that drops or edits a look.
