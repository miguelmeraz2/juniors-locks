# Junior’s Locks v0.21.3: CDL refresh fixes

Date: 2026-12-13. A bug-fix release on top of v0.21.2. The model, the page layout and the NFL, NBA and NCAAF code are unchanged apart from the edition label.

## Fixes

| Problem in v0.21.2 | Fix in v0.21.3 |
|---|---|
| `configure_cdl.command` failed with `EOFError`: Python read its own script from stdin, so `input()` had nothing to read. | Bash now reads the contact from the terminal (`/dev/tty`), or takes it as an argument: `bash configure_cdl.command your@email`. The same file is written (`~/Library/Application Support/Edge Analytics/v18/cdl_contact.txt`, folder 700, file 600, atomic replace). |
| Placeholder contacts such as `you@example.com` were accepted and sent to Liquipedia. | Both the configure script and the fetcher refuse example.com/.org/.net addresses and anything containing spaces or parentheses, with a message that says what to do. |
| Refresh aborted: `Season 2022: no Liquipedia pages under ['Call of Duty League/{season}']`. Liquipedia does not use the year in its CDL page titles. It numbers seasons: 2020 is `Call of Duty League/Season 1`, 2022 is `Season 3`, 2026 is `Season 7` and 2027 is `Season 8`, with subpages such as `/Stage 1/Major`, `/Regular Season` and `/Playoffs`. | `model/cdl_sources.json` now lists `Call of Duty League/Season {cdl_season}` (season minus `season_offset` 2019), keeping the old `{season}` form as a fallback. Only the root page and its `/` subpages are read, so `Season 1` never pulls in `Season 10`. |
| One season with no pages stopped the whole refresh. | A past season with no pages logs `WARNING Season …: skipped` and the rest continue. The refresh still fails if no season returns any pages. Seasons before 2020 are skipped. |
| Event labels would have read "CDL Season 3 · Stage 1". | They now read "CDL 2022 · Stage 1". |
| `python -m pytest tests` ran no CDL, NBA or JS checks (3 fixture errors). | `tests/conftest.py` and `tests/test_suites.py` make pytest run every suite. |

## Verification

- Page titles were checked against Liquipedia search results for Seasons 1 to 8 (for example `Call_of_Duty_League/Season_3/Stage_1/Major` is "Call of Duty League 2022: Stage 1 Major"). The MediaWiki API itself was not reachable from the development sandbox (host blocked), so **live download and wikitext parsing are still untested on real pages**. After your first run, check Validation → Data coverage. Every season from 2022 to 2027 should show matches.
- `python -m pytest tests`: 6 passed on Python 3.13 and on Python 3.9 (your Mac's version). `tests/test_cdl.py` has 42 checks, 6 of them new: season-number mapping, the Season 6 / Season 60 boundary, skipping an empty season, failing when every season is empty, rejecting placeholder contacts, and the event label.
- `configure_cdl.command` was tested with an argument, with a typed answer at the prompt, and with a placeholder that was refused. File permissions were 600 and folder permissions 700.
- The site was served with `serve.command`, and `cdl.html`, `index.html` and `player_forecast.html` were loaded in headless Chrome. The test used synthetic CDL results. All five CDL views rendered with no console errors.
