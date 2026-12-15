# Junior’s Locks v0.21.6: light/dark mode on every page, and CDL team logos

Date: 2026-12-13. Built on v0.21.5, with the same design (option A). No model math changed.

## Fixed: light/dark mode only changed the top bar

**Cause:** your browser was still using the v0.21.4 copies of `slate.css`, `cdl.css` and `cdl.js`. v0.21.5 kept the same file names, and the old local server didn't tell the browser to check for newer files. So the page body kept the old dark green style. The Model picks table was missing on the CDL tab for the same reason. I reproduced this exactly: I opened v0.21.4 in a browser, then started v0.21.5 on the same address, and got a dark body with the green breadcrumb and no picks table.

**Fix:**
- `serve.command` now runs a small server (`model/serve_site.py`). It sends `Cache-Control: no-cache` with every file, so the browser checks for a newer copy each time. It still only serves your own computer (127.0.0.1:8765).
- Every page loads its scripts and styles with `?v=0.21.6`, and the home page opens each section with the same tag. After this upgrade the browser can't reuse an old file.
- The last fixed colours were in charts (player history and the model demo chart) and in `color:white` on a few old pages. They now use the theme too. A new test fails if any hard-coded colour comes back.

## New: CDL team logos

Logos appear on match cards, in the Model picks table, in Power ratings and in Results. Each logo has a light-mode and a dark-mode version where Liquipedia provides both. Any team without a logo keeps its three-letter badge.

The logos have to be downloaded once, on your Mac:

```
bash refresh_cdl_logos.command
```

This takes about 1–3 minutes. It uses the same Liquipedia contact and 2-second pace as the CDL refresh, and only calls the API's `action=query`. It reads each team's Liquipedia team template, finds the logo files, downloads 128-pixel versions into `model/cdl_logos/`, and writes `model/cdl_logos.json`. When it finishes it lists any team it couldn't find a logo for. HOU, BM80 and other unnamed codes may show up on that list.

After that, `bash refresh_cdl.command` and `bash refresh_all.command --sport cdl` also fetch logos for any new teams when you're online. A logo failure never stops or undoes a refresh. Add `--all` to the command to fetch logos for every team in the history, and `--refresh` to download them again.

Team logos are trademarks of their teams. They're used here to identify teams on your own local site, and the CDL page footer says so. Don't publish them.

## Install (one line at a time, in Terminal)

Stop the running server first: click its Terminal window and press Control-C.

```
cd ~/Downloads
unzip juniors-locks-v0.21.6.zip -d juniors-locks-v0.21.6
cp -R juniors-locks-v0.21.4/edge-analytics/model/cache juniors-locks-v0.21.6/edge-analytics/model/
cp juniors-locks-v0.21.4/edge-analytics/model/*.json juniors-locks-v0.21.6/edge-analytics/model/
cp juniors-locks-v0.21.4/edge-analytics/model/context_records.csv juniors-locks-v0.21.6/edge-analytics/model/
cp -R juniors-locks-v0.21.4/edge-analytics/.venv juniors-locks-v0.21.6/edge-analytics/
cd juniors-locks-v0.21.6/edge-analytics
bash refresh_cdl_logos.command
bash serve.command
```

Then open http://127.0.0.1:8765. To be safe, reload once with Command-Shift-R; you won't need to again.

- v0.21.5 changed no model files, so copying from v0.21.4 is right. If you refreshed anything while v0.21.5 was installed, change `v0.21.4` to `v0.21.5` in the three `cp` lines that copy `model/` files.
- The `.json` copy brings over your results, `prospective_v07.json` and `cdl_sources.json` (unchanged). Your v0.21.4 folder has no `cdl_logos.json`, so the empty one in the zip stays until the logo command fills it.
- In future upgrades, also copy `model/cdl_logos/` forward.

## Verification

- **Tests:** `python -m pytest tests` gives 18 passed. That's the 11 from v0.21.5 plus 7 new ones:
  - no hard-coded colours anywhere,
  - every file link carries `?v=0.21.6`,
  - the server sends no-cache,
  - four tests of the logo lookup with a stand-in for Liquipedia: templates, team codes, redirects, light/dark files, missing teams, and reusing files already downloaded.
- **Every tab, both modes:** I started the site with `serve.command` and clicked all 21 views in headless Chrome, in light and dark mode. On every view the page body matched the mode: white with dark text in light mode, near-black with light text in dark mode. The accents were Dodger blue, with no green left. There were no script errors. The only console errors were 404s for result files that aren't in the zip, and the blocked ESPN host.
- **Upgrade path, same browser and address:**
  - v0.21.4 then v0.21.5 reproduces your bug: dark body, green breadcrumb, no picks table.
  - v0.21.4 then v0.21.6, and v0.21.5 then v0.21.6, both give a white body, blue breadcrumb and the picks table.
- **Tab switching:** still works the same. The search text and scroll position are kept, Back and Forward work, deep links and in-page links open the right tab, and the theme choice is remembered after a reload.
- **Logo display:** checked with a stand-in logo file fed to the page. The light logo shows in light mode and the dark logo in dark mode. A team with a broken image falls back to its badge, and so does a team with no logo.
- **Not run here:** the real logo download. Liquipedia is blocked in this sandbox, so I couldn't confirm how many teams Liquipedia has logos for. The command prints that on your Mac. The screenshots show badges, because no logos could be downloaded here.
- **Test data in the screenshots:** NFL games are made up, because ESPN is blocked here. CDL uses your real model output: Toronto 63% and OpTic 56%, unchanged.
