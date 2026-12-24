"""v0.21.11: closing-line value and the daily recap in the Pick tracker (offline, no network)."""
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import tracker as T  # noqa: E402

AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)   # 4 AM Pacific on Dec 14
KICK = datetime(2026, 12, 15, 1, 15, tzinfo=timezone.utc)


def leg(ticker, side='yes', ask=0.45, p=0.5, starts=KICK.isoformat(), date='2026-12-14'):
    return dict(ticker=ticker, side=side, ask=ask, fee=0.02, cost=round(ask + 0.02, 4), model_prob=p, market_prob=ask,
                edge=round(p - ask - 0.02, 4), label=ticker, game='PIT @ JAX', kind='total', sport='nfl', starts=starts, date=date)


def picks_file(tmp, name='daily_picks_results.json', date='2026-12-14', **kw):
    d = dict(schema_version=1, date=date, kalshi_retrieved_at='2026-12-14T11:00:00+00:00', best_plays=[], games=[], picks=[])
    d.update(kw)
    (tmp / name).write_text(json.dumps(d))


def candle(ts, ask, bid):
    return dict(end_period_ts=int(ts.timestamp()), yes_ask=dict(close_dollars=f'{ask:.4f}'), yes_bid=dict(close_dollars=f'{bid:.4f}'))


def test_close_from_candles_takes_last_minute_before_start():
    cs = [candle(KICK - timedelta(minutes=5), 0.48, 0.46), candle(KICK - timedelta(minutes=1), 0.50, 0.47),
          candle(KICK + timedelta(minutes=1), 0.70, 0.68)]  # after the start: in-game, ignored
    assert T.close_from_candles(cs, 'yes', KICK)[0] == pytest.approx(0.50)
    assert T.close_from_candles(cs, 'no', KICK)[0] == pytest.approx(0.53)  # 1 - yes bid
    assert T.close_from_candles([], 'yes', KICK) is None


def test_clv_snapshot_before_start_then_close_after(tmp_path):
    picks_file(tmp_path, best_plays=[leg('A', ask=0.45), leg('B', 'no', ask=0.60), leg('C', ask=0.40)])
    active = lambda t: dict(status='active', yes_ask_dollars='0.47', no_ask_dollars='0.55', yes_bid_dollars='0.45')
    seen = []
    def cand(t, start, end, minutes=60):
        seen.append(minutes)
        return []
    d = T.build(tmp_path, None, fetch=active, candles=cand, at=AT)
    a = {e['ticker']: e for e in d['ledger']}
    assert a['A']['last_seen_price'] == pytest.approx(0.47) and a['A'].get('close_price') is None
    assert a['B']['last_seen_price'] == pytest.approx(0.55)
    assert d['summary']['overall']['clv_picks'] == 0

    # After the start: A and B get a close from Kalshi's 1-minute history; C has none, so the
    # last pregame refresh price stands in only if it was taken within 90 minutes of the start.
    later = KICK + timedelta(hours=1)
    snap = json.loads(json.dumps(d))
    for e in snap['ledger']:
        if e['ticker'] == 'C':
            e['last_seen_price'], e['last_seen_at'] = 0.42, T.iso(KICK - timedelta(minutes=20))
    hist = {'A': [candle(KICK - timedelta(minutes=1), 0.50, 0.48)], 'B': [candle(KICK - timedelta(minutes=2), 0.45, 0.37)]}
    def cand2(t, start, end, minutes=60):
        assert minutes == 1 and end == KICK and start == KICK - T.CLV_LOOKBACK
        return hist.get(t, [])
    d2 = T.build(tmp_path, snap, fetch=lambda t: dict(status='closed'), candles=cand2, at=later)
    T.validate(d2, snap)
    b = {e['ticker']: e for e in d2['ledger']}
    assert b['A']['close_price'] == pytest.approx(0.50) and b['A']['clv'] == pytest.approx(0.05) and b['A']['beat_close'] == 'beat'
    assert b['A']['close_source'] == 'kalshi_1min'
    assert b['B']['close_price'] == pytest.approx(0.63) and b['B']['beat_close'] == 'beat'  # NO side: 1 - 0.37
    assert b['C']['close_price'] == pytest.approx(0.42) and b['C']['close_source'] == 'last_refresh' and b['C']['beat_close'] == 'beat'
    s = d2['summary']['overall']
    assert (s['clv_picks'], s['beat_close'], s['worse_close']) == (3, 3, 0)
    assert s['avg_clv'] == pytest.approx((0.05 + 0.03 + 0.02) / 3, abs=1e-4)
    assert d2['summary']['by_sport']['nfl']['best_play']['beat_close_rate'] == 1

    # A close never changes once set, and validate() refuses a rewrite.
    d3 = T.build(tmp_path, d2, fetch=lambda t: dict(status='closed'), candles=lambda *a: [candle(KICK - timedelta(minutes=1), 0.9, 0.1)],
                 at=later + timedelta(hours=1))
    assert {e['ticker']: e['close_price'] for e in d3['ledger']} == {e['ticker']: e['close_price'] for e in d2['ledger']}
    bad = json.loads(json.dumps(d3))
    bad['ledger'][0]['close_price'] = 0.99
    with pytest.raises(ValueError, match='Closing price'):
        T.validate(bad, d3)


