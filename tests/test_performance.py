"""v0.21.41: the call log, picks saved in time, and the Performance page's numbers (offline, made-up games)."""
import copy
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import call_log as C  # noqa: E402
import performance as P  # noqa: E402
import refresh_all  # noqa: E402
import tracker as T  # noqa: E402

START = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
AT = START - timedelta(hours=30)


def game(call='lean', ticker='KX-A', ask=0.5, key='nfl:2026-12-27:AAA@BBB', start=START, **kw):
    pick = ticker and dict(market='spread', side='yes', label='BBB −3', ticker=ticker, url='u', ask=ask, fee=0.02, chance=0.55, own=0.62, market_prob=0.5)
    return dict(dict(key=key, sport='nfl', date='2026-12-27', start=T.iso(start), away='AAA', home='BBB', call=call, reason='r', pick=pick or None), **kw)


def write(root, games=(), at=AT, props=(), name='recommendations_results.json'):
    (root / name).write_text(json.dumps(dict(schema_version=1, generated_at=T.iso(at), games=list(games), props=list(props))))


def open_market(t):
    return dict(status='active', yes_ask_dollars='0.55', yes_bid_dollars='0.53')


def won(t):
    return dict(status='finalized', result='yes')


def closing(ticker, start, end, minutes=60):
    return [dict(end_period_ts=int(end.timestamp()) - 60, yes_ask=dict(close_dollars='0.58'), yes_bid=dict(close_dollars='0.56'))]


def log(root, old, at, fetch=open_market):
    d = C.build(root, old, fetch=fetch, candles=closing, at=at)
    C.validate(d, old)
    return d


def test_first_call_and_every_change_are_kept_with_their_price(tmp_path):
    write(tmp_path, [game('lean', ask=0.5)])
    a = log(tmp_path, None, AT)
    write(tmp_path, [game('lean', ask=0.53)], AT + timedelta(hours=1))
    b = log(tmp_path, a, AT + timedelta(hours=1))
    assert b['saved'] == 0 and b['log'] == a['log'] or b['log'][0]['calls'] == a['log'][0]['calls']   # only the price moved
    write(tmp_path, [game('best', ask=0.55)], AT + timedelta(hours=2))
    c = log(tmp_path, b, AT + timedelta(hours=2))
    write(tmp_path, [game('pass', ask=0.61)], AT + timedelta(hours=3))
    d = log(tmp_path, c, AT + timedelta(hours=3))
    e = d['log'][0]
    assert [(x['call'], x['bet']['ask']) for x in e['calls']] == [('lean', 0.5), ('best', 0.55), ('pass', 0.61)]
    assert e['counts']['call'] == 'best' and e['counts']['ask'] == 0.55       # the first Best Pick, even though it later became a Pass


def test_nothing_is_saved_or_changed_once_the_game_starts(tmp_path):
    write(tmp_path, [game('best')])
    assert log(tmp_path, None, START)['log'] == []                            # a file from before, read too late
    assert log(tmp_path, None, START + timedelta(hours=1))['log'] == []
    write(tmp_path, [game('best', started=True)])
    assert log(tmp_path, None, AT)['log'] == []
    write(tmp_path, [game('lean')])
    a = log(tmp_path, None, AT)
    write(tmp_path, [game('best', ask=0.3)], START + timedelta(minutes=5))
    b = log(tmp_path, a, START + timedelta(minutes=5))
    assert b['log'][0]['calls'] == a['log'][0]['calls'] and b['log'][0]['counts']['close_price'] == 0.58
    # The start in the file moves back after the saved start has passed: still frozen.
    write(tmp_path, [game('best', start=START + timedelta(hours=9))], START + timedelta(hours=1))
    assert log(tmp_path, b, START + timedelta(hours=1))['log'][0]['calls'] == a['log'][0]['calls']


