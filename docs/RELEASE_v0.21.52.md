# v0.21.52: Rate my bet

- **The Bet Builder has a second mode, "Rate my bet".** Search any open bet by player, team or game, add 1 to 5 legs, and the site rates it. It's on the NFL, NBA, college football, Premier League, La Liga and Today pages. CDL has fair-odds legs only, so there's nothing to rate there.
- **The verdict follows the format from Dec 27:**
  - Good bet, Close call or Bad bet, with our chance and the odds the bet would need to pay to break even.
  - The weak leg and why: what we give it (and our model alone, where it has a view) against what the price charges.
  - A suggested pick every time. It keeps as many of your legs as possible, pays about the same, and says what to replace, with what, and why (our chance and our model against the price of each leg). It's labelled honestly: "better than yours, still a pass", or "the closest option, not better than yours".
  - Thin markets (few contracts open) can be suggested, with a warning to check the price on Kalshi first. Bets left out for other reasons (injury news, the model far from Kalshi) are suggested only when nothing else fits, and the reason is shown.
  - A final call, which can still be "pass unless your app pays +X or more".
- **The verdict is honest about its limits.** Our models haven't beaten Kalshi's prices, so most chances are Kalshi's own (NBA player props: exactly Kalshi's). Legs from the same game are multiplied as if unrelated, and the page says so. Long shots under 12¢, legs over 90¢, wide books and bets the site left out of its own picks (thin markets, injuries, a model far from Kalshi) are named. Started games and both sides of one bet are blocked.
- **Every open bet is listed, not just the builder's pool.** Each NFL, NBA and college football refresh writes `model/nfl_menu_results.json`, `nba_menu_results.json` and `cfb_menu_results.json`. These hold both sides of every contract priced 3–97¢, as compact rows, and the page loads them only when you open Rate my bet. Until the first refresh after this change, the picker uses the picks file's own legs.

Files: `parlay_builder.js`, `parlay_builder.css`, `model/kalshi.py` (`bet_menu`, `write_menu`), `model/nba_picks.py`, `model/daily_picks.py`, `model/cfb_picks.py`, `kalshi_sport.js`, `daily_picks.js`, `cfb_picks.js`, `today.js`, tests, all pages (version stamps 0.21.52).