def test_clv_even_worse_and_give_up(tmp_path):
    picks_file(tmp_path, best_plays=[leg('E', ask=0.45), leg('W', ask=0.45), leg('X', ask=0.45)])
    d = T.build(tmp_path, None, fetch=lambda t: dict(status='closed'), candles=lambda *a: [], at=AT)
    hist = {'E': [candle(KICK - timedelta(minutes=1), 0.455, 0.44)], 'W': [candle(KICK - timedelta(minutes=1), 0.41, 0.40)]}
    def boom(t, *a):
        if t == 'X':
            raise RuntimeError('429')
        return hist[t]
    d2 = T.build(tmp_path, d, fetch=lambda t: dict(status='closed'), candles=boom, at=KICK + timedelta(hours=1))
    b = {e['ticker']: e for e in d2['ledger']}
    assert b['E']['beat_close'] == 'even' and b['W']['beat_close'] == 'worse'
    assert b['X'].get('close_price') is None and b['X'].get('close_source') is None   # retried next run
    assert d2['clv_run']['failed'] == 1
    d3 = T.build(tmp_path, d2, fetch=lambda t: dict(status='closed'), candles=boom, at=KICK + timedelta(days=4))
    assert {e['ticker']: e.get('close_source') for e in d3['ledger']}['X'] == 'unavailable'


def test_parlays_get_no_clv(tmp_path):
    picks_file(tmp_path, parlay=dict(name='P', legs=[leg('A'), leg('B')], combined_model_prob=0.25, price_with_fees=0.22))
    kw = dict(fetch=lambda t: dict(status='closed'), candles=lambda *a: [candle(KICK - timedelta(minutes=1), 0.5, 0.4)])
    d = T.build(tmp_path, T.build(tmp_path, None, at=AT, **kw), at=KICK + timedelta(hours=1), **kw)
    p = [e for e in d['ledger'] if e['category'] == 'parlay'][0]
    assert 'close_price' not in p and d['summary']['parlays']['clv_picks'] == 0


def test_recap_is_yesterday_pacific_per_sport(tmp_path):
    picks_file(tmp_path, date='2026-12-13', best_plays=[leg('W', date='2026-12-13'), leg('L', date='2026-12-13')],
               games=[dict(best_leg=leg('W', date='2026-12-13'), flags=[])])
    nba = leg('N', date='2026-12-13')
    nba['sport'] = 'nba'
    picks_file(tmp_path, 'nba_picks_results.json', date='2026-12-13', top_picks=[nba])
    res = {'W': dict(status='finalized', result='yes'), 'L': dict(status='finalized', result='no'), 'N': dict(status='finalized', result='yes')}
    d = T.build(tmp_path, None, fetch=lambda t: res[t], candles=lambda *a: [], at=AT)
    r = d['recap']
    assert r['date'] == '2026-12-13' and r['is_yesterday'] is True     # 4 AM Pacific Dec 14 -> yesterday is Dec 13
    nfl = r['by_sport']['nfl']
    assert (nfl['singles']['won'], nfl['singles']['lost']) == (1, 1)
    w = [x for x in nfl['picks'] if x['label'] == 'W'][0]
    assert sorted(w['categories']) == ['best_play', 'model_pick'] and w['result'] == 'won'
    assert w['profit'] == pytest.approx(1 / 0.47 - 1, abs=1e-3)
    assert len(nfl['picks']) == 2 and r['by_sport']['nba']['singles']['won'] == 1
    assert (r['overall']['won'], r['overall']['lost']) == (2, 1)


def test_recap_falls_back_to_latest_day_and_skips_today(tmp_path):
    picks_file(tmp_path, date='2026-12-10', best_plays=[leg('A', date='2026-12-10')])
    d = T.build(tmp_path, None, fetch=lambda t: dict(status='closed'), candles=lambda *a: [], at=AT)
    assert d['recap']['date'] == '2026-12-10' and d['recap']['is_yesterday'] is False
    assert T.recap([dict(date='2026-12-14', sport='nfl', category='best_play')], AT) is None  # only today's picks


def test_tracker_page_renders_clv_and_recap():
    js = (ROOT / 'tracker.js').read_text()
    for s in ('recapSection', 'clvSection', 'Took → close (CLV)', 'beat_close_rate'):
        assert s in js
