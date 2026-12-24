"""v0.21.38: Kalshi prices after fees (synthetic markets, no network)."""
import copy
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import cloud  # noqa: E402
import kalshi_prices as K  # noqa: E402

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
AT = '2026-12-24T19:00:00+00:00'


def event(state='pre', date='2026-12-25T01:15Z'):
    side = lambda ha, name, ab, loc: dict(homeAway=ha, team=dict(displayName=name, abbreviation=ab, location=loc))
    return dict(id=1, date=date, status=dict(type=dict(state=state)), competitions=[dict(competitors=[
        side('home', 'Philadelphia Eagles', 'PHI', 'Philadelphia'), side('away', 'Houston Texans', 'HOU', 'Houston')])])


def mk(series, suffix, label, ask, no_ask, strike=None, size='500', bid_size='500', game='26DEC24HOUPHI'):
    return dict(event_ticker=f'{series}-{game}', ticker=f'{series}-{game}-{suffix}', yes_sub_title=label, status='active',
                yes_ask_dollars=ask, no_ask_dollars=no_ask, yes_ask_size_fp=size, yes_bid_size_fp=bid_size, floor_strike=strike)


def attached(spread=None, total=None):
    games = K.parse_schedule(dict(events=[event()]), 'NFL', NOW)
    raw = dict(moneyline=[mk('KXNFLGAME', 'HOU', 'Houston', '0.7300', '0.2800'), mk('KXNFLGAME', 'PHI', 'Philadelphia', '0.2800', '0.7300')],
               spread=spread or [], total=total or [])
    un = K.attach(games, raw, dict.fromkeys(K.KINDS, 1.0), dict.fromkeys(K.KINDS, AT))
    return games[0], un


def test_odds_include_the_fee():
    g, un = attached()
    row = g['markets']['moneyline']['rows'][0]
    # 73c: fee for 10 contracts = ceil(0.07*10*.73*.27*100)=14c -> 1.4c each; pay 74.4c to win 25.6c
    assert (row['away']['fee'], row['away']['odds'], row['away']['odds_before_fee']) == (0.014, -291, -270)
    assert row['home']['odds'] > 0 and un == []
    assert g['markets']['moneyline']['retrieved_at'] == AT and g['markets']['moneyline']['source'] == 'Kalshi'


def test_spread_sides_and_signs():
    g, _ = attached(spread=[mk('KXNFLSPREAD', 'HOU7', 'Houston wins by over 6.5 points', '0.5200', '0.5000', 6.5),
                            mk('KXNFLSPREAD', 'PHI4', 'Philadelphia wins by over 3.5 points', '0.1500', '0.8700', 3.5)])
    a, b = g['markets']['spread']['rows']
    assert a['line'] == -3.5 and a['home']['ask'] == 0.15 and a['away']['ask'] == 0.87      # PHI -3.5 / HOU +3.5
    assert b['line'] == 6.5 and b['away']['ask'] == 0.52 and b['home']['ask'] == 0.50       # HOU -6.5 / PHI +6.5


def test_total_missing_seller_thin_book_and_far_lines():
    g, _ = attached(total=[mk('KXNFLTOTAL', '36', 'Over 35.5 points', '0.5100', '1.0000', 35.5, size='3'),
                           mk('KXNFLTOTAL', '80', 'Over 79.5 points', '0.0100', '1.0000', 79.5)])
    rows = g['markets']['total']['rows']
    assert len(rows) == 1 and rows[0]['under'] is None and rows[0]['over']['thin'] is True


def test_started_games_and_wrong_dates_are_left_out():
    assert K.parse_schedule(dict(events=[event('in')]), 'NFL', NOW) == []
    assert K.parse_schedule(dict(events=[event(date='2026-12-24T11:00Z')]), 'NFL', NOW) == []
    games = K.parse_schedule(dict(events=[event()]), 'NFL', NOW)
    raw = dict(moneyline=[mk('KXNFLGAME', t, l, '0.5', '0.5', game='26DEC23HOUPHI') for t, l in (('HOU', 'Houston'), ('PHI', 'Philadelphia'))])
    assert K.attach(games, raw, dict(moneyline=1.0), dict(moneyline=AT)) == ['26DEC23HOUPHI']
    assert games[0]['markets'] == {}


def test_american_odds():
    assert [K.american(x) for x in (0.5, 0.52, 0.4, 0, 1)] == [100, -108, 150, None, None]


def test_validate_refuses_bad_prices():
    d = dict(schema_version=1, generated_at=AT, games=[attached()[0]], errors=[], unmatched=[])
    assert K.validate(d)['prices'] == 2
    bad = copy.deepcopy(d); bad['games'][0]['markets']['moneyline']['retrieved_at'] = None
    with pytest.raises(ValueError):
        K.validate(bad)
    bad = copy.deepcopy(d); bad['games'][0]['markets']['moneyline']['rows'][0]['home']['odds'] = 12
    with pytest.raises(ValueError):
        K.validate(bad)


def test_refreshed_with_the_other_prices():
    assert 'kalshi-prices' in cloud.plan('quick')


def test_js_filter():
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    code = """
const P=require('./kalshi_prices.js'),a=require('assert');
const p=(ask,odds)=>({ask,odds,fee:.02});
const box={rows:[{line:3.5,away:p(.6,-163),home:p(.42,127)},{line:4.5,away:p(.52,-117),home:p(.5,-108)},{line:6.5,away:p(.45,113),home:null}]};
a.deepEqual(P.rows(box,'spread',false).length,3);
a.deepEqual(P.rows(box,'spread',true).map(r=>r.line),[4.5,6.5]);
a.deepEqual(P.rows(undefined,'total',true),[]);
a.deepEqual(P.closest(box.rows,'spread',2).map(r=>r.line),[3.5,4.5]);
a.equal(P.isNear({odds:-120}),true);a.equal(P.isNear({odds:-121}),false);a.equal(P.isNear(null),false);
a.equal(P.signed(-3.5),'−3.5');a.equal(P.odds(100),'+100');
"""
    r = subprocess.run([node, '-e', code], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
