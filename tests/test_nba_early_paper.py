"""v0.21.42: NBA player bets 8 hours early, on paper. One look per game, fixed rule, and a ledger that only grows."""
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import nba_early_paper as P  # noqa: E402
import nba_next_forecast as N  # noqa: E402

TIP = datetime(2026, 12, 28, 1, 0, tzinfo=timezone.utc)
AT = TIP - timedelta(hours=7, minutes=50)
GAME = dict(id='9', home='SAS', away='ATL', starts=TIP.isoformat(), date='2026-12-27', state='pre', injuries=dict(SAS='NBA', ATL='NBA'), first_for=['SAS', 'ATL'])


def proj(**k):
    return dict(generated_at=P.iso(AT - timedelta(minutes=5)), games=[dict(GAME, **k)])


def test_when_a_game_is_looked_at():
    assert P.due(proj(), [], AT) and not P.due(proj(), [dict(id='9')], AT)
    assert not P.due(proj(), [], TIP - timedelta(hours=8, minutes=5)) and not P.due(None, [], AT)
    late = dict(proj(), generated_at=P.iso(TIP - timedelta(hours=5, minutes=55)))
    assert not P.due(late, [], TIP - timedelta(hours=5, minutes=50))
    assert not P.due(proj(injuries=dict(SAS='NBA', ATL='ESPN')), [], AT)      # needs the official report for both
    assert not P.due(proj(first_for=['SAS']), [], AT)
    assert not P.due(dict(proj(), generated_at=P.iso(AT - timedelta(hours=2))), [], AT)


def market(n, bid, ask, player='Victor Wembanyama', status='active'):
    e = 'KXNBAPTS-26DEC27ATLSAS'
    return dict(ticker=f'{e}-SASVWEMBANYAMA1-{n}', event_ticker=e, title=f'{player}: {n}+ points', floor_strike=n - .5, status=status,
                yes_bid_dollars=str(bid), yes_ask_dollars=str(ask), yes_bid_size_fp='7.00', yes_ask_size_fp='5.00')


def player(mu, out=False):
    return dict(name='Victor Wembanyama', team='SAS', game='9', out=out, stats={s: [mu, 3.0] for s in N.TARGETS}, recent={s: 25.0 for s in N.TARGETS})


def look(mu, *ms, **k):
    return P.look(GAME, [player(mu, **k)], P.market_rows('KXNBAPTS', list(ms)), AT, 'r')


def test_the_line_nearest_his_average_and_the_better_side():
    ms = [market(20, .70, .72), market(25, .48, .50), market(30, .25, .27)]
    e = look(32, *ms)
    assert e['lines'] == 1 and len(e['picks']) == 1
    p = dict(zip(P.COLUMNS, e['picks'][0]))
    assert p['ticker'].endswith('-25') and p['side'] == 'yes' and p['offered'] == 5
    assert p['cost'] == pytest.approx(.50 + P.kalshi.fee_per_contract(.50)) and p['chance'] == pytest.approx(N.chance(32, 3, 24.5), abs=1e-4)
    q = dict(zip(P.COLUMNS, look(18, *ms)['picks'][0]))
    assert q['side'] == 'no' and q['cost'] == pytest.approx(.52 + P.kalshi.fee_per_contract(.52)) and q['offered'] == 7
    mu = next(m / 10 for m in range(200, 320) if abs(N.chance(m / 10, 3, 24.5) - .49) < .01)
    assert look(mu, *ms) == dict(e, picks=[])                    # looked at, nothing 3c better than its cost


def test_no_look_without_a_usable_price():
    assert look(32, market(25, .40, .52))['lines'] == 0          # too wide
    assert look(32, market(25, 0, .50))['lines'] == 0
    assert look(32, market(25, .48, .50, status='finalized'))['lines'] == 0
    assert look(32, market(25, .48, .50), out=True)['lines'] == 0


def filled(side_mu=32, payout='1.0000', close=(.58, .60)):
    e = look(side_mu, market(25, .48, .50))
    c = [dict(end_period_ts=int((TIP + timedelta(hours=h)).timestamp()), yes_bid=dict(close_dollars=str(b)), yes_ask=dict(close_dollars=str(a)))
         for h, b, a in ((-3, .5, .52), (0, *close), (1, .9, .92))]
    fetch = lambda ts: {t: dict(status='finalized', settlement_value_dollars=payout) for t in ts}  # noqa: E731
    return e, fetch, lambda ts, s, x: {t: c for t in ts}


def test_filled_in_once_after_tip_off():
    e, fetch, candles = filled()
    assert P.update([e], fetch, candles, TIP - timedelta(minutes=5)) == [] and e['picks'][0][-2:] == [None, None]
    P.update([e], fetch, candles, TIP + timedelta(minutes=5))
    assert e['picks'][0][-2:] == [.59, None]
    P.update([e], fetch, candles, TIP + timedelta(hours=4))
    assert e['picks'][0][-2:] == [.59, 1.0]
    n, fetch, candles = filled(18, '0.3000')                      # an under; he did not play
    P.update([n], fetch, candles, TIP + timedelta(hours=4))
    assert n['picks'][0][-2:] == [.41, .7]


def test_summary_and_verdict(monkeypatch):
    monkeypatch.setattr(P, 'JUDGE_GAMES', 12)
    led = []
    for i in range(12):
        e, fetch, candles = filled(payout='1.0000' if i % 4 else '0.0000')
        e['id'] = str(i)
        P.update([e], fetch, candles, TIP + timedelta(hours=4))
        led.append(e)
    s = P.summary(led)
    assert (s['games'], s['won'], s['lost'], s['void']) == (12, 9, 3, 0)
    cost = led[0]['picks'][0][P.C['cost']]
    assert s['ret'] == pytest.approx((9 - 12 * cost) / (12 * cost), abs=1e-4) and s['ret_low'] < s['ret'] < s['ret_high']
    assert s['gain'] == pytest.approx(.59 - cost, abs=1e-4) and s['verdict'] in ('passed', 'failed')
    assert P.summary(led[:11])['verdict'] is None
    led[3]['picks'][0][-1] = None
    assert P.summary(led)['verdict'] is None and P.summary([])['ret'] is None


def test_ledger_only_grows():
    e, fetch, candles = filled()
    wrap = lambda l: dict(schema_version=1, columns=list(P.COLUMNS), ledger=l, summary=P.summary(l))  # noqa: E731
    old = wrap([copy.deepcopy(e)])
    P.update([e], fetch, candles, TIP + timedelta(hours=4))
    done = wrap([copy.deepcopy(e)])
    assert P.validate(done, old)['graded'] == 1
    with pytest.raises(ValueError):
        P.validate(wrap([]), old)
    for col in ('cost', 'side', 'payout', 'later'):
        bad = copy.deepcopy(done)
        bad['ledger'][0]['picks'][0][P.C[col]] = .123
        with pytest.raises(ValueError):
            P.validate(bad, done)
    with pytest.raises(ValueError):
        P.validate(wrap([e, e]), None)