def test_calls_are_graded_and_a_pass_without_a_bet_is_only_counted(tmp_path):
    write(tmp_path, [game('pass', ticker=None, key='nfl:x'), game('best')], props=[game('lean', ticker='KX-P', key=None)])
    a = log(tmp_path, None, AT)
    b = log(tmp_path, a, START + timedelta(hours=5), fetch=won)
    by = {e['key']: e['counts'] for e in b['log']}
    assert by['nfl:2026-12-27:AAA@BBB']['result'] == 'won' and by['KX-P:yes']['call'] == 'lean'
    assert by['nfl:x']['result'] is None and by['nfl:x'].get('ticker') is None


@pytest.mark.parametrize('spoil', [
    lambda d: d['log'].clear(),
    lambda d: d['log'][0]['calls'][0]['bet'].update(ask=0.4),
    lambda d: d['log'][0]['calls'].pop(0),
    lambda d: d['log'][0]['counts'].update(result='lost'),
    lambda d: d['log'][0]['counts'].update(close_price=0.9),
])
def test_a_changed_or_lost_call_is_refused(tmp_path, spoil):
    write(tmp_path, [game('best')])
    a = log(tmp_path, log(tmp_path, None, AT), START + timedelta(hours=5), fetch=won)
    b = copy.deepcopy(a)
    C.validate(b, a)
    spoil(b)
    with pytest.raises((ValueError, KeyError, IndexError)):
        C.validate(b, a)


def forecast_file(root, at, ours, start=START, market=0.6):
    (root / 'game_results.json').write_text(json.dumps(dict(games=[dict(
        key='nfl:2026-12-27:AAA@BBB', sport='nfl', date='2026-12-27', kickoff=T.iso(start), snapshot_at=T.iso(at), final=None,
        model=dict(home_win=ours, home_margin=3.0), market=dict(kalshi_home_win=market, spread_home=-3.5))])))


def test_forecasts_are_kept_at_each_mark_and_then_frozen(tmp_path):
    d = None
    for hours, ours in ((27, .5), (24.2, .6), (23, .7), (5, .8), (1.1, .9), (0.4, .95)):
        at = START - timedelta(hours=hours)
        forecast_file(tmp_path, at, ours)
        d = log(tmp_path, d, at)
    marks = d['forecasts'][0]['marks']
    assert {h: m['ours'] for h, m in marks.items()} == {'24': .6, '1': .9}    # no refresh came near 72 or 6 hours before
    # The game is moved later: a mark already passed keeps what was saved.
    forecast_file(tmp_path, START - timedelta(hours=.4), .1, start=START + timedelta(hours=24))
    e = log(tmp_path, d, START - timedelta(hours=.4))
    assert e['forecasts'][0]['marks']['24']['ours'] == .6
    e['forecasts'][0]['marks']['24']['ours'] = .99
    with pytest.raises(ValueError):
        C.validate(e, d)


def test_tracker_records_the_first_best_pick_and_stops_the_old_lists(tmp_path):
    leg = dict(ticker='KX-OLD', side='yes', ask=.5, fee=.02, model_prob=.6, label='old', game='g', kind='total', starts=T.iso(START), date='2026-12-27')
    (tmp_path / 'daily_picks_results.json').write_text(json.dumps(dict(date='2026-12-27', kalshi_retrieved_at=T.iso(AT), best_plays=[leg], top_picks=[leg])))
    net = dict(fetch=open_market, candles=closing)
    assert {e['category'] for e in T.build(tmp_path, None, at=AT, **net)['ledger']} == {'model_pick', 'best_play'}
    write(tmp_path, [game('best'), game('lean', ticker='KX-B', key='nfl:2')], props=[game('best', ticker='KX-P', key=None)])
    a = T.build(tmp_path, None, at=AT, **net)
    assert sorted((e['category'], e['ticker'], e['ask']) for e in a['ledger']) == [('best_pick', 'KX-A', .5), ('best_pick', 'KX-P', .5)]
    assert {(e['model_prob'], e['market_prob']) for e in a['ledger']} == {(.62, .5)}   # our model's own chance, and Kalshi's
    write(tmp_path, [game('best', ticker='KX-A2', ask=.58)], AT + timedelta(hours=1))
    b = T.build(tmp_path, a, at=AT + timedelta(hours=1), **net)
    assert len(b['ledger']) == 2                                             # one Best Pick per game: the first


