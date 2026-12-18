"""v0.21.13 CDL paper trade tests (synthetic data, no network).

Checks the frozen matching and pricing rules, the bet rule and fee, the summary and pass mark,
the append-only ledger check, and that refresh_all runs it as the cdl-paper job."""
import copy
import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))
import cdl_paper_trade as P  # noqa: E402
import refresh_all  # noqa: E402

START = dt.datetime(2026, 12, 13, 14, 0, tzinfo=P.ET)          # 2 PM ET = 19:00 UTC
TICK = 'KXCODGAME-26DEC131400TEXPAR'


def market(sub, result, event='KXCODGAME-26DEC131400TEXPAR'):
    return dict(event_ticker=event, ticker=f'{event}-{sub[:3].upper()}', yes_sub_title=sub, result=result, rules_primary='CDL match')


def liq(t1, t2, s1, s2, when, mid='m1'):
    return dict(match_id=mid, team1=t1, team2=t2, series1=s1, series2=s2, date=when.astimezone(dt.timezone.utc).isoformat().replace('+00:00', 'Z'),
                event='CDL 2027: Kickoff Classic')


def fake_quote(prices):
    """prices: ticker suffix -> (bid, ask); the quote is 10 minutes before the cutoff."""
    def q(ticker, cut):
        bid, ask = prices[ticker.rsplit('-', 1)[1]]
        return (cut - 600, bid, ask), 1000.
    return q


def scored(prices=None, result=('yes', 'no'), s=(3, 1), preds=None):
    ms = [market('OpTic Gaming', result[0]), market('Gentle Mates', result[1])]
    fin = [liq('OpTic Texas', 'Paris Gentle Mates', *s, START)]
    preds = preds or {'v0.21.4': {'m1': 0.70}, 'early-boost': {'m1': 0.66}}
    prices = prices or {'OPT': (0.55, 0.57), 'GEN': (0.45, 0.47)}
    return P.score(ms, fin, preds, P.ts(P.FREEZE), set(), quote=fake_quote(prices))


def test_start_time_parsed_from_ticker_in_eastern_time():
    assert P.start_of(TICK, None) == int(START.timestamp())


def test_match_scored_with_aliases_midpoint_and_best_ask():
    rows, skipped = scored()
    assert not skipped and len(rows) == 1
    r = rows[0]
    assert (r['team1'], r['team2'], r['team1_won'], r['score']) == ('OpTic Texas', 'Paris Gentle Mates', 1, [3, 1])
    assert r['market_p1'] == pytest.approx((0.56 + (1 - 0.46)) / 2)
    assert r['ask1'] == 0.55 and r['ask2'] == 0.45       # min(own ask, 1 - other bid)


def test_wide_spread_is_skipped_and_winner_disagreement_is_dropped():
    rows, skipped = scored(prices={'OPT': (0.40, 0.60), 'GEN': (0.30, 0.55)})
    assert not rows and skipped[0]['reason'] == 'no usable pre-match quote'
    rows, skipped = scored(result=('no', 'yes'))
    assert not rows and 'disagree' in skipped[0]['reason']


def test_matches_before_freeze_and_already_scored_are_ignored():
    early = 'KXCODGAME-26DEC121400TEXPAR'
    ms = [market('OpTic Gaming', 'yes', early), market('Gentle Mates', 'no', early)]
    fin = [liq('OpTic Texas', 'Paris Gentle Mates', 3, 1, START - dt.timedelta(days=1))]
    assert P.score(ms, fin, {'v0.21.4': {'m1': .5}, 'early-boost': {'m1': .5}}, P.ts(P.FREEZE), set(), quote=None) == ([], [])
    ms = [market('OpTic Gaming', 'yes'), market('Gentle Mates', 'no')]
    assert P.score(ms, [liq('OpTic Texas', 'Paris Gentle Mates', 3, 1, START)], {}, P.ts(P.FREEZE), {TICK}, quote=None) == ([], [])


def test_bet_rule_includes_taker_fee_and_thresholds():
    rows, _ = scored()
    bets = P.bets_for(rows)
    # S1: 0.70 - (0.55 + 0.07*.55*.45) = 0.133 > 0 -> bet team1. S2: 0.66 - 0.567 = 0.093 > 0.03 -> bet team1.
    assert [(b['strategy'][:2], b['pick'], b['won']) for b in bets] == [('S1', 'OpTic Texas', 1), ('S2', 'OpTic Texas', 1)]
    c = 0.55 + 0.07 * 0.55 * 0.45
    assert bets[0]['cost'] == round(c, 4) and bets[0]['profit_per_1'] == round(1 / c - 1, 4)
    rows, _ = scored(preds={'v0.21.4': {'m1': 0.56}, 'early-boost': {'m1': 0.59}})
    assert P.bets_for(rows) == []                         # 0.56 < cost 0.5673; 0.59 - 0.5673 < 0.03 edge for S2


def test_summary_waits_for_pass_mark_and_ci():
    rows, _ = scored()
    s = P.summarize(rows, P.bets_for(rows))
    assert s['scored'] == 1 and s['verdict'] == 'waiting' and s['strategies'][0]['roi_ci95'] is None
    many = [dict(rows[0], kalshi_event=f'E{i}', team1_won=i % 2) for i in range(60)]
    s = P.summarize(many, P.bets_for(many))
    assert s['ready'] and s['verdict'] == 'fail'          # backs team1 every time, wins half at ~57c: loses
    lo, hi = s['strategies'][0]['roi_ci95']
    assert lo < s['strategies'][0]['roi'] < hi
    assert P.summarize([], [])['forecasts']['kalshi']['log_loss'] is None


def ledger(rows):
    return dict(schema_version=1, freeze=P.FREEZE, matches=rows, skipped=[], summary=P.summarize(rows, P.bets_for(rows)), generated_at='x')


def test_ledger_is_append_only():
    rows, _ = scored()
    old = ledger(rows)
    assert P.validate(ledger(rows + [dict(rows[0], kalshi_event='E2')]), old)['scored'] == 2
    with pytest.raises(ValueError, match='lost or changed'):
        P.validate(ledger([]), old)
    edited = copy.deepcopy(rows); edited[0]['market_p1'] = 0.9
    with pytest.raises(ValueError, match='lost or changed'):
        P.validate(ledger(edited), old)
    bad = copy.deepcopy(rows); bad[0]['model_v0.21.4'] = 1.0
    with pytest.raises(ValueError, match='out of range'):
        P.validate(ledger(bad))


def test_refresh_all_runs_it_after_cdl_team_and_validates_it():
    jobs = list(refresh_all.JOBS)
    assert jobs.index('cdl-paper') == jobs.index('cdl-team') + 1
    assert refresh_all.JOBS['cdl-paper'] == ('cdl_paper_trade.py', 'cdl_paper_results.json')
    rows, _ = scored()
    assert refresh_all.validate(ledger(rows), 'cdl-paper')['scored'] == 1
    with pytest.raises(ValueError):
        refresh_all.validate(ledger([]), 'cdl-paper', ledger(rows))


def test_frozen_settings_unchanged():
    assert P.FREEZE == '2026-12-13T08:00:00Z'
    assert P.FROZEN == {'v0.21.4': dict(k=12, km=8, regress=0.5, scale=0.7, margin=1),
                        'early-boost': dict(k=12, km=4, boost=2, nboost=5, regress=0.25, scale=0.55, margin=0)}
    assert [s[:3] for s in P.STRATEGIES] == [('S1 v0.21.4 any edge', 'v0.21.4', 0.0), ('S2 early-boost edge>3', 'early-boost', 0.03)]
