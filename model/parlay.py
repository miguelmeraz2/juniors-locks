"""v0.21.54 The search behind every parlay of the day: Today, and each sport's own page.

A parlay pays 2x: its legs' Kalshi prices multiply to 44c to 50.5c (1.98x to 2.27x). Among all the sets of legs
that do, it takes the one most likely to hit, with as many legs as that takes. There is no cap on legs, but none
costs more than 92c, so nine is the most that can fit.
Today's parlay of our own picks to win keeps the range it was tested at, 44c to 54c (1.85x to 2.27x): on the same
85 days it hit 48 times there and about broke even, and 39 of 84 times from 44c to 50.5c, a loss of 12 units.

One leg per game, so the legs don't depend on each other. With same_game=True (a single game left) the legs
share the game: one per player, and at most one on the result or total. Those move together, so the chance
shown for them is rough.
"""
from __future__ import annotations

import math

PRICE = (0.44, 0.505)         # price of all legs together
TESTED_PRICE = (0.44, 0.54)   # the same for Today's parlay of our own picks to win
LEG_PRICE = (0.50, 0.92)
STEP = 0.001                  # price grid of the search, on a log scale (0.1%)


def r4(x):
    return None if x is None else round(float(x), 4)


def game_of(leg: dict) -> str:
    return leg.get('game_key') or leg.get('key') or leg['game']


def slot(leg: dict) -> tuple:
    """What a leg is about inside one game: a player, or the game's result or total."""
    return ('player', leg.get('player')) if leg.get('kind') == 'prop' else ('game',)


def choose(legs: list[dict], price: tuple[float, float] = PRICE, same_game: bool = False) -> list[dict] | None:
    """The set of two or more legs most likely to hit whose price is inside `price`, or None."""
    groups = {}
    for x in legs:
        if 0 < x['ask'] < 1 and x['cost'] > 0 and 0 < x['model_prob'] < 1:
            groups.setdefault(slot(x) if same_game else game_of(x), []).append(x)
    low, high = math.log(price[0]) - 1e-9, math.log(price[1]) + 1e-9
    # (price step, 0/1/2+ legs) -> (chance, minus the cost, price, legs), all as logs; the best set for each.
    best = {(0, 0): (0.0, 0.0, 0.0, ())}
    for group in groups.values():
        new = dict(best)
        for (_, n), (lp, lc, la, chosen) in best.items():
            for x in group:
                a = la + math.log(x['ask'])
                if a < low:
                    continue
                key = (round(-a / STEP), min(n + 1, 2))
                cand = (lp + math.log(x['model_prob']), lc - math.log(x['cost']), a, chosen + (x,))
                if key not in new or cand[:2] > new[key][:2]:
                    new[key] = cand
        best = new
    fits = [v for (_, n), v in best.items() if n == 2 and low <= v[2] <= high]
    return list(max(fits, key=lambda v: v[:2])[3]) if fits else None


def widen(pools: list[list[dict]], day, price: tuple[float, float] = PRICE, days: int = 4) -> list[dict] | None:
    """The first game day's parlay, from the first pool that makes one. When that day can't make one from any
    pool, the next game days are added one at a time."""
    for last in sorted({day(x) for legs in pools for x in legs})[:days]:
        for legs in pools:
            found = choose([x for x in legs if day(x) <= last], price)
            if found:
                return found
    return None


def numbers(legs: list[dict]) -> dict:
    """The combined chance, price and payout of a set of legs."""
    prob, price, cost = (math.prod(x[k] for x in legs) for k in ('model_prob', 'ask', 'cost'))
    market = [x.get('market_prob') for x in legs]
    return dict(combined_model_prob=r4(prob), combined_market_prob=None if None in market else r4(math.prod(market)),
                price_product=r4(price), price_with_fees=r4(cost), payout_multiple=r4(1 / price), ev_per_dollar=r4(prob / cost - 1))
