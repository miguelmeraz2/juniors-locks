# v0.21.30: One bet per market, and less clutter

- **College football:** a game's winner, spread and total each keep the first Model pick shown. As prices move, a different line or the other side of the same market is no longer shown or recorded. "Model picks", "Best plays today" and the Pick tracker now use the same list. Re-picks recorded before this stay in the record and still count.
- **NFL:** the same rule was written in v0.21.27, but the refresh never handed the pick record to the NFL picks, so it did not take effect. It does now.
- **"Lean" box:** removed from college football cards. The season check against Kalshi (1,377 games) lost 6% after fees.
- **Messages:** nothing on a page tells you to run a command. Prices for a later day no longer count as old.
- **Hidden:** Reference data and Models. Old links open Data and Model performance instead.

Files: `model/cfb_picks.py`, `model/refresh_all.py`, `model/tracker.py`, `cfb_picks.js`, `kalshi_sport.js`, `daily_picks.js`, `slate.js`, `shell.js`, other page text, tests, version stamps 0.21.30.
