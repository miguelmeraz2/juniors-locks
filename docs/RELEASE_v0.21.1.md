# Junior’s Locks v0.21.1: NBA player projections and v0.21 code review

Date: 2026-12-10. This release builds on v0.21. All earlier engines, result files, journals and commands are kept.

## 1. What changed

| Area | Change |
|---|---|
| New engine | `model/nba_player_features.py` and `model/nba_player_forecast.py` produce projections for points, rebounds, assists, PRA, P+R, P+A, R+A, 3PM, steals, blocks and minutes. |
| New output | `model/nba_player_forecast_results.json` (~450 KB). The old player analyzer loaded `nba_players_results.json` (~36 MB). |
| Game slate | NBA **Player analyzer** shows matchup-specific projections (opponent, home/away, rest) for both teams, sorted by projected minutes, with availability flags. NFL/NCAAF analyzers are unchanged. |
| Projections page | `player_forecast.html` now has NBA and NFL tabs. NBA: search, team filter, opponent/venue/rest scenario, sortable columns, 50%/80% ranges, an optional line for P(over), a per-player stat sheet and a validation panel. NFL keeps the v0.21 research view, now labeled as position-pooled. |
| Refresh | `refresh_all.py` adds `nba-player-forecast` and `nfl-player-forecast` jobs, which run after their player-history jobs. Before this, `nfl_player_forecast_results.json` was never refreshed by the coordinator or the scheduler. |
| Commands | `refresh_nba_player_forecast.command` (wrapper). `nfl_player_forecast.py` accepts `--offline` so the coordinator can call it. |
| Code | `slate.js` is now stored readable (formatted) rather than minified. Behaviour is unchanged apart from the NBA analyzer. |
| Polish | Favicon added (removes a 404 on every page load). Header link renamed to “Player projections”. |
| Tests | New `tests/test_nba_player_forecast.py`. `tests/test_cfb_forecast.py` no longer depends on minified formatting. |

## 2. NBA model: method and evidence

**Data.** SportsDataverse NBA player game logs (regular season), 2023-24 through 2026-27 to date. That is 86,916 appearances and 867 players, with data through 2026-12-08.

**Features** use only games on strictly earlier dates:
- last 3/5/10/20 means, an exponentially weighted mean (half-life 8 games, carried across seasons), the season-to-date mean and a 10-game SD;
- per-minute rates (summed counts ÷ summed minutes);
- minutes form and role trend (last 3 minus last 20 minutes);
- games missed since the last appearance (an availability proxy) and a team-change flag;
- rest days and back-to-backs, home/away;
- own and opponent pace, and the opponent's allowance of each stat relative to the league (15-game window).

**Candidates.** Last 5, Last 10, season mean, EWMA, minutes × rate × opponent, Ridge (alpha tuned on the last training season) and gradient boosting (sklearn HistGradientBoosting, a LightGBM-style learner).

**Protocol.** Season-forward walk-forward: train on seasons before Y, test on season Y, for Y = 2024-25, 2025-26 and 2026-27 to date. Every model is scored on the same 59,105 appearances (players with at least 5 prior appearances).

| Stat | Production model | MAE | Last 5 MAE | EWMA MAE | Grad. boost MAE | vs Last 5 |
|---|---|---:|---:|---:|---:|---:|
| Points | Ridge | 4.61 | 4.85 | 4.66 | 4.63 | −4.9% |
| Rebounds | Ridge | 1.90 | 2.01 | 1.92 | 1.91 | −5.1% |
| Assists | Ridge | 1.34 | 1.41 | 1.36 | 1.35 | −5.0% |
| 3PM | EWMA | 0.90 | 0.94 | 0.90 | 0.90 | −4.5% |
| Steals | Ridge | 0.72 | 0.75 | 0.72 | 0.72 | −4.6% |
| Blocks | Minutes × rate × opp. | 0.51 | 0.52 | 0.51 | 0.53 | −2.8% |
| Minutes | Ridge | 4.96 | 5.12 | 5.19 | 4.96 | −3.1% |
| PRA | Sum of components | 6.06 | 6.36 | 6.16 | — | −4.7% |
| P+R / P+A / R+A | Sum of components | 5.56 / 5.08 / 2.62 | 5.84 / 5.33 / 2.76 | 5.64 / 5.15 / 2.66 | — | about −5% |

