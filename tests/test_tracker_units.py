"""v0.21.25: units by time span (last 7 days, 2 weeks, 30 days, all recorded) per sport."""
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import tracker as T  # noqa: E402

AT = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)  # 21 Dec, noon Pacific


def pick(i, date, sport='nfl', result='won', cost=0.5, payout=None, category='model_pick', **kw):
    if payout is None:
        payout = {'won': 1.0, 'lost': 0.0, 'void': 0.5, 'pending': None}[result]
    return dict(id=f'p{i}', date=date, sport=sport, category=category, ticker=f'T{i}', side='yes', cost=cost,
                model_prob=0.6, result=result, payout=payout, recorded_at=date + 'T10:00:00+00:00', **kw)


def test_spans_split_by_date_and_sport():
    ledger = [
        pick(1, '2026-12-21'),                        # today: +1u
        pick(2, '2026-12-15', result='lost'),         # day 7 of 7: -1u
        pick(3, '2026-12-14'),                        # just outside 7 days, inside 14: +1u
        pick(4, '2026-11-22', result='lost'),         # day 30 of 30: -1u
        pick(5, '2026-11-21'),                        # outside 30 days: +1u
        pick(6, '2026-12-20', sport='nba', cost=0.25),  # +3u
        pick(7, '2026-12-20', sport='nba', result='pending'),
    ]
    u = T.units(ledger, AT)
    assert u['through'] == '2026-12-21'
    assert [s['key'] for s in u['spans']] == ['7d', '14d', '30d', 'all']
    nfl = u['by_sport']['nfl']
    assert nfl['7d']['total']['units'] == 0.0 and nfl['7d']['total']['settled'] == 2
    assert nfl['14d']['total']['units'] == 1.0
    assert nfl['30d']['total']['units'] == 0.0
    assert nfl['all']['total']['units'] == 1.0 and nfl['all']['total']['won'] == 3
    nba = u['by_sport']['nba']['7d']['total']
    assert nba['units'] == 3.0 and nba['pending'] == 1 and nba['roi'] == 3.0
    assert u['by_sport']['all']['7d']['total']['units'] == 3.0
    assert u['spans'][-1]['since'] == '2026-11-21'


def test_singles_once_parlay_repicks_not_counted_and_days():
    ledger = [
        pick(1, '2026-12-20'),
        dict(pick(1, '2026-12-20', category='best_play'), id='p1b'),  # same bet in two lists: counted once
        pick(2, '2026-12-20', category='parlay', cost=0.2, name='Card A', legs=[]),  # +4u
        pick(3, '2026-12-20', category='parlay', cost=0.2, result='lost', name='Card A', legs=[], repeat_of='p2'),
        pick(4, '2026-12-19', result='void', cost=0.5),  # payout 0.5 at cost 0.5 -> 0u
    ]
    t = T.units(ledger, AT)['by_sport']['nfl']
    assert t['7d']['singles']['picks'] == 2 and t['7d']['singles']['units'] == 1.0
    assert t['7d']['parlays']['picks'] == 1 and t['7d']['parlays']['units'] == 4.0
    assert t['7d']['total']['units'] == 5.0 and t['7d']['total']['void'] == 1
    assert t['days'] == [dict(date='2026-12-19', units=0.0, settled=1, pending=0),
                         dict(date='2026-12-20', units=5.0, settled=2, pending=0)]


def test_empty_ledger():
    u = T.units([], AT)
    assert u['by_sport']['all']['all']['total']['units'] == 0.0
    assert u['by_sport']['all']['7d']['total']['roi'] is None


def test_performance_page_loads_the_units_panel():
    s = (ROOT / 'performance.html').read_text(encoding='utf-8')
    assert 'id="units"' in s and 'src="units.js?v=' in s
    assert s.index('id="units"') < s.index('id="historical"')  # units sit at the top of the page
    js = (ROOT / 'units.js').read_text(encoding='utf-8')
    assert 'model/tracker_results.json' in js
