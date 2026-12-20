# Junior's Locks v0.21.18: parlay builder, fewer sport tabs, a smaller "Our pick" box

Date: 2026-12-20.

## What changed
- **Parlay builder on every sport.** Pick a payout (+100 to +1000) and the number of legs (2 to 5), and optionally limit it to player props or game bets. The builder finds the combination most likely to hit that still pays at least that much. Each leg shows its Kalshi price, our chance and Kalshi's chance, with an Open link, plus **Open all on Kalshi** and **Copy** buttons.
  - NFL, NBA and college football: on the **Kalshi picks & parlay** tab, directly under **Best plays today**. Everything that used to sit below Best plays was removed: the parlay of the day, top single picks, every-game outlooks and the backtest table. The small parlay card on **Games & picks** is unchanged.
  - CDL, La Liga and Premier League: a new **Parlay builder** tab.
  - It allows one leg per game, so the legs don't depend on each other and their chances multiply.
  - It only uses legs priced 12–90¢ with a tight book, and it skips games that have already started (see the comments in parlay_builder.js for the backtest numbers behind this).
  - Payout is worked out from each leg's Kalshi ask plus the taker fee.
  - If no combination lands within 1.4x of the target, it shows the closest one and says so.
- **Bigger leg pool.** The NFL, NBA and college football picks files now include `parlay_pool`: every clean leg the refresh priced. On today's NFL slate that's about 224 legs, up from 44.
- **Chances per sport.**
  - NFL, NBA and college football use the same chance as the rest of the site (our blend).
  - La Liga and the Premier League use Kalshi's price nudged 10% toward the goals model, and it includes both sides of each market (for example, "Under 2.5 goals").
  - CDL has no Kalshi price for every bet type, so it uses the model's fair odds and labels them that way.
- **Sport tabs trimmed.** Performance, Models and Player history were removed from NFL, NBA and college football. They now sit under a single **Model performance** link in the top bar, next to Data status, Reference data and Pick tracker, with a sport picker on each page. Old bookmarks like `#/nba/performance` still open the right page.
- **"Our pick" box is smaller.** It now shows only the pick, the total and the market line. The small print about how the pick is blended and what the team model says on its own has been removed.
- **Fixes:**
  - A link to the NFL Kalshi page from inside the site opened college football. It now opens NFL.
  - The top bar no longer cuts off "La Liga" on laptop screens, and on phones the tool links wrap instead of being clipped.

## Verification (2026-12-20)
- `python -m pytest tests`: 147 passed (after merging v0.21.17, the Premier League). This includes tests/test_parlay_builder.js, which checks the search against brute force on random slates for every payout and leg count, the closest-payout fallback and each adapter. It also includes tests/test_parlay_pool.py and new shell tests.
- The site was served with `serve.command`, using today's data files from the published site. Pages were loaded in headless Chrome at 1440, 1280, 1100 and 390 px, in light and dark mode:
  - kalshi_picks.html, nba_kalshi.html, cfb_picks.html, cdl.html#parlay, laliga.html#parlay and epl.html#parlay: the builder rendered, and changing it to +500 with 3 legs gave exactly 3 legs paying +500 to +562.
  - Home page routes for every sport, including #/epl/parlay.
  - Home page routes: #/models, #/models/research, #/models/players, and the old #/nba/performance and #/cfb/players.
  - There were no script errors. The only failed requests were to ESPN, which is blocked in the cloud, so the game cards on Games & picks weren't rendered. The "Our pick" box was checked by rendering it directly.
- Until the next refresh writes `parlay_pool`, the published NFL file has only 44 props priced 50–62¢. Small payouts with many legs will show the "closest" note until then.
