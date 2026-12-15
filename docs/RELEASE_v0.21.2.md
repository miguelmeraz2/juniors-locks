# Junior’s Locks v0.21.2: Call of Duty League team model

Date: 2026-12-11. This release builds on v0.21.1. All earlier engines, result files, journals and commands are kept. Nothing in the NFL, NBA or NCAAF code paths changed apart from navigation links and the shared refresh coordinator.

## 1. What changed

| Area | Change |
|---|---|
| New sport | Call of Duty League (CDL). New page `cdl.html` with five views: Upcoming, Matchup, Power ratings, Results and Validation. |
| New data module | `model/cdl_data.py` has three parts: a Liquipedia MediaWiki API fetcher, a wikitext parser for Liquipedia match templates, and a map-level CSV importer. Seasons are derived from the date (season Y runs October Y−1 to September Y) and are never hard-coded. |
| New engine | `model/cdl.py` is a mode-aware Elo model. It gives exact series probabilities, nested season-forward tuning and calibration tables. It writes `model/cdl_results.json` (~40 KB). |
| Browser math | `cdl_model.js` recomputes every forecast in the browser from exported ratings. It matches Python to about 1e-16. |
| Refresh | `refresh_all.py` adds a `cdl-team` job and `--sport cdl`. Results are staged, validated (cutoff and map count must not go backwards) and published atomically, like the other engines. |
| Commands | `refresh_cdl.command` wraps the engine and also accepts `--csv`. `configure_cdl.command` stores the contact that Liquipedia asks API users to send, kept outside the web root with 600 permissions. |
| Config | `model/cdl_sources.json` holds the Liquipedia page-title prefixes. `model/cdl_aliases.csv` holds optional team-name merges. |
| Navigation | A CDL tab on the game slate and a CDL link in the header. The edition label is now 0.21.2. |
| Tests | New `tests/test_cdl.py` with 36 checks. |

The planned v0.21.2 to v0.21.6 items move down one number (see the roadmap). v0.22 is unchanged, so the season hard-coding fix keeps its place before the 2027 NFL and CFB seasons.

## 2. Data source

**Liquipedia Call of Duty wiki** (`liquipedia.net/callofduty`), via the public MediaWiki API.
- **Licence.** Content is CC-BY-SA 3.0. The page footer credits Liquipedia and links to it. If you ever publish the site, keep that attribution and share derived data under the same licence.
- **Usage rules followed.** The fetcher sends a User-Agent with the tool name and your contact, accepts gzip, waits at least 2.1 s between requests, and uses only `action=query`. It never uses `action=parse`, which has a stricter limit.
- **Request volume.** Each season needs one page list plus one wikitext request per 50 pages, so a full six-season download is a handful of requests. Completed past seasons are cached in `model/cache/cdl_liquipedia_<season>.json` and reused. The current season refreshes on each run, and `--refresh` re-downloads everything.
- **What is parsed.** Every `{{Match …}}` block on pages under `Call of Duty League/<season>`: the teams, the start time (converted to UTC from the `{{Abbr/EST}}`-style zone), best-of, and per map the name, mode and scores.
  - Skipped: TBD/bye opponents, commented-out matches, completed series without map detail, and matches without a readable date.
  - A match that appears on more than one page is kept once.
- **Why not player stats yet.** You chose “team model first.” Reliable per-map player stats (kills, damage, K/D) mostly live on sites with no published permission for reuse. Liquipedia’s player data is patchy. Player models are on the roadmap and will use a CSV you supply.
- **Manual alternative.** `bash refresh_cdl.command --csv maps.csv` takes one row per map with the columns `match_id,date,event,team1,team2,best_of,map_no,map,mode,score1,score2`. A row with an empty `map_no` and a future date is a scheduled match.

## 3. CDL model: method and evidence

**Ratings.** Each team has an overall rating plus one offset per mode (Hardpoint, Search & Destroy, Control or Overload, whichever the season uses). The chance of winning a map is

p = 1 / (1 + 10^(−scale × (overall difference + mode difference) / 400)).

- Ratings update after every match from each map result. One candidate also weights each update by how one-sided the map score was.
- At a team’s first match of a new season, its ratings shrink toward zero by a tuned fraction. Each CDL season brings a new game title and large roster changes.
- Maps within one series all use the pre-series ratings, since earlier maps aren’t known before the match. Matches with the same start time share the same pre-match ratings.

**Series maths.** The win chance, exact score (3-0 … 0-3), goes-the-distance and −1.5 maps are computed exactly from the map chances, in the season’s mode order, with a small dynamic program. That order is learned from the season’s completed full-length series, which is fine because formats are announced before a season. The tests check Bo3, Bo5 and Bo7 against brute-force enumeration.

**Candidates.**
- Coin flip.
- Team Elo (no mode offsets).
- Mode Elo.
- Mode Elo + margin.

Each Elo candidate searches K (12–48), mode K (8–24), off-season shrink (25/50/75%) and scale (0.7/1.0/1.3).

**Protocol.**
- Season-forward and nested. The first season is a burn-in and is never scored.
- For each test season Y, settings are chosen by map log loss on seasons first+1 … Y−1 only, then Y is forecast match by match.
- The production candidate has the lowest pooled test map log loss. That choice uses the same folds, so the numbers carry a small selection effect.
- The defaults download six seasons (the current season and the five before it), so on real data the test seasons will be the current season minus three through the current season to date.

**Evidence so far: synthetic only.** No real CDL data could be downloaded in the development sandbox (see section 4). On a synthetic league with true mode-specific strengths and off-season roster churn (12 teams, 940 series, 3,735 maps), the pipeline behaves as intended:

