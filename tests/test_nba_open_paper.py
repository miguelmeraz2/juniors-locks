"""v0.21.36: NBA opening prices paper test. One look per game, fixed rule, and a ledger that only grows."""
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import cloud  # noqa: E402
import nba_open_paper as P  # noqa: E402
import nba_picks as N  # noqa: E402

TIP = datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)
EV = 'KXNBAGAME-26DEC27ATLSAS'
AT = TIP - timedelta(hours=90)


def market(team, bid, ask, size='5.00', status='active'):
    return dict(ticker=f'{EV}-{team}', event_ticker=EV, occurrence_datetime=(TIP + timedelta(hours=3)).isoformat(), status=status,
                yes_bid_dollars=str(bid), yes_ask_dollars=str(ask), yes_ask_size_fp=size, volume_fp='7')


def evs(home=(.62, .70), away=(.30, .36)):
    return P.events([market('SAS', *home), market('ATL', *away)], lambda t: N.split_event(t, set(N.TEAM_NAMES)))


def row(chance=.5, **k):
    e = evs(**k)
    return P.look(EV, P.ready(e, [], AT)[EV], chance, N.TEAM_NAMES, AT, '2026-12-22')


def test_event_teams_and_tip():
    e = evs()[EV]
    assert (e['away'], e['home'], e['start']) == ('ATL', 'SAS', TIP) and set(e['sides']) == {'ATL', 'SAS'}


@pytest.mark.parametrize('change,due', [({}, True), (dict(home=(.55, .70)), False), (dict(away=(0, .36)), False)])
def test_needs_a_real_two_sided_quote(change, due):
    assert (EV in P.ready(evs(**change), [], AT)) is due


def test_only_early_and_only_once():
    assert P.ready(evs(), [], TIP - timedelta(hours=84)) and not P.ready(evs(), [], TIP - timedelta(hours=83.9))
    assert not P.ready(evs(), [row(.70)], AT)   # looked at already, even with no pick


def test_pick_rule():
    r = row(.5)                                  # Atlanta: .5 against .36 + fee
    assert r['pick']['team'] == 'ATL' and r['pick']['cost'] == pytest.approx(.36 + P.kalshi.fee_per_contract(.36))
    assert r['pick']['edge'] == pytest.approx(.5 - r['pick']['cost']) and r['pick']['offered'] == 5 and r['result'] == 'pending'
    assert row(.70)['pick'] is None and row(.70)['result'] is None
    cost = .70 + P.kalshi.fee_per_contract(.70)
    assert row(cost + .029)['pick'] is None and row(cost + .031)['pick']['team'] == 'SAS'


def candle(hours, bid, ask):
    return dict(end_period_ts=int((TIP - timedelta(hours=hours)).timestamp()), yes_bid=dict(close_dollars=str(bid)), yes_ask=dict(close_dollars=str(ask)))


def test_later_price_is_one_hour_before_and_result_fills_once():
    L = [row(.5)]
    cs = [candle(3, .38, .40), candle(1, .41, .43), candle(0, .90, .92)]
    done = dict(status='finalized', settlement_value_dollars='1.0000')
    P.update(L, {}, lambda t: pytest.fail('asked before tip-off'), lambda *a: pytest.fail('asked before tip-off'), TIP - timedelta(minutes=1))
    P.update(L, {}, lambda t: done, lambda *a: cs, TIP + timedelta(hours=4))
    assert L[0]['later_price'] == .42 and L[0]['gain'] == pytest.approx(.42 - L[0]['pick']['cost'], abs=1e-4) and L[0]['result'] == 'won'
    P.update(L, {}, lambda t: pytest.fail('graded twice'), lambda *a: pytest.fail('priced twice'), TIP + timedelta(hours=5))


def test_kalshi_failure_keeps_it_pending():
    L = [row(.5)]
    def boom(*a): raise RuntimeError('429')
    assert P.update(L, {}, boom, boom, TIP + timedelta(hours=4)) and L[0]['result'] == 'pending' and L[0]['later_price'] is None


def test_rescheduled_game_moves_the_later_price():
    L, moved = [row(.5)], evs()
    moved[EV]['start'] = TIP + timedelta(days=1)
    P.update(L, moved, None, None, AT)
    assert P.when(L[0]['starts']) == TIP + timedelta(days=1) and L[0]['hours_before'] == 90


def full(ledger):
    return dict(schema_version=1, ledger=ledger, summary=P.summary(ledger))


def test_ledger_only_grows():
    old = full([dict(row(.5), later_price=.42, gain=.04, payout=1.0, result='won')])
    P.validate(copy.deepcopy(old), old)
    for f, v in (('home_chance', .9), ('pick', None), ('later_price', .5), ('payout', 0.0), ('result', 'lost')):
        new = copy.deepcopy(old); new['ledger'][0][f] = v
        with pytest.raises(ValueError):
            P.validate(new, old)
    with pytest.raises(ValueError):
        P.validate(full([]), old)
    with pytest.raises(ValueError):
        P.validate(full(old['ledger'] * 2))


def many(n, gain):
    return [dict(row(.5), id=str(i), later_price=.4, gain=gain, payout=0.0, result='lost') for i in range(n)]


def test_judged_once_on_the_first_150():
    assert P.summary(many(149, .01))['verdict'] is None
    assert P.summary(many(150, .01))['verdict'] == 'passed' and P.summary(many(150, 0.0))['verdict'] == 'failed'
    late = [dict(e, id='z' + e['id'], starts='2027-03-01T00:00:00+00:00') for e in many(300, -.5)]
    assert P.summary(late + many(150, .01))['verdict'] == 'passed'   # later picks cannot change it


def test_runs_every_refresh_and_stays_out_of_the_record():
    assert 'nba-open-picks' in cloud.plan('quick') and 'nba-open-picks' in cloud.plan('full')
    assert 'picks' not in P.OUT   # tracker.py grades every *picks*_results.json
    assert Path(ROOT / 'model' / P.OUT).match(cloud.DATA_GLOBS[0])   # kept between cloud refreshes
