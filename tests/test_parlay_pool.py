"""v0.21.18 parlay builder pool (model/kalshi.parlay_pool)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))

import kalshi  # noqa: E402


def _leg(ticker, side, ask, bid, p, **kw):
    return dict(dict(ticker=ticker, side=side, label=f'{ticker} {side}', kind='prop', game='A @ B', game_key='g', ask=ask, bid=bid,
                     cost=ask + 0.01, model_prob=p, market_prob=None if bid is None else (ask + bid) / 2, open_interest=500, flags=[], why={'x': 1}), **kw)


def test_pool_keeps_one_side_per_contract_with_best_chance_per_cent():
    legs = [_leg('T1', 'yes', 0.40, 0.39, 0.41), _leg('T1', 'no', 0.61, 0.60, 0.59)]
    pool = kalshi.parlay_pool(legs)
    assert [(lg['ticker'], lg['side']) for lg in pool] == [('T1', 'yes')]  # .41/.40 beats .59/.61
    assert 'why' not in pool[0] and 'flags' not in pool[0]


def test_pool_drops_long_shots_wide_books_thin_books_and_flags():
    legs = [
        _leg('cheap', 'yes', 0.08, 0.07, 0.08),           # long shot: Kalshi's under-12c contracts hit less than priced
        _leg('wide', 'yes', 0.50, 0.40, 0.50),            # 10c book
        _leg('thin', 'yes', 0.50, 0.49, 0.50, open_interest=5),
        _leg('flag', 'yes', 0.50, 0.49, 0.50, flags=['Player listed Out.']),
        _leg('nobid', 'yes', 0.50, None, 0.50),
        _leg('cheapwide', 'yes', 0.15, 0.10, 0.13),       # 5c book on a 15c leg: a third of the price
        _leg('sure', 'yes', 0.94, 0.93, 0.95),            # over 90c
        _leg('good', 'no', 0.80, 0.79, 0.81),
    ]
    assert [lg['ticker'] for lg in kalshi.parlay_pool(legs, min_open_interest=50)] == ['good']


def test_pool_covers_every_price_band_per_game():
    legs = [_leg(f'T{i}', 'yes', round(0.12 + 0.01 * i, 2), round(0.11 + 0.01 * i, 2), round(0.12 + 0.01 * i, 2)) for i in range(79)]
    pool = kalshi.parlay_pool(legs)
    bands = {int(lg['ask'] / 0.05) for lg in pool}
    assert bands == {int(lg['ask'] / 0.05) for lg in legs}  # 12c to 90c all represented
    assert len(pool) <= 2 * len(bands)


def test_market_only_legs_keep_both_sides():
    # v0.21.35: with no model view (chance = Kalshi's mid), keep both sides so the pool has
    # underdog legs too, not just the favourite side of every contract.
    legs = [_leg('P1', 'yes', 0.26, 0.24, 0.25), _leg('P1', 'no', 0.76, 0.74, 0.75)]
    pool = kalshi.parlay_pool(legs)
    assert sorted((lg['ticker'], lg['side']) for lg in pool) == [('P1', 'no'), ('P1', 'yes')]
