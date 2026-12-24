"""v0.21.10: checks for the Pick tracker, bet sizing and line-move logic (offline, no network)."""
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import tracker as T  # noqa: E402

AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
KICK = '2026-12-15T01:15:00+00:00'


def leg(ticker, side='yes', ask=0.45, p=0.5, starts=KICK, **kw):
    fee = 0.02
    return dict(ticker=ticker, side=side, ask=ask, fee=fee, cost=round(ask + fee, 4), model_prob=p, market_prob=ask,
                edge=round(p - ask - fee, 4), label=ticker, game='PIT @ JAX', kind='total', sport='nfl', starts=starts,
                date='2026-12-14', **kw)


def picks_file(tmp, name='daily_picks_results.json', **kw):
    d = dict(schema_version=1, date='2026-12-14', kalshi_retrieved_at='2026-12-14T11:00:00+00:00', best_plays=[],
             games=[], picks=[])
    d.update(kw)
    (tmp / name).write_text(json.dumps(d))
    return d


def market(result=None, sv=None, status='finalized', **kw):
    m = dict(status=status, result=result or '', **kw)
    if sv is not None:
        m['settlement_value_dollars'] = sv
    return m


def no_candles(*_):
    return []


def test_kelly_and_caps():
    assert T.kelly_fraction(0.5, 0.5) == 0
    assert T.kelly_fraction(0.4, 0.5) == 0
    assert T.kelly_fraction(0.6, 0.5) == pytest.approx(0.2)
    assert T.suggested_share(0.6, 0.5) == pytest.approx(0.02)          # quarter Kelly 5% -> capped at 2%
    assert T.suggested_share(0.52, 0.5) == pytest.approx(0.25 * 0.04)  # 1%
    assert T.suggested_share(0.9, 0.5, parlay=True) == pytest.approx(0.005)
    assert T.suggested_share(0.5, 1.0) == 0 and T.suggested_share(None, 0.5) == 0


def test_js_sizing_matches_python():
    js = (ROOT / 'extras.js').read_text()
    for name, val in (('KELLY_FRACTION', T.KELLY_FRACTION), ('MAX_SINGLE', T.MAX_SINGLE),
                      ('PARLAY_KELLY_FRACTION', T.PARLAY_KELLY_FRACTION), ('MAX_PARLAY', T.MAX_PARLAY),
                      ('MAX_GAME', T.MAX_GAME)):
        m = re.search(rf'const {name} = ([0-9.]+);', js)
        assert m and float(m.group(1)) == val, name
    assert re.search(r'const TOP_EDGES = (\d+);', (ROOT / 'slate.js').read_text()).group(1) == str(T.TOP_MODEL_PICKS)


def test_model_picks_mirror_the_table():
    games = [dict(best_leg=leg(f'T{i}') | dict(edge=e), flags=[]) for i, e in enumerate((0.01, 0.05, -0.01, 0.03, 0.02, 0.04))]
    games.append(dict(best_leg=leg('FLAG') | dict(edge=0.2), flags=['QB change']))
    got = [x['ticker'] for x in T.model_picks(dict(games=games))]
    assert got == ['T1', 'T5', 'T3', 'T4']
    assert [x['ticker'] for x in T.model_picks(dict(top_picks=[leg('A'), leg('B')], games=games))] == ['A', 'B']


def test_records_once_and_skips_started_games(tmp_path):
    picks_file(tmp_path, best_plays=[leg('A'), leg('LIVE', starts='2026-12-14T10:00:00+00:00')],
               games=[dict(best_leg=leg('A'), flags=[])],
               parlay=dict(name='Parlay of the day', legs=[leg('A'), leg('B', 'no', 0.6, 0.65)], combined_model_prob=0.325,
                           price_with_fees=0.279, price_product=0.27))
    fetch = lambda t: market(status='active', yes_ask_dollars='0.45', no_ask_dollars='0.57')
    d = T.build(tmp_path, None, fetch=fetch, candles=no_candles, at=AT)
    cats = sorted((e['category'], e.get('ticker')) for e in d['ledger'])
    assert cats == [('best_play', 'A'), ('model_pick', 'A'), ('parlay', None)]
    # A later run with a new price for A must not re-record or change it.
    picks_file(tmp_path, best_plays=[leg('A', ask=0.40)], games=[dict(best_leg=leg('A', ask=0.40), flags=[])])
    d2 = T.build(tmp_path, d, fetch=fetch, candles=no_candles, at=AT + timedelta(hours=1))
    assert d2['added'] == 0 and len(d2['ledger']) == 3
    assert {e['ask'] for e in d2['ledger'] if e.get('ticker') == 'A'} == {0.45}
    T.validate(d2, d)
    assert d['summary']['overall']['picks'] == 1  # A counts once overall


def test_nba_legs_without_starts_use_occurs(tmp_path):
    lg = leg('N1', starts=None)
    lg.pop('starts')
    lg.pop('sport')
    lg['occurs'] = '2026-12-14T11:30:00Z'  # started 08:30, before the file was read at 11:00
    picks_file(tmp_path, 'nba_picks_results.json', top_picks=[lg])
    d = T.build(tmp_path, None, fetch=lambda t: market(status='active'), candles=no_candles, at=AT)
    assert d['ledger'] == []
    lg['occurs'] = '2026-12-15T03:30:00Z'
    picks_file(tmp_path, 'nba_picks_results.json', top_picks=[lg])
    d = T.build(tmp_path, None, fetch=lambda t: market(status='active'), candles=no_candles, at=AT)
    assert [(e['sport'], e['category']) for e in d['ledger']] == [('nba', 'model_pick')]


