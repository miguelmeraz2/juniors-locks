"""v0.21.55 The search behind every parlay of the day: Today, and each sport's own page.

A parlay pays 2x: its legs' Kalshi prices multiply to 44c to 50.5c (1.98x to 2.27x). Among all the sets of legs
that do, it takes the one most likely to hit, with as many legs as that takes. There is no cap on legs, but none
costs more than 92c, so nine is the most that can fit.

Similar odds (junior, Dec 31): the leg with the best profit pays at most 1.5 times the profit of the one with the
least, such as -200 with -300. When no set does that, up to 2 times (-200 with -400). A set like -126 with -1000
(8 times) is never made: without a set inside 2 times there is no parlay from those legs.

One leg per game, so the legs don't depend on each other. With same_game=True (a single game left) the legs
share the game: one per player, and at most one on the result or total. Those move together, so the chance
shown for them is rough.
"""
from __future__ import annotations

import math

PRICE = (0.44, 0.505)         # price of all legs together
SIMILAR = (1.5, 2.0)          # most the best-paying leg's profit can be, as a multiple of the least-paying one's
LEG_PRICE = (0.50, 0.92)
STEP = 0.001                  # price grid of the search, on a log scale (0.1%)


def r4(x):
    return None if x is None else round(float(x), 4)


def game_of(leg: dict) -> str:
    return leg.get('game_key') or leg.get('key') or leg['game']


def slot(leg: dict) -> tuple:
    """What a leg is about inside one game: a player, or the game's result or total."""
    return ('player', leg.get('player')) if leg.get('kind') == 'prop' else ('game',)


def profit(ask: float) -> float:
    """What $1 on a leg wins at this price: 50c wins $1 (+100), 75c wins 33c (-300)."""
    return (1 - ask) / ask


def odds_gap(legs: list[dict]) -> float:
    """How far apart the legs' odds are: the biggest profit over the smallest (1 = the same odds)."""
    p = [profit(x['ask']) for x in legs]
    return max(p) / min(p)


def windows(asks: list[float], similar: float):
    """Every widest price range (low, high) whose legs all have similar odds."""
    asks, last = sorted(set(asks)), 0
    for low in asks:
        high = max(a for a in asks if a >= low and profit(low) <= similar * profit(a) + 1e-9)
        if high > last:
            yield low, high
            last = high


def search(legs: list[dict], price: tuple[float, float], same_game: bool, mix: bool) -> list[tuple]:
    """The best sets inside `price`, one for each total price (and, with mix, each group of sports)."""
    groups = {}
    for x in legs:
        kept = groups.setdefault(slot(x) if same_game else game_of(x), {})
        old = kept.get(x['ask'])   # two bets on one game at one price: only the likelier can be the best leg
        if old is None or (x['model_prob'], -x['cost']) > (old['model_prob'], -old['cost']):
            kept[x['ask']] = x
    low, high = math.log(price[0]) - 1e-9, math.log(price[1]) + 1e-9
    # (price step, 0/1/2+ legs, sports) -> (chance, minus the cost, price, legs), all as logs; the best set for each.
    none = frozenset()
    best = {(0, 0, none): (0.0, 0.0, 0.0, ())}
    for group in groups.values():
        new = dict(best)
        for (_, n, sports), (lp, lc, la, chosen) in best.items():
            for x in group.values():
                a = la + math.log(x['ask'])
                if a < low:
                    continue
                key = (round(-a / STEP), min(n + 1, 2), sports | {x['sport']} if mix else none)
                cand = (lp + math.log(x['model_prob']), lc - math.log(x['cost']), a, chosen + (x,))
                if key not in new or cand[:2] > new[key][:2]:
                    new[key] = cand
        best = new
    return [v for (_, n, _), v in best.items() if n == 2 and low <= v[2] <= high]


def choose(legs: list[dict], price: tuple[float, float] = PRICE, same_game: bool = False, mix: float | None = None) -> list[dict] | None:
    """The set of two or more legs with similar odds most likely to hit whose price is inside `price`, or None.
    mix: among sets within this much chance of the best one, take the one from the most sports."""
    legs = [x for x in legs if 0 < x['ask'] < 1 and x['cost'] > 0 and 0 < x['model_prob'] < 1]
    for similar in SIMILAR:
        fits = [v for low, high in windows([x['ask'] for x in legs], similar)
                for v in search([x for x in legs if low <= x['ask'] <= high], price, same_game, mix is not None)]
        if fits and mix is not None:
            least = max(math.exp(v[0]) for v in fits) - mix - 1e-9
            return list(max((v for v in fits if math.exp(v[0]) >= least), key=lambda v: (len({x['sport'] for x in v[3]}), *v[:2]))[3])
        if fits:
            return list(max(fits, key=lambda v: v[:2])[3])
    return None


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
