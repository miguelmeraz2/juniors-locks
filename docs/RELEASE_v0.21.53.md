# v0.21.53: Rate my bet fixes

- **The list of every open bet now reaches the site.** The refresh runs each job in a staging folder and was copying back only the picks file, so `model/*_menu_results.json` was never published. Rate my bet could only see the few bets in the picks file.
- **The list covers the coming days, not just today.** NFL now includes the next 7 days, so Monday and Thursday night games are there on a Sunday. (Junior searched for Malik Nabers, whose Giants play Monday, and got nothing.) NBA includes tomorrow, and college football includes every bowl date Kalshi lists.
- **Search by team nickname:** "giants", "jaguars" and "lakers" find that team's bets, and a team's own bets are listed first.
- **An empty search says why:** the game has started, or it isn't listed yet, with the dates the list covers.
- **Suggestions prefer bets with no warnings.** A thin market is used only when nothing else works. Suggestions also stay in the same sport as your legs, so the Today page won't answer an NFL parlay with a college game.

Files: `model/refresh_all.py`, `model/kalshi.py`, `model/daily_picks.py`, `model/nba_picks.py`, `model/cfb_picks.py`, `parlay_builder.js`, tests, all pages (version stamps 0.21.53).