def test_grading_singles_parlays_and_voids(tmp_path):
    picks_file(tmp_path, best_plays=[leg('W'), leg('L', 'no'), leg('V')],
               parlay=dict(name='P', legs=[leg('W'), leg('L', 'no')], combined_model_prob=0.25, price_with_fees=0.22))
    results = {'W': market('yes'), 'L': market('yes'), 'V': market('', sv='0.4700')}
    d = T.build(tmp_path, None, fetch=lambda t: results[t], candles=no_candles, at=AT)
    by = {e.get('ticker') or 'parlay': e for e in d['ledger']}
    assert by['W']['result'] == 'won' and by['W']['payout'] == 1
    assert by['L']['result'] == 'lost' and by['L']['payout'] == 0
    assert by['V']['result'] == 'void' and by['V']['payout'] == pytest.approx(0.47)
    assert by['parlay']['result'] == 'lost'
    s = d['summary']['overall']
    assert (s['won'], s['lost'], s['void']) == (1, 1, 1)
    assert s['flat_profit'] == pytest.approx(1 / 0.47 - 1 - 1 + 0.47 / 0.47 - 1, abs=1e-3)
    assert s['win_rate'] == 0.5


def test_unsettled_and_unreachable_stay_pending(tmp_path):
    picks_file(tmp_path, best_plays=[leg('A'), leg('B')])
    def fetch(t):
        if t == 'B':
            raise RuntimeError('429')
        return market(status='closed', result='')
    d = T.build(tmp_path, None, fetch=fetch, candles=no_candles, at=AT)
    assert {e['result'] for e in d['ledger']} == {'pending'}
    assert d['errors'] and d['notes']


def test_validate_refuses_lost_or_edited_picks(tmp_path):
    picks_file(tmp_path, best_plays=[leg('A'), leg('B')])
    d = T.build(tmp_path, None, fetch=lambda t: market('yes'), candles=no_candles, at=AT)
    shorter = dict(d, ledger=d['ledger'][:1])
    with pytest.raises(ValueError, match='lost'):
        T.validate(shorter, d)
    edited = json.loads(json.dumps(d))
    edited['ledger'][0]['ask'] = 0.30
    with pytest.raises(ValueError, match='changed'):
        T.validate(edited, d)
    flipped = json.loads(json.dumps(d))
    flipped['ledger'][0]['result'] = 'lost'
    with pytest.raises(ValueError, match='result'):
        T.validate(flipped, d)


def test_line_move_direction(tmp_path):
    base = leg('A', p=0.55, ask=0.45)
    toward = T.move_entry(base, 0.50, None, 0.45, 'x', AT)
    away = T.move_entry(base, 0.40, None, 0.45, 'x', AT)
    small = T.move_entry(base, 0.46, 0.44, None, None, AT)
    assert toward['direction'] == 'toward' and toward['move'] == pytest.approx(0.05)
    assert away['direction'] == 'away'
    assert small['direction'] is None and small['since'] == '24h'
    # A side the model is against: price rising means the market moves away from the model.
    against = T.move_entry(leg('B', p=0.40, ask=0.45), 0.50, None, 0.45, 'x', AT)
    assert against['direction'] == 'away'


def test_line_moves_use_candles_and_ledger(tmp_path):
    picks_file(tmp_path, best_plays=[leg('A', p=0.55)])
    start = int((AT - timedelta(hours=24)).timestamp())
    cs = [dict(end_period_ts=start - 3600, yes_ask=dict(close_dollars='0.40'), yes_bid=dict(close_dollars='0.38')),
          dict(end_period_ts=start, yes_ask=dict(close_dollars='0.41'), yes_bid=dict(close_dollars='0.39')),
          dict(end_period_ts=start + 7200, yes_ask=dict(close_dollars='0.44'), yes_bid=dict(close_dollars='0.42'))]
    fetch = lambda t: market(status='active', yes_ask_dollars='0.50', no_ask_dollars='0.52', yes_bid_dollars='0.48')
    d = T.build(tmp_path, None, fetch=fetch, candles=lambda *a: cs, at=AT)
    m = d['line_moves'][0]
    assert m['price_24h'] == pytest.approx(0.41) and m['price_first'] == 0.45 and m['price_now'] == 0.5
    assert m['since'] == 'pick' and m['direction'] == 'toward'
    assert T.side_price(dict(yes_bid_dollars='0.48'), 'no') == pytest.approx(0.52)


def test_refresh_all_lists_tracker_last():
    src = (ROOT / 'model' / 'refresh_all.py').read_text()
    jobs = re.findall(r"'([a-z0-9-]+)'\s*:\s*\(", re.search(r'^JOBS\s*=\s*\{(.*?)\}\s*$', src, re.M | re.S).group(1))
    assert jobs[-3:] == ['picks-tracker', 'picks-calls', 'picks-performance']
    assert "'picks-tracker':('tracker.py','tracker_results.json')" in src


def test_shipped_record_is_valid():
    p = ROOT / 'model' / 'tracker_results.json'
    if not p.exists():
        pytest.skip('no shipped record')
    d = json.loads(p.read_text())
    T.validate(d)
    assert all(e['result'] in ('won', 'lost', 'void', 'pending') for e in d['ledger'])
