# Junior's Locks v0.21.7: NFL game day, with Best plays, Parlay of the day and Kalshi prices

Date: 2026-12-13. Built on v0.21.6, so it also includes v0.21.5 (one home page with sport tabs) and v0.21.6 (light/dark mode on every page, and CDL logos). No existing model changed.

## Install from v21.4 (one command per box; paste each into the same Terminal window and wait for it to finish)

First, stop the old server: click its Terminal window and press Control-C.

```
cd ~/Downloads
```
```
unzip -o juniors-locks-v0.21.7.zip -d juniors-locks-v0.21.7
```
This finds your v21.4 folder. It should print a path that ends in edge-analytics:
```
OLD="$(dirname "$(find "$HOME/Desktop/website scripts/v21.4" -maxdepth 3 -name serve.command | head -1)")"; echo "$OLD"
```
```
NEW="$HOME/Downloads/juniors-locks-v0.21.7/edge-analytics"
```
```
cp -R "$OLD/model/cache" "$NEW/model/"
```
`-n` keeps the newer NFL files bundled in this zip and brings over everything else, including your forecast archive and CDL/NBA results:
```
cp -n "$OLD"/model/*.json "$NEW/model/"
```
```
cp "$OLD/model/context_records.csv" "$NEW/model/"
```
```
cp -R "$OLD/.venv" "$NEW/"
```
```
cd "$NEW"
```
Game-day refresh (2 to 5 minutes): the NFL model, player projections, injuries, and Kalshi prices.
```
bash refresh_morning.command
```
```
bash serve.command
```
Open http://127.0.0.1:8765 and press Command-Shift-R once. The NFL tab opens on Best plays today.

About an hour before the first kickoff (10 AM PT), refresh again so prices and injury news are current. Open a second Terminal tab (Command-T), leave the server running in the first one, and run these two:
```
cd ~/Downloads/juniors-locks-v0.21.7/edge-analytics
```
```
bash refresh_morning.command
```
Then reload the page. Optional, in the same tab: this adds the CDL team logos from v0.21.6.
```
bash refresh_cdl_logos.command
```

## What's new in v0.21.7

- **Best plays today** at the top of the NFL tab: the 5 highest-edge single picks, one per player or game market, each with a Kalshi link.
- **Every game: model outlook and analytics.** A row for each game shows the favourite and its win chance, the total, the best Kalshi side or total, and any flags. Open a game to see:
  - the outlook in plain words
  - the best Kalshi side or total
  - the top 3 props
  - model vs market, efficiency, recent form, QBs, weather, and the injury report
- **`refresh_morning.command`**: one command for game day (the same as `bash refresh_all.command --sport nfl`).
- **Bundled data**: the NFL model, player history, projections and the Kalshi picks built at 07:37 UTC Dec 13, so the site isn't empty before the refresh. The banner shows how old the prices are, and turns yellow once they're more than 6 hours old.

## Picks and parlay (details)

- **Parlay of the day** on the NFL tab. Up to 5 legs with the highest model chance of hitting, each with an edge of at least −2¢ after Kalshi's fee, priced 5–92¢, with 50+ contracts open, no data flags, and at most one leg per game (same-game correlation is not modelled). The tab shows the combined model chance, Kalshi's combined chance, the payout (about 1 ÷ the product of the prices) and the expected return. It says plainly how often the parlay loses.
- **Bigger-payout version**: the same rules, with every leg priced 55–80¢.
- **Top single picks**, ranked by edge = model chance − (Kalshi price + taker fee). Only legs priced 15–85¢ with 300+ contracts open are listed. Each pick shows its inputs: projection, season average, last 5 games, sample size and injury status for props; the line, model value, similar past games and model weight for sides and totals.
- **Game analytics** for every game: model vs line, Kalshi's win price vs what the sportsbook line implies, efficiency (EPA, success rate, games in the sample), the last 3 results and QBs, roof and weather, and Out/Doubtful/Questionable players. Any flags are listed too.
- **Backtest panel**: per season, how far off the line, the model and the blend were, the fitted weight, and how often the model's lean covered.
- **Kalshi links**: each leg opens its Kalshi game page. There are also "Open all legs" and "Copy parlay" buttons. Kalshi has no public link that pre-fills a combo, and nothing is ordered through the API.
- **Slate Edge column** (NFL): shows the best Kalshi side or total for each game. "None" means nothing clears the price. "Flagged" means the game has a data problem.
- **CDL**: Kalshi's price is shown next to the model, labelled "Not an edge". In the project's CDL backtest, Kalshi was more accurate (log loss 0.545 vs 0.608 over 277 matches), and betting the model's edges lost money. CDL never enters picks or the parlay.
- `refresh_picks.command` (Kalshi prices and picks only, about 30 seconds), plus a `picks-daily` job in `refresh_all.command` (it also runs with `--sport nfl` and `--sport cdl`, and in the daily 7 AM schedule).

