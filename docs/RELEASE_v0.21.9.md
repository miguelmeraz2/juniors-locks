# Junior's Locks v0.21.9: Model picks shows only the top edges

Date: 2026-12-13. An update to unzip over your v0.21.7 folder, whether or not you installed v0.21.8. It includes everything in v0.21.8.

## What changed
- **NFL → Games & picks → Model picks** now lists at most 4 games instead of every game. These are the games where the model's chance is furthest above Kalshi's price after fees, best first.
- Each row shows the game, the bet to make on Kalshi (it links to the market), the model's chance, the Kalshi price and the edge after the fee. Tap the game to jump to its card.
- Flagged games and games with no edge are left out. If no game has an edge, the table says so instead of guessing.
- The small parlay card, the games-first layout and the Kalshi picks & parlay tab are unchanged from v0.21.8.

## Install (one command per box, in Terminal)
First, stop the server: click its window and press Control-C.
```
cd ~/Downloads
```
```
unzip -o juniors-locks-v0.21.9-update.zip -d juniors-locks-v0.21.7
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
- The site was served with `serve.command` and checked in headless Chrome in light and dark mode. ESPN is blocked in the sandbox, so the 13 Sunday games came from stand-in ESPN responses, and the cards show "(test)". Kalshi prices were live as of 8:55 AM PT.
  - Model picks showed 4 of 13 games: BUF @ GB Under 49.5 (+4.4¢), TEN @ DET Under 42.5 (+2.8¢), NYG @ SEA Seattle does not win by 3+ (+2.8¢) and TB @ BAL Under 42.5 (+1.5¢).
  - Every bet links to its Kalshi market, and tapping a game jumps to its card.
  - There were no script errors or 404s on `slate.html`, `index.html#/nfl`, `kalshi_picks.html`, `cdl.html` or `slate.html?sport=NBA`.
