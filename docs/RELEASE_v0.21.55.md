# v0.21.55: Today's parlay looks at every bet, and legs have similar odds

- **Why Today was nearly always NBA:** the parlay looked at our picks to win first and stopped as soon as two or more of them paid about 2x. Spreads, totals and player props were only a backup. The NBA has the most games, so 7 of the 9 parlays from Dec 23 to Dec 31 were NBA only. On Dec 31, 161 other usable bets were never compared.
- **Now every sport and every kind of bet is compared together:** winners, spreads, totals, player props and soccer. Each leg is ranked by Kalshi's own chance, moved at most 1 point towards ours, because none of our bigger edges on these bets has a winning record. Sets within 1 point of the best are as good as tied, and the one from the most sports is taken.
- **Legs have similar odds, on every parlay:** the best-paying leg's profit is at most 1.5 times the least-paying one's (-200 with -300), or 2 times (-200 with -400) when nothing closer pays about 2x. If nothing fits, there is no parlay. This covers Today, NFL, NBA, NCAAF, EPL, La Liga, CDL and the bigger-payout versions.
- **Bet Builder too:** "Build it for me" uses the same rule. When no such set pays the odds you typed, it still shows the best one and says the odds are further apart. Rate my bet is unchanged: it works from your own legs.
- **Today pays 1.98x to 2.27x,** like the other sections. It could pay as little as 1.85x before.
- **The card says what it was picked from,** by sport, and that it stays the same all day.
- **Lean or Pass on Today now goes by the price,** like every other parlay. The old "48 of 85" record belonged to the old rule.

Past games since August 2025, current models. It covers winners from three sports, NFL main spreads and NFL props; NBA and college spreads, totals and props were not in it:

| Rule | Parlays | Hit | The prices expected | Units after fees |
|---|---|---|---|---|
| Before (winners only, 1.85x to 2.27x) | 89 | 46 (52%) | 53% | -8.2 |
| Now | 103 | 54 (52%) | 50% | -2.4 |

The difference is well inside luck. No rule tested makes a parlay that clearly beats Kalshi's fees.

Files: `model/parlay.py`, `model/mixed_parlay.py`, `model/kalshi.py`, `model/recommend.py`, `model/daily_picks.py`, `model/nba_picks.py`, `model/cfb_picks.py`, `parlay_builder.js`, `today.js`, tests, all pages (version stamps 0.21.55).
