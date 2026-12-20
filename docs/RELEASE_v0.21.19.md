# Junior's Locks v0.21.19: team crests on the soccer pages

Date: 2026-12-20.

## What changed
- **La Liga and Premier League pages now show each club's crest** on the match cards and next to every team in Power ratings. Before, they only showed letter badges.
- Crests come from ESPN's logo site, the same source as the NFL, NBA and college football cards. Each club's ESPN id is listed in soccer.js. All 56 ids (29 La Liga clubs, 27 Premier League clubs, including recently relegated and promoted ones) were checked by eye against the image they serve.
- If a club isn't in the list (a newly promoted side), or the image doesn't load, the card shows the letter badge as before.
- New test: every club name the soccer model can produce has a crest id, and no two clubs share one.

## Verification (2026-12-20)
- `python -m pytest tests`: 148 passed (Node tests too).
- Served with `serve.command`, loaded laliga.html and epl.html (matches and power ratings; light, dark, phone width) in headless Chrome, all four views each: every crest loaded (42 on La Liga, 86 on Premier League) and there were no console errors. The home page's La Liga and EPL tabs (including Parlay builder) showed the crests too; the only failed requests were ESPN's NFL scoreboard, which the cloud blocks, as before. With ESPN's image site blocked on purpose, every crest fell back to its letter badge.
- The version is now 0.21.19 in the page links, so browsers load the new soccer.js instead of a cached copy.