def test_picks_saved_after_the_start_are_kept_but_never_count():
    row = lambda i, saved: dict(id=i, category='best_play', sport='nfl', date='2026-12-13', ticker=i, side='yes', kind='prop', starts='2026-12-13T18:00:00+00:00',
                                recorded_at=saved, result='won', payout=1.0, cost=.5, ask=.48, model_prob=.6, market_prob=.5, stake_share=0.0)
    ledger = [row('a', '2026-12-13T17:59:00+00:00'), row('b', '2026-12-14T06:00:10+00:00')]
    assert T.mark_late(ledger) == 1 and ledger[1]['late']
    s = T.summarise(ledger)
    assert s['overall']['settled'] == 1 and s['saved_late'] == 1
    late = dict(T.leg_fields(dict(row('c', None), fee=.02), 'nfl'), category='best_play', date='2026-12-13', shown_at='2026-12-13T07:00:00+00:00')
    assert T.record([], [late], T.parse_time('2026-12-13T18:30:00+00:00')) == 0


# ------------------------------------------------------------------ the page's numbers
NOW = datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)


def pick(i, date, sport='nfl', result='won', kind='prop', p=.5, cost=.5, clv=.01, category='model_pick'):
    pay = dict(won=1.0, lost=0.0, void=.5, pending=None)[result]
    return dict(id=f'p{i}', category=category, sport=sport, date=date, ticker=f'T{i}', side='yes', kind=kind, starts=date + 'T20:00:00+00:00',
                recorded_at=date + 'T10:00:00+00:00', result=result, payout=pay, cost=cost, ask=cost, model_prob=p, market_prob=.5, clv=clv, stake_share=0.0)


def built(root, ledger, games=(), calls=None):
    (root / 'tracker_results.json').write_text(json.dumps(dict(ledger=ledger)))
    (root / 'game_results.json').write_text(json.dumps(dict(games=list(games))))
    if calls:
        (root / 'call_log_results.json').write_text(json.dumps(calls))
    d = P.build(root, NOW)
    P.validate(d)
    return d


def test_spans_groups_and_short_history_notes(tmp_path):
    d = built(tmp_path, [
        pick(1, '2026-12-24'), pick(2, '2026-12-18', result='lost', kind='spread', p=.62), pick(3, '2026-12-17', sport='nba', cost=.25),
        pick(4, '2026-12-14', result='void'), pick(5, '2026-12-24', result='pending', clv=None), dict(pick(1, '2026-12-24', category='best_play'), id='dup'),
        dict(pick(6, '2026-12-20', result='lost', category='parlay', kind='parlay', clv=None), name='Card', legs=[]),
    ])
    a = d['views']['all']
    assert (a['7d']['singles']['won'], a['7d']['singles']['lost'], a['7d']['singles']['pending']) == (1, 1, 1)
    assert a['14d']['singles']['units'] == 3.0 and a['all']['singles']['push'] == 1 and a['all']['parlays']['lost'] == 1
    assert {m['name']: m['graded'] for m in a['all']['markets']} == {'Winner': 0, 'Spread': 1, 'Total': 0, 'Player props': 3}
    assert {r['name']: r['graded'] for r in a['all']['ranges']}['60% or more'] == 1
    notes = {s['key']: s['note'] for s in d['spans']}
    assert notes['7d'] is None and notes['all'] is None and 'Dec 14' in notes['90d']
    h = d['headline']
    assert h['roi'] is None and h['clv']['avg'] is None and h['clv']['picks'] == 5 - 1 and 'too few' in h['note']   # small samples say so
    assert [x['total'] for x in a['all']['days']] == [0.0, 3.0, 2.0, 3.0]


