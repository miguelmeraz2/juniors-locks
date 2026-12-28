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


def test_bet_menu_keeps_every_clean_leg_as_compact_rows(tmp_path):
    # v0.21.52: Rate my bet lists every contract, both sides, long shots and flagged legs included
    # (the page warns about them), but not started games, in its own file so the picks file does not grow.
    legs = [_leg('A', 'yes', 0.40, 0.39, 0.41, url='u1', player='P One'), _leg('A', 'no', 0.61, 0.60, 0.59, url='u1', player='P One'),
            _leg('cheap', 'yes', 0.05, 0.04, 0.05, url='u1'), _leg('B', 'yes', 0.50, 0.49, 0.5, kind='spread', game='C @ D', game_key='h', url='u2'),
            _leg('flag', 'yes', 0.50, 0.49, 0.50, flags=['Player listed Out.']), _leg('dust', 'yes', 0.01, 0.01, 0.01),
            _leg('thin', 'yes', 0.50, 0.49, 0.50, open_interest=5), _leg('A', 'yes', 0.40, 0.39, 0.41)]
    m = kalshi.bet_menu(legs, 'nba', '2026-12-28T00:00:00+00:00', min_open_interest=50)
    rows = [dict(zip(m['fields'], r)) for r in m['legs']]
    assert sorted((r['ticker'], r['side']) for r in rows) == [('A', 'no'), ('A', 'yes'), ('B', 'yes'), ('cheap', 'yes'), ('flag', 'yes'), ('thin', 'yes')]
    assert {r['ticker']: r['flag'] for r in rows if r['flag']} == {'flag': 'Player listed Out.', 'thin': 'Thin market: few contracts open.'}
    assert not any(r['ticker'] == 'gone' for r in [dict(zip(m['fields'], x)) for x in kalshi.bet_menu([_leg('gone', 'yes', .5, .49, .5, flags=['started'])], 'nba', 'x')['legs']])
    assert m['games'] == [['g', 'A @ B', None], ['h', 'C @ D', None]]
    a = next(r for r in rows if r['ticker'] == 'A' and r['side'] == 'yes')
    assert a['kind'] == 1 and m['urls'][a['url']] == 'u1' and a['player'] == 'P One' and a['model_prob'] == 0.41
    assert a['model_alone'] is None  # no model_raw: no model of its own
    assert kalshi.bet_menu([_leg('M', 'no', 0.4, 0.39, 0.41, model_raw=0.45)], 'nfl', 'x')['legs'][0][-3] == 0.45
    assert next(r for r in rows if r['ticker'] == 'B')['kind'] == 0
    out = dict(x=1, bet_menu=m)
    kalshi.write_menu(out, tmp_path / 'nba_menu_results.json')
    assert out == dict(x=1)
    import json
    assert json.loads((tmp_path / 'nba_menu_results.json').read_text()) == m


def test_refresh_keeps_the_menu_files():
    # v0.21.53: refresh_all runs each job in a staging folder and copied back only its main file,
    # so the menu files never reached the site. Each picks job lists the menu it writes.
    import fnmatch
    import cloud
    import refresh_all
    for job, extras in refresh_all.EXTRA_OUTPUTS.items():
        src = (ROOT / 'model' / refresh_all.JOBS[job][0]).read_text()
        for name in extras:
            assert f"'{name}'" in src, (job, name)
            assert any(fnmatch.fnmatch('model/' + name, g) for g in cloud.DATA_GLOBS), name
    assert set(refresh_all.EXTRA_OUTPUTS) == {'picks-daily', 'picks-nba', 'picks-cfb'}


def test_menu_covers_the_next_days():
    # v0.21.53: a Sunday NFL file's menu also lists Monday night (junior searched Malik Nabers, whose
    # Giants played Monday, and found nothing).
    snap = {'markets': [{'date': d} for d in ('2026-12-27', '2026-12-28', '2026-12-31', '2027-01-04')]}
    assert kalshi.menu_dates(snap, '2026-12-27', 7) == ['2026-12-28', '2026-12-31']
    a = kalshi.bet_menu([_leg('A', 'yes', 0.5, 0.49, 0.5, game_key='nfl:2026-12-27:JACDAL', url='u1')], 'nfl', 'x')
    b = kalshi.bet_menu([_leg('N', 'yes', 0.4, 0.39, 0.4, game_key='nfl:2026-12-28:NYGDET', url='u2'),
                         _leg('A', 'yes', 0.5, 0.49, 0.5, game_key='nfl:2026-12-27:JACDAL', url='u1')], 'nfl', 'x')
    m = kalshi.merge_menus([a, b, None])
    rows = [dict(zip(m['fields'], r)) for r in m['legs']]
    assert [r['ticker'] for r in rows] == ['A', 'N']
    assert [m['games'][r['game']][0] for r in rows] == ['nfl:2026-12-27:JACDAL', 'nfl:2026-12-28:NYGDET']
    assert [m['urls'][r['url']] for r in rows] == ['u1', 'u2']
    assert m['dates'] == ['2026-12-27', '2026-12-28']
    assert kalshi.merge_menus([None]) is None