**What the evidence says.**
- Every production model beats the simple last-five average by about 3–5% MAE in every test season.
- The gain over a good exponentially weighted average is small (about 1%). Most of the predictable signal is recent form and minutes.
- Gradient boosting did not beat Ridge, so it is reported but not used.
- Each production choice was made on the same folds, from three candidates. The reported numbers therefore carry a small selection effect.

**Uncertainty.** The ranges are empirical residual quantiles within 8 bins of projection size, taken from out-of-sample errors. In nested tests (ranges fit on the previous season), they held up as follows:

| Range | Target coverage | Achieved, 2025-26 | Achieved, 2026-27 to date |
|---|---:|---:|---:|
| 80% | 80% | 79.7–80.9% | 79.0–80.3% |
| 50% | 50% | 49–54% | 49–53% |

**Line probabilities.** These are calibrated: predicted and observed frequencies agree within about 2–4 points. However, at a half-point line next to the projection, the Brier score is only slightly better than the base rate. That is expected. It is **not** evidence of an advantage over sportsbook lines; no market lines have been tested.

**Browser math.** The chosen models are linear, so Python exports each player’s fixed part, and the browser adds the game context: opponent factors, venue and rest. The parity tests below confirm the browser matches the fitted model.

## 3. Tests performed

| Test | Type | Result |
|---|---|---|
| `tests/test_nba_player_forecast.py`: build, no-look-ahead (later outcomes changed ×3+11 → earlier features unchanged), export-vs-sklearn parity, Python-vs-Node parity (330 cases) | Synthetic | Pass |
| Export-vs-sklearn and JS parity on the real result file | Real data | Pass (max diff 6e-5 / 7e-15) |
| `refresh_all.py --only nba-team / nba-players / nba-player-forecast / nfl-players / nfl-player-forecast --offline` | Real data (caches downloaded in the dev environment) | All 5 completed and validated |
| `refresh_all.py --audit` | Real data | NBA and NFL player/forecast jobs pass. NFL team and CFB results were not present in the dev environment (not run). |
| Headless Chrome: projections page (table, scenario, line, detail, validation, NFL tab) at 1366 px and 390 px | Browser, real data | Pass, no console errors |
| Headless Chrome: game slate NBA card + Player analyzer | Browser, real model data, **mocked ESPN schedule** (ESPN not reachable from the dev sandbox) | Pass, no console errors |
| `tests/test_evaluation.js`, `tests/test_references.js`, `tests/test_cfb_forecast.py` | Synthetic | Pass |
| NFL team engine (`ensemble.py`), CFB engines, macOS scheduler, live ESPN feed | Not run | **Unverified in this release** (no CFBD key, macOS-only scheduler, ESPN blocked in the sandbox) |

## 4. Known limitations

- Projections are **conditional on the player appearing**. There is no injury feed. “Missed N team games” and “inactive 7d+” are data-derived flags, not injury reports.
- Rosters are each player’s **last recorded team**. A traded player appears with his new team only after his first game for it.
- The slate analyzer shows projections only when the tip-off is 1–7 days after the latest data date. Projections do not include games played after the data cutoff.
- There is no teammate-absence (usage redistribution) adjustment or position-specific defense. NBA logs carry no position.
- Player projections are not yet archived in the forecast journal. Prospective player tracking is planned for v0.21.6.
- The per-minute EWMA for blocks and steals can be noisy for low-minute players. The ranges reflect this.

## 5. Code review of v0.21 (findings)

### Working correctly
- Team-model features are computed strictly from earlier game dates in all three sports. Elo and rolling windows update after each date. I found no target leakage in `nfl.py`, `nba_research.py` or `cfb_research.py`.
- Refresh staging, validation before publishing, atomic writes and private logs (`refresh_all.py`) are sound.
- Browser-side forecast guards are sound: pregame only, the model must be generated before kick-off, and data must pre-date the game. The local journal never overwrites the first capture.
- Output uses `textContent`; the only `innerHTML` is in the legacy `research.html`, which escapes provider strings.
- The CFBD key is stored outside the web root with 600 permissions. The server binds to localhost only.

