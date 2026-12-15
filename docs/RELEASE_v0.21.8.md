# Junior's Locks v0.21.8: the NFL games come first again

Date: 2026-12-13. An update to unzip over your v0.21.7 folder. Models, data and picks logic are unchanged.

## What changed
- **NFL → Games & picks** opens on the games again. The parlay is now a small card at the top: the 5 legs on one line each, the model's chance and the payout, and Open all and Copy buttons. On a full slate it's about 4% of the page.
- **New tab: NFL → Kalshi picks & parlay.** Best plays today, the full Parlay of the day and the bigger-payout version, top single picks, every game's outlook and inputs, and the backtest have all moved here. The link at the bottom of the small card opens this tab.
- The Edge column in the Model picks table is unchanged.

## Install (one command per box, in Terminal)
First, stop the server: click its window and press Control-C.
```
cd ~/Downloads
```
```
unzip -o juniors-locks-v0.21.8-update.zip -d juniors-locks-v0.21.7
```
```
cd ~/Downloads/juniors-locks-v0.21.7/edge-analytics
```
This fetches fresh Kalshi prices (about 30 seconds):
```
bash refresh_picks.command
```
```
bash serve.command
```
Then reload http://127.0.0.1:8765 with Command-Shift-R.

## Verification
- `python -m pytest tests`: 25 passed.
- The site was served with `serve.command` and checked in headless Chrome in light and dark mode. The 13 Sunday games were stand-in ESPN responses, because ESPN is blocked in the sandbox. The cards show "(test)".
  - The parlay card is 173 px on a 4,831 px page, and the games start right below it.
  - The card's link opens `#/nfl/kalshi`, which shows 5 best plays, 2 parlays and 13 games.
  - Copy works.
  - There were no script errors on `index.html#/nfl`, `kalshi_picks.html`, `slate.html?sport=NBA` or `cdl.html`. The only 404s were for `nba_results.json` and `cdl_results.json`, which aren't in the sandbox.
