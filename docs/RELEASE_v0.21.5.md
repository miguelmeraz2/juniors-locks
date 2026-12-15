# Junior’s Locks v0.21.5: one home page with sport tabs, and a Dodger blue theme

Date: 2026-12-13. Built on v0.21.4. No model math changed: every number on screen comes from the same model files and browser code as before.

## What changed

**One home page.** `index.html` is now the home page. The sport tabs (NFL, NBA, College football, CDL) stay at the top on every screen. Click one and its games open in place. No sport was added that the site doesn't model, so there's no MLB tab.

**Each sport opens on its games and the model's pick.** The first section of each sport is "Games & picks" ("Matches & picks" for CDL). A Model picks table sits above the game cards:

- NFL, NBA and college football show the model's pick (the side it gives the higher win chance), the win chance, the model's line and total (rounded to the half point), and ESPN's reference line when ESPN supplies one.
- CDL shows the pick, its series win chance, and its chance to win by 2+ maps.
- When no sportsbook prices are connected, "pick" means the model's favoured side and its probability. The site makes no claim of an edge. The Edge and Sportsbook odds columns stay as "—" until real prices are connected. CDL has a ready hook for this, `window.JLMarket.cdl(match)`, in `cdl.js`.
- Tap a game in the table to jump to its full card.
- The game list now opens on the next 7 days. The 7 days button still switches to a single day.

**Deeper pages sit in a second row of tabs inside each sport**: Player projections, Player history, Models, Performance, and for CDL Matchup, Power ratings, Results and Validation. Data status and Reference data are at the top right.

**You keep your place.** Each section stays loaded when you switch away, so your date, search, open cards and scroll position are still there when you come back. Links inside a page (for example Player analyzer → projections) open in the right tab instead of leaving the home page.

**Back, Forward and bookmarks work.** The address shows where you are, e.g. `…/#/nba/projections` or `…/#/cdl/ratings`. Old links like `index.html?sport=NBA` still work.

**Dodger blue theme with light and dark mode.** Dodger blue (#005A9C) replaces the green, with white, and red (#EF3E42) used sparingly. The toggle is at the top right. The site follows your Mac's light/dark setting until you pick one, then remembers your choice. Only the colour palette is used; no team logos or trademarks.

Every page still opens on its own (e.g. `cdl.html`) with its own header, as before.

## Install (one line at a time, in Terminal)

```
cd ~/Downloads
unzip juniors-locks-v0.21.5.zip -d juniors-locks-v0.21.5
cp -R juniors-locks-v0.21.4/edge-analytics/model/cache juniors-locks-v0.21.5/edge-analytics/model/
cp juniors-locks-v0.21.4/edge-analytics/model/*.json juniors-locks-v0.21.5/edge-analytics/model/
cp juniors-locks-v0.21.4/edge-analytics/model/context_records.csv juniors-locks-v0.21.5/edge-analytics/model/
cp -R juniors-locks-v0.21.4/edge-analytics/.venv juniors-locks-v0.21.5/edge-analytics/
cd juniors-locks-v0.21.5/edge-analytics
bash serve.command
```

Then open http://127.0.0.1:8765. Stop the old server first (Control-C in its window). If your v0.21.4 folder is somewhere other than Downloads, change the paths to match. The second `cp` brings over your result files and `prospective_v07.json`. It also copies `cdl_sources.json`, which is the same in both versions. No refresh or retraining is needed.

Keep using port 8765, the same as before. The browser stores your forecast journal and theme for that address.

## Verification

- `python -m pytest tests`: 11 passed (the 6 from v0.21.4 plus 5 new checks in `tests/test_shell.py`: every page loads the theme and embed scripts, every tab points to a real page, no invented sports, no leftover hard-coded colours, both modes defined).
- The site was started with `serve.command` and driven in headless Chrome, in light and dark mode. All 4 sport tabs, all 19 sections and both top-right pages were clicked (21 views per mode). There were no script errors. The only console errors were 404s for result files that aren't in the zip (`nfl_results.json`, `nba_results.json` and so on) and the ESPN schedule host, which is blocked in this sandbox.
- Checked behaviour: deep link `#/cdl/ratings` opens Power ratings. Switching NBA → CDL keeps the CDL search text ("OpTic") and scroll position. Back goes /cdl → /nba → /cdl and Forward works. A projections link inside the NFL page opens `#/nba/projections?team=BOS` inside the home page. `index.html?sport=NBA` lands on NBA. The theme toggle changes the open sections too and is remembered after a reload. `cdl.html` opened on its own still shows its own header. Clicking a pick jumps to its card. Matchup still works.
- CDL picks use your real model output (rebuilt offline from your six cached Liquipedia seasons): 44 scheduled matches. Kickoff Classic picks are Toronto Ultra 63% over FaZe Vegas and OpTic Texas 56% over Paris Gentle Mates, the same as v0.21.4.
- NFL picks in the screenshots are **test data**: ESPN is blocked here and no NFL results file ships in the zip, so a made-up 2-game schedule and forecast were fed in only to check the table. NBA and college football could not be shown with games here for the same reason. On your Mac they use your real ESPN schedule and model files.
- Screenshots: `cdl-v0.21.5/screenshots/` (light and dark).
