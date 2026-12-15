# Junior's Locks v0.21.10: NBA picks, college football playoff, pick tracker

Date: 2026-12-14. One update to unzip over your v0.21.7 folder. It includes v0.21.8 and v0.21.9, so it works whether or not you installed those.

## What's new
- **NBA → Games & picks.** The games come first, each with the model's projected score and a **Model vs Kalshi** strip: win chance, line and total next to Kalshi's, the best bet if one exists, and back-to-back warnings.
  - A **small NBA parlay card** sits at the top, targeting about 2x on Kalshi prices. It has Open links for each leg plus **Open all** and **Copy** buttons.
  - **Model picks** below it lists at most 4 bets, priced 40–60¢ only.
- **New tab: NBA → Kalshi picks & parlay.** It shows the parlay, every game side by side with Kalshi, the model leans, and the model's track record against Kalshi.
- **Honest NBA finding.** We backtested the NBA model against Kalshi's 11 AM ET price on 1,181 games, from Oct 2025 to Dec 12, 2026.
  - Kalshi was more accurate: Brier 0.213 vs 0.228.
  - Betting every spot where the model beat Kalshi's price lost 8% (948 bets).
  - So no NBA edge is claimed. The NBA parlay is a **consensus** pick: sides that Kalshi and the model both favour, where they agree within 10 points. It's priced at about 2x. Expect to lose about the fees on average.
- **Model picks near even money, every sport.** Top picks only show bets priced 40–60¢ (about +150 to −150). There are no more 26¢ long shots. This applies to NFL, NBA and college football.
- **NFL:** the model is now blended 10/90 with Kalshi on sides, totals and props, a weight fitted on 2026 settled markets. Kalshi was more accurate there too. Expect fewer "edges".
- **College football → Kalshi picks & parlay** (new tab). It covers the bowls and the playoff, with sportsbook lines and the CFB model blended. Run its refresh on your Mac; the cloud can't reach the college football data source (CFBD).
- **Pick tracker** (link at the top). It records every pick when it's shown and grades it from Kalshi's results. It starts with Dec 13: 4–5 on single picks, +$1.85 at $1 each. Model picks also gain Stake and Price move columns, and NFL cards show injury chips.
- **Phone layout:** tables stack into cards on small screens.
- **CDL:** labelled as a comparison only. Kalshi is shown next to the model, with no picks or edge.
- **Ready for the web:** GitHub Pages hosting files (see docs/HOSTING.md). Nothing is published until you set it up.

## Install (one command per box, in Terminal)
First, stop the server: click its window and press Control-C.
```
cd ~/Downloads
```
```
unzip -o juniors-locks-v0.21.10-update.zip -d juniors-locks-v0.21.7
```
```
cd ~/Downloads/juniors-locks-v0.21.7/edge-analytics
```
NBA games, Kalshi prices and today's NBA parlay (about 1 minute; run it again close to tip-off):
```
bash refresh_nba_picks.command
```
NFL Kalshi prices (about 30 seconds):
```
bash refresh_picks.command
```
College football. Run the first command only if you never saved your CFBD key:
```
bash configure_cfb.command
```
```
bash refresh_cfb_picks.command
```
```
bash serve.command
```
Then reload http://127.0.0.1:8765 with Command-Shift-R.

On Saturday, run `bash refresh_cfb_picks.command` again about an hour before the first kickoff.

## Verification (2026-12-14, 10:35–11:00 UTC)
- `python -m pytest tests`: **62 passed**. That's 25 earlier tests, plus new ones: 9 NBA picks, 9 CFB picks, 12 tracker and 7 hosting.
- `refresh_all.py --dry-run` plans `... picks-daily, picks-cfb, picks-nba, picks-tracker`.
- Pages were served with `serve.command`'s server and loaded in headless Chrome, in light and dark mode:
  - `index.html#/nba` and `slate.html?sport=NBA`: 11 game cards, 11 Model vs Kalshi strips and the parlay card.
  - `nba_kalshi.html`, `index.html#/nba/kalshi`, `index.html#/nfl`, `kalshi_picks.html`, `slate.html?sport=NCAAF`, `cfb_picks.html`, `cdl.html`, `tracker.html` and `index.html#/tracker`.
  - There were no script errors. The only 404s were `cfb_picks_results.json`, `cfb_results.json` and `cdl_results.json`, which need your Mac (CFBD key, Liquipedia). Those pages explain how to build them.
- ESPN is blocked in the cloud, so the NBA cards were checked with a stand-in schedule built from Kalshi's 11 Monday games. The cards show "(test)". On your Mac, ESPN loads normally.
- Kalshi prices were live (10:35 UTC). The NBA game logs run through Dec 12, because the data mirror doesn't have Sunday's games yet. The six teams that played Sunday are flagged, and their rest is set to 1 day from Kalshi's schedule.

## Monday Dec 14 NBA parlay (Kalshi prices at 2:35 AM PT)
1. Boston Celtics win (WAS @ BOS): Kalshi 79¢, model alone 84%. https://kalshi.com/markets/kxnbagame/event/kxnbagame-26dec14wasbos
2. Minnesota Timberwolves win (MIN @ UTA): Kalshi 65¢, model alone 72%. https://kalshi.com/markets/kxnbagame/event/kxnbagame-26dec14minuta

It pays about 1.95x. Kalshi gives it a 51% chance to hit. Prices move, so refresh first.
