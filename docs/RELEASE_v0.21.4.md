# Junior’s Locks v0.21.4: CDL parsing works on real Liquipedia pages

Date: 2026-12-13. A bug-fix release on top of v0.21.3. The model and page layout are unchanged apart from the power-table filter described below.

## Why v0.21.3 failed

All six seasons downloaded, but only 2022 and 2023 produced completed matches, so the build stopped with "Need at least 3 seasons". The parser was then run on your real cache files for 2022–2027, which turned up these problems:

| Problem | Fix |
|---|---|
| From 2024 on, Liquipedia match blocks have no `finished=` flag, so every match was read as unplayed. | Uses Liquipedia's own rule (from Module:MatchGroup/Input/Util): an explicit flag wins; otherwise a winner, a won majority, or a start time more than about 8.5 h ago means the match was played. |
| Control is written `con`, Overload `ovl`. | Both are recognised. Unknown mode codes (2027 has `hij`) are shown in capitals and listed in the summary. |
| Teams are written as codes (`tx`, `optx`, `lagm`, `fv`, `ryd`, …), with several codes for the same team. | Built-in code table, checked against each page's participant list. `model/cdl_aliases.csv` still overrides it. Unknown codes are shown in capitals and listed. |
| Map winners written as team codes (`winner=van`) and `finished=1` typos. | Both are handled. |
| `winner=skip` and `finished=skip` maps were reported as errors. | Counted as "not played". |
| Time zones: only 25 abbreviations were known, and the Kickoff Classic uses `ABT` (Alberta, UTC−6), so its times were 6 h off. | Uses Liquipedia's full time-zone table (88 zones). Unknown zones are listed in the summary. |
| A date typo (`2026-06-26- 12:00`). | Now read correctly. |
| Results typed into future matches (a 2027-01-17 match had winners filled in) and maps with no map name. | A match that hasn't started is always upcoming. Maps with no name are ignored, as Liquipedia itself does. |
| Event labels used page paths. | The page's own tournament name is used, e.g. "CDL 2027: Kickoff Classic". |
| The power table listed challenger and invitational teams. | It now lists teams in league-stage matches (Stage N, Regular Season, Playoffs) of the current season. Other teams keep ratings for forecasts. |

## New: parse summary

Every refresh now prints, per downloaded season: pages, match blocks, completed matches kept, upcoming, and counts for each skip reason. It also lists unknown team codes, modes and time zones. `bash refresh_cdl.command --offline --diagnose` also prints one raw wikitext sample per reason.

## Results on your real data (cache retrieved 2026-12-13 06:38 UTC)

- 1,413 completed matches and 5,631 maps from 2022 to 2027, plus 44 upcoming matches.
- Out-of-sample (2024–2027, settings tuned only on earlier seasons): the chosen model is Mode Elo + margin. Its map log loss is 0.661 against a coin flip's 0.693, and the favourite won 66% of 890 series. Team Elo and Mode Elo are within 0.0003 log loss of each other, so the mode offsets add little on real data. No sportsbook lines were tested.
- Kickoff Classic, Sun Dec 13: FaZe Vegas vs Toronto Ultra (Toronto 63%) and OpTic Texas vs Paris Gentle Mates (OpTic 56%). The 2:00 PM PT match and the Bo7 final are still TBD on Liquipedia.
- Still unnamed: `hou`, `bm80`, `fcs`, `pn`, shown as HOU, BM80, FCS and PN. Add a row to `model/cdl_aliases.csv` (e.g. `hou,Houston …`) if you know the names.

## Verification

- `python -m pytest tests`: 6 passed on Python 3.9 and 3.13. `tests/test_cdl.py` now has 53 checks, using excerpts of the real 2024–2027 wikitext.
- `model/cdl.py --offline` was run on your six real cache files.
- The site was served with `serve.command`, and `cdl.html`, `index.html` and `player_forecast.html` were loaded in headless Chrome. All five CDL views rendered with no console errors. The other pages showed only 404s for result files that aren't in the zip, plus the ESPN API, which is blocked in the sandbox. Screenshots are in `cdl-v0.21.4/screenshots/`.
- A live download from Liquipedia could not be run here because the host is blocked. Your Mac already downloaded these exact pages.
