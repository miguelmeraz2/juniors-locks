# CDL paper trade: rules frozen 13 Dec 2026, before any forward match

No real money is placed. The point is to see whether the model has an edge over Kalshi on matches it has never seen. These rules don't change after the freeze date. A new idea gets its own entry with its own start date.

## What's scored
- Every CDL match that has a settled Kalshi `KXCODGAME` market and starts on or after **2026-12-13 08:00 UTC** (00:00 PT). Esports World Cup markets are excluded.
- **Price:** Kalshi's bid/ask midpoint from the last 1-minute candle at least 5 minutes before the earlier of the Kalshi and Liquipedia start times. The quote must be at most 2 hours old with a spread of at most 10¢.
- **Bet cost:** the best ask for that side (or 1 − the other side's bid), plus Kalshi's taker fee of 0.07·p·(1−p). Each bet is $1 flat.
- **Matches are dropped** when there's no usable quote, when a same-day rematch can't be told apart, or when Kalshi and Liquipedia disagree on the winner. Every dropped match is listed in the ledger.

## Frozen models
| Name | Settings |
|---|---|
| v0.21.4 | Mode Elo + margin, k=12, km=8, regress=0.5, scale=0.7, margin=1 |
| early-boost | Mode Elo, k=12, km=4, regress=0.25, scale=0.55, K×2 for each team's first 5 matches of a season |

## Strategies
- **S1:** v0.21.4. Bet whenever the model's probability minus cost is above 0.
- **S2:** early-boost. Bet whenever the model's probability minus cost is above 0.03.

## Pass mark, checked after at least 50 scored matches
- A model's log loss beats Kalshi's on the forward matches.
- A strategy's ROI is positive and its bootstrap 95% CI excludes 0.

Until both hold, the model is information, not a betting signal.

## Hypothesis dropped before the freeze
The backtest's "high-volume markets +26% ROI" slice was measured using **final** volume. Final volume includes in-play trading, so it wasn't known before the match. With volume measured only up to the cutoff, the same rule lost 31% across 125 bets. It is not included.

## Running it (added 18 Dec 2026, rules unchanged)
The daily full refresh runs `model/cdl_paper_trade.py` as the `cdl-paper` job right after `cdl-team`. It writes `model/cdl_paper_results.json`, which the CDL page shows under **Kalshi test**. Scored matches are append-only: the refresh refuses a run that drops or edits one.