### Bugs and weaknesses (prioritized)
1. **NFL player test pools positions (statistical, high).** `nfl_player_forecast.py` scores passing yards over every offensive player (8,583 rows, mostly zeros for WR/RB/TE). That is why Ridge “loses” to last-5 in a way that says little. The input also resets every season, so weeks 1–5 have no estimate. Fix in v0.21.3: position-specific targets, cross-season history and the NBA-style candidate set.
2. **Player forecasts were never refreshed by the coordinator/scheduler (bug, fixed in v0.21.1).**
3. **Hard-coded seasons will go stale or break (bug, high).**
   - `cfb.py`: `YEARS=range(2022,2027)` means the 2027 CFB season is never downloaded.
   - `nfl_players.py`: the default `[2023…2026]` misses 2027 NFL player weeks.
   - `nba_players.py`: the default `[2024…2027]` misses the 2027-28 NBA season (October 2027).
   - `nfl.py` / `ensemble.py`: training, calibration and test windows are fixed to 2021–2025. They keep working, but they never learn from newer seasons.

   Fix: derive seasons from the current date. This is planned for v0.22, with archive-protocol versioning. The CFB and NFL-player defaults must change before the 2027 season starts in late August 2027.
4. **36 MB player history loaded by the browser (performance).** The NBA analyzer no longer needs it. Player history and the explorer still load full files. Plan: per-player or per-team JSON shards.
5. **NBA team model:**
   - rolling windows and Elo carry across seasons with no off-season regression;
   - the published model trains on only the first 80% of rows (the latest 20% is used only for logistic calibration);
   - the slate forecast requires an exact team display-name match.

   These are acceptable but improvable in v0.22.
6. **NFL team model:**
   - in `nfl.py` the variable `neutral` actually holds a home-field indicator (1 = true home game). The behaviour is correct but the name is misleading;
   - the “opponent-adjusted” features are simple point differentials versus opponent averages;
   - there are no QB-specific efficiency, weather or injury inputs in the active model.
7. **Unnecessary code:**
   - `nfl_baseline.py` duplicates `nfl.py` with the efficiency branch removed;
   - `research.html` (40 KB, inline script, demo odds logic from v0.2) is legacy;
   - `refresh*.command` wrappers duplicate `refresh_all.command`.

   Candidates for removal once the new pages fully replace them.
8. **Deployment security:**
   - `serve.command` serves the entire project folder (Python sources, caches, `refresh_status.json`). That is fine on localhost, but a public deployment must publish only a built `site/` folder;
   - published result files are written with 600 permissions. That is harmless locally but should be normalized for hosting;
   - logos and ESPN data redistribution rights are unverified.
9. **The prospective journal lives in browser localStorage.** It is not tamper-evident and is lost if the browser profile is cleared. This is already on the roadmap (v0.24).

### Missing predictive features (by priority)
- **NFL/CFB:** QB-specific efficiency for the expected starter, opponent-adjusted EPA (schedule strength), pressure/sack rates, explosive-play rates, weather (dome vs outdoor, wind) and injury/inactive lists.
- **NBA:** lineup and injury availability, teammate-absence usage shifts, travel and time-zone changes, and season regression for team Elo.

## 6. Updated roadmap

| Version | Scope |
|---|---|
| **v0.21.2** | NCAAF player projections, reusing the NBA engine pattern: cross-season history, candidate comparison, empirical ranges and browser parity. Needs your CFBD key to run on real data. |
| **v0.21.3** | NFL position-specific player models (QB passing; RB rushing; WR/TE receiving), cross-season history, opponent position-group defense. Replaces the pooled v0.21 test. |
| **v0.21.4** | Availability: ESPN injury/status feed where permitted, expected-minutes adjustments, teammate-absence usage redistribution (NBA). |
| **v0.21.5** | Unified player dashboard (all three sports), per-player JSON shards, recent-game charts and player headshots where permitted. |
| **v0.21.6** | Player forecast journal (first pregame capture, never overwritten), automatic settlement and per-position accuracy. |
| **v0.22** | Team models: remove hard-coded seasons, off-season Elo regression, opponent-adjusted EPA, QB-specific features; versioned archive protocols. |
| v0.23 | Market reference provider evaluation (cost, licensing, redistribution) and historical closing-line benchmarks. |
| v0.24 | Server-side forecast storage (migrate localStorage journals), automated settlement. |
| v0.25 | Interface finish: matchup pages, performance pages, retire `research.html`. |
| v0.26 | Cloud: GitHub Actions for refresh + Cloudflare Pages/Workers for a static site, secrets in the Actions vault, publish only `site/`. |
| v0.27 | Full system test. |
| v1.0 | Public launch. |

I moved the season hard-coding fix up to v0.22 because it causes failures as soon as the 2027 season begins. If the 2027 NFL season starts before v0.22 is done, do this fix first.
