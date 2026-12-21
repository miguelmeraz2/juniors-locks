"""v0.21.21: a parlay card that is re-picked during the day counts once (its first version)."""
import json
from datetime import timedelta

from test_tracker import AT, T, leg, market, no_candles, picks_file


def _parlay(*tickers):
    return dict(name='Parlay of the day', legs=[leg(t) for t in tickers], combined_model_prob=0.25, price_with_fees=0.22)


def test_repicked_parlay_counts_once(tmp_path):
    results = {'A': market('yes'), 'B': market('no'), 'C': market('no'), 'D': market('yes')}
    fetch = lambda t: results[t]
    picks_file(tmp_path, parlay=_parlay('A', 'D'))          # first version: wins
    d = T.build(tmp_path, None, fetch=fetch, candles=no_candles, at=AT)
    for i, legs in enumerate((('A', 'B'), ('A', 'C'), ('B', 'D'))):  # three later re-picks: all lose
        picks_file(tmp_path, parlay=_parlay(*legs))
        d = T.build(tmp_path, d, fetch=fetch, candles=no_candles, at=AT + timedelta(minutes=30 * (i + 1)))
    T.validate(d)
    parlays = [e for e in d['ledger'] if e['category'] == 'parlay']
    assert len(parlays) == 4                                 # every version is still kept
    first = [e for e in parlays if not e.get('repeat_of')]
    assert len(first) == 1 and first[0]['result'] == 'won'
    assert {e['repeat_of'] for e in parlays if e.get('repeat_of')} == {first[0]['id']}
    p = d['summary']['parlays']
    assert (p['picks'], p['won'], p['lost']) == (1, 1, 0)
    assert d['summary']['parlay_repeats'] == 3
    assert d['summary']['by_sport']['nfl']['parlay']['picks'] == 1


def test_repeat_marking_ignores_results_and_keeps_other_cards(tmp_path):
    led = [dict(id='x2', category='parlay', sport='nfl', date='2026-12-14', name='Parlay of the day', recorded_at='2026-12-14T11:30:00+00:00', result='won'),
           dict(id='x1', category='parlay', sport='nfl', date='2026-12-14', name='Parlay of the day', recorded_at='2026-12-14T11:00:00+00:00', result='lost'),
           dict(id='y1', category='parlay', sport='nfl', date='2026-12-14', name='Bigger-payout version', recorded_at='2026-12-14T11:30:00+00:00', result='lost'),
           dict(id='z1', category='parlay', sport='nba', date='2026-12-14', name='Parlay of the day', recorded_at='2026-12-14T12:00:00+00:00', result='won'),
           dict(id='w1', category='parlay', sport='nfl', date='2026-12-15', name='Parlay of the day', recorded_at='2026-12-14T12:00:00+00:00', result='won')]
    assert T.mark_repeats(led) == 1
    assert {e['id']: e.get('repeat_of') for e in led} == {'x2': 'x1', 'x1': None, 'y1': None, 'z1': None, 'w1': None}
    assert T.mark_repeats(json.loads(json.dumps(led))) == 1  # stable on a re-run


def test_recap_shows_counted_parlay_with_version_count(tmp_path):
    results = {'A': market('yes'), 'B': market('no')}
    fetch = lambda t: results[t]
    picks_file(tmp_path, parlay=_parlay('A'))
    d = T.build(tmp_path, None, fetch=fetch, candles=no_candles, at=AT)
    picks_file(tmp_path, parlay=_parlay('A', 'B'))
    d = T.build(tmp_path, d, fetch=fetch, candles=no_candles, at=AT + timedelta(minutes=30))
    rc = T.recap(d['ledger'], AT + timedelta(days=1))
    pp = rc['by_sport']['nfl']['parlay_picks']
    assert len(pp) == 1 and pp[0]['versions'] == 2 and pp[0]['result'] == 'won'