def test_model_against_market_uses_the_same_finished_games(tmp_path):
    g = lambda i, home, ours, mkt: dict(key=f'g{i}', sport='nfl', date='2026-12-20', final=dict(home=home, away=20), model=dict(home_win=ours, home_margin=4.0),
                                        market=dict(kalshi_home_win=mkt, spread_home=-3.0))
    few = built(tmp_path, [], [g(i, 27, .7, .6) for i in range(29)])['views']['nfl']['all']['benchmarks']
    assert few['rows'] == [] and '29 so far' in few['note']
    games = [g(i, 27 if i % 4 else 10, .7, .6) for i in range(40)] + [g(99, 20, .7, .6), dict(g(98, 27, .7, .6), final=None)]   # a tie and an unfinished game
    v = built(tmp_path, [], games)['views']['nfl']['all']
    rows = {r['name']: r for r in v['benchmarks']['rows']}
    assert v['benchmarks']['n'] == 40 and rows['Always the favorite']['right'] == .75
    assert rows['Kalshi']['brier'] == round(.75 * .16 + .25 * .36, 4) and rows['Point spread']['margin'] == round((30 * 4 + 10 * 13) / 40, 2)
    c = next(x for x in v['calibration'] if x['n'])
    assert (c['name'], c['n'], c['actual']) == ('70–79%', 40, .75) and c['low'] < .75 < c['high']


def test_numbers_move_to_the_new_model_once_it_has_enough_games(tmp_path):
    g = lambda i, v: dict(key=f'g{i}', sport='nfl', date=f'2026-12-{10 + (v == "new")}', final=dict(home=27, away=20), model=dict(home_win=.7 if v == 'new' else .6, home_margin=4.0),
                          market=dict(kalshi_home_win=.6, spread_home=-3.0), model_version=v)
    view = lambda n: built(tmp_path, [], [g(i, 'old') for i in range(40)] + [g(100 + i, 'new') for i in range(n)])['views']['nfl']['all']['benchmarks']
    assert view(0)['models'] is None and view(0)['n'] == 40
    few = view(29)
    assert few['n'] == 69 and '40 of these 69' in few['models']
    enough = view(30)
    assert enough['n'] == 30 and enough['rows'][0]['brier'] == .09 and '40 earlier' in enough['models']


def test_likely_range():
    assert P.likely(0, 0) == (None, None)
    lo, hi = P.likely(50, 100)
    assert lo == pytest.approx(.4038, abs=1e-3) and hi == pytest.approx(.5962, abs=1e-3)


def test_call_table_never_touches_the_record(tmp_path):
    write(tmp_path, [game('best', start=NOW + timedelta(hours=5)), game('pass', ticker='KX-Z', key='nfl:z', start=NOW + timedelta(hours=5))], NOW - timedelta(hours=1))
    calls = log(tmp_path, None, NOW - timedelta(hours=1))
    d = built(tmp_path, [pick(1, '2026-12-24')], calls=calls)
    v = d['views']['all']['all']
    assert {c['call']: c['made'] for c in v['calls']} == {'best': 1, 'lean': 0, 'pass': 1}
    assert v['singles']['picks'] == 1


def test_empty_files_still_build(tmp_path):
    d = P.build(tmp_path, NOW)
    P.validate(d)
    assert d['headline']['record'] == dict(won=0, lost=0, push=0, pending=0) and d['headline']['units'] is None


def test_refresh_runs_and_copies_what_the_record_needs():
    src = (ROOT / 'model' / 'refresh_all.py').read_text(encoding='utf-8')
    assert list(refresh_all.JOBS)[-3:] == list(refresh_all.RECORD_JOBS)
    for name in ('recommendations_results.json', 'call_log_results.json', 'benchmarks.json', 'cdl_paper_results.json'):
        assert "'" + name + "'" in src, name


def test_page_keeps_live_paper_and_past_results_apart():
    page = (ROOT / 'performance.html').read_text(encoding='utf-8')
    js = (ROOT / 'track_record.js').read_text(encoding='utf-8')
    assert 'id="record"' in page and 'track_record.js?v=' in page
    order = [js.index(h) for h in ('"Recorded picks"', '"Paper tests"', '"Tests on past games"')]
    assert order == sorted(order)
    assert 'localStorage' not in js                                          # the record is the site's, not this browser's