| Model | Map log loss | Map accuracy | Series Brier | Series accuracy |
|---|---:|---:|---:|---:|
| Coin flip | 0.693 | 50.0% | 0.250 | 50.0% |
| Team Elo | 0.650 | 61.0% | 0.203 | 67.4% |
| **Mode Elo (chosen)** | **0.616** | **65.9%** | **0.201** | **69.0%** |
| Mode Elo + margin | 0.617 | 65.2% | 0.202 | 69.3% |

These numbers show only that the code finds signal that is really there. **They say nothing about real CDL accuracy.** Run the refresh on your Mac and read the Validation view for real evidence. Expect real-data accuracy to be lower: real rosters change mid-season, substitutes play, and patches shift mode balance.

**Calibration.** The Validation view shows predicted versus observed series win rates by bin, taken from the out-of-sample forecasts. No sportsbook lines were tested, so nothing here is evidence of an advantage over the market.

## 4. Tests performed

| Test | Type | Result |
|---|---|---|
| `tests/test_cdl.py`: wikitext parsing (time zones, mode aliases, TBD, comments, unplayed maps, upcoming), CSV import, alias file | Fixture | Pass |
| Exact series distribution vs brute force (Bo3/5/7) | Synthetic | Pass (diff < 1e-12) |
| End-to-end build: beats coin flip, mode ratings beat team-only when modes truly differ, per-season mode order (Control → Overload), calibration covers every test series | Synthetic | Pass |
| Nested tuning: every test season tuned only on earlier seasons | Synthetic | Pass |
| No look-ahead: all results after a cutoff flipped → 720 earlier forecasts and the first later forecast unchanged | Synthetic | Pass |
| Python vs Node parity (208 cases, including new teams, next-season shrink, Bo3/Bo7) | Synthetic | Pass (max diff 2e-16) |
| Fetcher against a local mock MediaWiki API: pagination, 50-page batches, User-Agent contact, cache reuse, offline mode | Mock | Pass |
| `refresh_all.py --sport cdl --offline` from Liquipedia-format wikitext caches, then `--audit` | Synthetic caches | Completed and validated; regressed cutoff rejected; missing contact gives a clear error |
| Headless Chrome: all five CDL views, search, Bo7 mode editor, next-season note, result expansion, at 1366 px and 390 px | Browser, synthetic results | Pass, no console errors, no horizontal overflow |
| Game slate CDL tab link | Browser | Pass |
| Existing suites (`test_nba_player_forecast.py`, `test_cfb_forecast.py`, `test_evaluation.js`, `test_references.js`) | Synthetic | Pass (unchanged) |
| **Live Liquipedia download and parsing of real pages** | — | **Not run.** liquipedia.net is blocked in the development sandbox. The parser follows Liquipedia’s documented match-template layout, but real pages can differ (for example, other date formats or a renamed mode). See “First run” below. |

## 5. First run on your Mac

1. Run `bash configure_cdl.command` once and enter an email or URL. Liquipedia asks for this in the User-Agent. It is sent only to liquipedia.net.
2. Run `bash refresh_all.command --sport cdl` (or `bash refresh_cdl.command`). It takes about a minute: around 15 requests at 2 s each, plus about 5 s of model fitting.
3. Start `bash serve.command` and open `http://127.0.0.1:8765/cdl.html`.
4. Sanity-check the Validation → Data coverage table against what you know. Each season should show roughly 150–250 completed league matches.
   - If a season shows 0, Liquipedia may name its pages differently. Add the right prefix to `model/cdl_sources.json`.
   - If a team appears twice under different spellings, add a line to `model/cdl_aliases.csv`.
5. If anything looks wrong, send me the private log from `~/Library/Application Support/Edge Analytics/v18/runs/<latest>/cdl-team.log` and the coverage table.

The daily scheduler (`schedule_refresh.command`) now includes `cdl-team`. If you haven’t run step 1, that job fails with a clear message and the other jobs carry on.

## 6. Known limitations

- **Team-level only.** There are no player stats, and roster moves, substitutes and stand-ins are not detected. A team that swaps two players mid-season keeps its rating until results move it.
- **Rebrands and relocations count as new teams** unless you merge them in `cdl_aliases.csv`.
- **Modes, not maps.** Map-specific strength (for example, one team being strong on one Hardpoint map) is not modelled; there is too little data per map and season. Map vetoes and picks are not modelled either.
- **Scheduled matches.** They appear only once Liquipedia lists both teams. TBD bracket slots are skipped. The Matchup view covers anything else.
- **Event scope.** Only pages under `Call of Duty League/<season>` are read. Challengers, scrims and LAN-versus-online differences are not separated.
- **Ratings after the cutoff.** Forecasts for matches after the data cutoff do not simulate results in between.
- **Format mismatches.** If Liquipedia records a map with an unusual mode name, it becomes its own mode with no history. Check the Power ratings columns after the first real run.
- **No prospective journal yet.** CDL forecasts are not written to the localStorage forecast journal. The Results view shows walk-forward pregame numbers.

## 7. Updated roadmap

| Version | Scope |
|---|---|
| **v0.21.2** | CDL team model (this release). |
| v0.21.3 | NCAAF player projections (was v0.21.2). |
| v0.21.4 | NFL position-specific player models (was v0.21.3). |
| v0.21.5 | Availability and injury feeds (was v0.21.4). Also CDL roster-change detection from Liquipedia team pages. |
| v0.21.6 | Unified player dashboard, per-player JSON shards (was v0.21.5). |
| v0.21.7 | Player and CDL forecast journal with automatic settlement (was v0.21.6). |
| **v0.21.8** | CDL player projections (kills, deaths, damage per map and mode) from a CSV you supply, using the NBA engine pattern. |
| v0.22 onward | Unchanged from v0.21.1 (season hard-coding fix first). |