## How the probabilities are made

| Market | Probability | Evidence |
|---|---|---|
| NFL spread / moneyline | Sportsbook consensus line (nflverse) moved toward the v0.5 team model by weight w, then the outcomes of past games with a similar line (2006 on, ±1 point, wider only if needed; a tie counts half for moneylines, as Kalshi settles it) | w fitted on 1,281 season-forward games from 2022–2026. The model never beat the closing line on margin, so w = 0. |
| NFL total | Same, with w ≈ 0.11, using past totals near the line | The blend beat the line in 2023–2025, not in 2026 |
| NFL props (pass/rush/rec yards, receptions) | Player Ridge projection with season-forward errors from similar projections (8,603 per stat), blended 30% model / 70% Kalshi | No historical prop prices exist, so the 30% weight is an assumption |
| CDL match | Not priced. Kalshi is shown next to the model only. | Kalshi beat the model |

Kalshi taker fee: round_up(0.07 × contracts × P × (1−P)). The per-series multiplier is read from Kalshi (1 for every series used). The fee shown is per contract for a 10-contract order.

## What is left out automatically

- QB change: the listed starter differs from last game's QB (the team model is team-level).
- Kalshi's win price more than 7 points away from what the sportsbook line implies (one of them has news).
- Fewer than 300 past games with a similar line.
- Fewer than 4 games of efficiency data.
- Props where the model and Kalshi are more than 20 points apart (likely news the model can't see).
- Props for players listed Out, Doubtful or Questionable.
- Props where a teammate at the same position is Out or Doubtful (role change).
- Unstable roles: 2 or more of the last 5 games far below the season average.
- A team mismatch between nflverse and Kalshi, or no game recorded in the last 2 weeks.
- Books with fewer than 50 contracts open.
- Games that have already started.

## Sunday Dec 13 result (Kalshi prices at 07:37 UTC, bundled)

- 4,128 Kalshi markets checked for the day.
- Parlay of the day: under 70.5 total points (BUF @ GB), under 68.5 (KC @ CIN), Bryce Young under 20 rushing yards, Amon-Ra St. Brown under 150 receiving yards, over 26.5 total points (DEN @ NYJ). The model gives it 68.7% against Kalshi's 64.1%, paying about 1.52x.
- Bigger-payout version: Restrepo under 60 receiving yards, Ty Johnson under 10 rushing yards, Higbee under 5 receptions, Josh Downs under 80 receiving yards, Brissett under 15 rushing yards. The model gives it 36.4% against Kalshi's 31.4%, paying about 3.09x.
- ATL @ CLE is flagged: Andy Dalton is listed at QB.

## Verification

- `python -m pytest tests`: 25 passed. That's the 18 from v0.21.6 plus 7 in `tests/test_daily_picks.py`, covering:
  - the fee formula
  - ticker parsing and team splitting (including a NYG player whose name starts with S)
  - edge arithmetic, sorting and one side per contract
  - leaving out thin books
  - cover probabilities falling as the line rises
  - QB-change flags removing legs
  - CDL comparison only
- `refresh_morning.command` was run live from the sandbox (nflverse and Kalshi are reachable here). All 4 jobs completed: NFL team, players, projections and picks.
- The site was served with `serve.command` (no-cache server from v0.21.6) and checked in headless Chrome, light and dark: `slate.html?sport=NFL`, `index.html#/nfl`, `slate.html?sport=NBA` and `cdl.html`.
  - There were no script errors.
  - The only console errors were ESPN (blocked in the sandbox) and 404s for `nba_results.json` and `cdl_results.json`, which aren't in the sandbox.
  - Best plays (5), 5 parlay legs, 69 Kalshi links and 13 game panels rendered.
  - "Copy parlay" put the five legs and links on the clipboard.
- Not verified: Kalshi page links (kalshi.com is blocked in the sandbox; the link format matches Kalshi's public pages), the slate Edge column with live ESPN games, and CDL prices on `cdl.html` (needs your `cdl_results.json`).
