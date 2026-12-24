# v0.21.40: automatic data checks

- **Every refresh now checks its own data:** failed refreshes, missing games, missing players, duplicate records and games, player teams after trades, starting quarterbacks, injury reports, impossible stats, projected scores, market prices, and regular season against postseason.
- **Bad data means no recommendation.** The game becomes a Pass marked "Data problem", with the reason. So do its props and any parlay that uses it. When the data is fixed, a soccer or CDL match gets the same bet back.
- **Finished games are compared with ESPN's scoreboard,** so a result missing from our data is noticed. NFL results are due 60 hours after kickoff, NBA 36 and college 72.
- **The Data status page lists every check by sport,** with problems first and the games held back.
- **Every engine shows how recent its data is** in the refresh history, and the week it projects when that is a later week.
- **Not checked, because the site has no source for it:** NBA and college starting lineups, and college injuries, opt-outs and transfers.
- If the checks themselves stop running for more than 3 hours, nothing is recommended until they run again.

Files: `model/data_checks.py` (new), `data_health.js` (new), `model/recommend.py`, `model/refresh_all.py`, `refresh_status.js`, `overview.html`, `workspace.css`, `tests/test_data_checks.py`.
