"""v0.21.32 The cutoffs behind the result on every pick (v0.21.38: Best Pick, Lean or Pass).

There are two records. `sports` is about our pick to win, at any price. `main` is about the main
pick on the game cards: the same team at a price from -150 to +150 (game_results.py chooses it).
See MAIN below for how those did.

Writes model/confidence.json, which recommend.py and mixed_parlay.py read. The confidence in a pick is the chance
our own model gives the picked team (or the draw). No market price goes into it.

recommend.py decides the result. A Best Pick needs our own chance to reach MAIN_AT and to cover the
price and Kalshi's fee, in a sport whose past picks under that rule are proven (MAIN).

The cutoff in `sports` is the lowest confidence level from which every level up to the top hit at least
TARGET (2 in 3) of the time in past games the model had not seen. It says how likely a pick is to
hit. It does not say the price is worth paying.

HISTORY rows are (from, picks, hits): the side our model favoured, by the chance it gave.
Sources:
  NFL    walk-forward, 2022 to Dec 2026, refit weekly (project files: confidence-calls/).
  NBA    walk-forward, 2024-25 to Dec 2026, refit monthly (same folder).
  NCAAF  walk-forward, 2025 to Dec 12 2026, refit weekly (model-tuning-2026-12-14/cfb-r2,
         p_v3, the site's own team model). Only 44 of the games are bowls or playoff games.
  CDL    evaluation.calibration in cdl_results.json (894 series, 2024 to Dec 2026).
  SOCCER evaluation.all.calibration in epl_results.json and laliga_results.json, added together.
         Win, draw or loss, so few picks get to 60%. The files only have 10-point levels.

At any price, winner picks only. Our own data does not call spreads or totals well enough for a cutoff: on past
NFL lines its side of the spread won 51% (1,258 bets) and its side of the total 51% (1,286).

Run: python3 model/confidence.py   (also re-checked by tests/test_confidence.py)
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'confidence.json'
TARGET = 2 / 3

HISTORY = {
    'NFL': [(.50, 204, 99), (.55, 282, 169), (.60, 170, 100), (.65, 219, 137), (.70, 146, 113), (.75, 137, 104), (.80, 148, 111)],
    'NBA': [(.50, 541, 292), (.55, 472, 277), (.60, 449, 280), (.65, 392, 273), (.70, 360, 262), (.75, 266, 192), (.80, 403, 338)],
    'NCAAF': [(.50, 116, 62), (.55, 109, 53), (.60, 126, 80), (.65, 111, 67), (.70, 136, 109), (.75, 109, 88), (.80, 255, 218)],
    'CDL': [(.50, 131, 65), (.55, 122, 59), (.60, 121, 78), (.65, 114, 67), (.70, 98, 84), (.75, 97, 72), (.80, 211, 166)],
    'SOCCER': [(.50, 252, 146), (.60, 147, 102), (.70, 76, 66)],
}


# The main pick, from -150 to +150. "Take" is the Best Pick rule: our own chance for that bet is at least 60%
# and covers its price and fee. (take picks, take hits, other picks, other hits) on past games, with the
# winner when it cost 60c or less and otherwise the same team's spread priced closest to 60c.
#   NFL    2022 to Dec 2026, sportsbook prices.   NCAAF  2025 to Dec 12 2026, Kalshi prices.
#   NBA    Oct to Dec 21 2026, Kalshi prices.     CDL    2026, Kalshi prices, winners only.
# Prices for the spreads are worked out from the game's own market, not read from old Kalshi spreads.
# SOCCER has no old prices to test on. A sport gets Best Picks only once at least MAIN_MIN past ones
# hit MAIN_AT or better: at these prices the NBA model has not been good enough.
MAIN_AT, MAIN_MIN = 0.60, 100
MAIN = {
    'NFL': (479, 294, 827, 494),
    'NBA': (218, 115, 195, 110),
    'NCAAF': (282, 176, 680, 386),
    'CDL': (17, 9, 37, 24),
    'SOCCER': (0, 0, 0, 0),
}


def main_record(row) -> dict:
    take, hits, skip, skip_hits = row
    proven = take >= MAIN_MIN and hits / take >= MAIN_AT
    return dict(proven=proven, take=dict(picks=take, hits=hits), skip=dict(picks=skip, hits=skip_hits))


def cutoff(rows) -> float | None:
    """Lowest level from which every level hit at least TARGET, or None when even the top one did not."""
    best = None
    for level, n, hits in sorted(rows, reverse=True):
        if hits / n < TARGET:
            break
        best = level
    return best


def build() -> dict:
    sports = {}
    for sport, rows in HISTORY.items():
        at = cutoff(rows)
        take = [r for r in rows if at is not None and r[0] >= at]
        skip = [r for r in rows if r not in take]
        total = lambda rs: dict(picks=sum(r[1] for r in rs), hits=sum(r[2] for r in rs))
        sports[sport] = dict(take_at=at, take=total(take), skip=total(skip))
    return dict(schema_version=3, sports=sports, main_at=MAIN_AT, main_min=MAIN_MIN, main={s: main_record(r) for s, r in MAIN.items()})


def main() -> None:
    OUT.write_text(json.dumps(build(), indent=1) + '\n', encoding='utf-8')
    print('wrote', OUT)


if __name__ == '__main__':
    main()
