"""v0.21.13: one stake cap per game and the skill-or-luck check (offline, no network)."""
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import tracker as T  # noqa: E402

AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
KICK = '2026-12-15T01:15:00+00:00'


def cand(ticker, side='yes', ask=0.40, p=0.60, game='PIT @ JAX', category='model_pick', date='2026-12-14'):
    cost = round(ask + 0.02, 4)
    return dict(ticker=ticker, side=side, ask=ask, fee=0.02, cost=cost, model_prob=p, market_prob=ask, edge=round(p - cost, 4),
                label=ticker, game=game, kind='total', sport='nfl', starts=KICK, date=date, category=category,
                shown_at='2026-12-14T11:00:00+00:00', source='daily_picks_results.json')


def test_picks_on_one_game_share_the_cap():
    ledger = []
    # each pick alone: quarter Kelly of (0.60-0.42)/0.58 = 7.8% -> capped at 2%
    T.record(ledger, [cand('A'), cand('B'), cand('C', game='KC @ CIN')], AT)
    by = {e['ticker']: e for e in ledger}
    assert by['A']['stake_share'] == pytest.approx(0.02)
    assert by['B']['stake_share'] == 0 and by['B']['stake_capped_by_game'] and by['B']['stake_uncapped'] == pytest.approx(0.02)
    assert by['C']['stake_share'] == pytest.approx(0.02)  # a different game has its own room
    total = sum(e['stake_share'] for e in ledger if e['game'] == 'PIT @ JAX')
    assert total <= T.MAX_GAME + 1e-9


def test_small_picks_fill_the_remaining_room():
    ledger = []
    # quarter Kelly at cost 0.50: p=0.53 -> 1.5%, p=0.52 -> 1%
    T.record(ledger, [cand('A', ask=0.48, p=0.53), cand('B', ask=0.48, p=0.52), cand('C', ask=0.48, p=0.52)], AT)
    shares = [e['stake_share'] for e in ledger]
    assert shares == pytest.approx([0.015, 0.005, 0.0], abs=1e-4)
    assert ledger[1]['stake_uncapped'] == pytest.approx(0.01)
    assert sum(shares) <= T.MAX_GAME + 1e-4


def test_same_bet_in_two_lists_keeps_one_stake_and_counts_once():
    ledger = []
    T.record(ledger, [cand('A', ask=0.48, p=0.52), cand('A', ask=0.48, p=0.52, category='best_play'), cand('B', ask=0.48, p=0.52)], AT)
    a = [e for e in ledger if e['ticker'] == 'A']
    assert len(a) == 2 and a[0]['stake_share'] == a[1]['stake_share'] == pytest.approx(0.01)
    b = next(e for e in ledger if e['ticker'] == 'B')
    assert b['stake_share'] == pytest.approx(0.01)  # A counted once, so B still fits
    assert 'stake_capped_by_game' not in b


def test_recorded_stakes_are_never_changed():
    ledger = []
    T.record(ledger, [cand('A')], AT)
    before = dict(ledger[0])
    T.record(ledger, [cand('B'), cand('C')], AT)
    assert ledger[0] == before


def test_parlays_and_gameless_picks_are_not_game_capped():
    ledger = []
    T.record(ledger, [cand('A', game=None), cand('B', game=None)], AT)
    assert all(e['stake_share'] == pytest.approx(0.02) for e in ledger)


def test_luck_matches_the_formula():
    xs = [0.8, -1, 0.8, 0.8, -1, 0.8, -1, 0.8, 0.8, -1]
    l = T.luck(xs)
    n, mean = len(xs), sum(xs) / len(xs)
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1))
    assert l['n'] == n and l['mean'] == pytest.approx(mean, abs=1e-4) and l['sd'] == pytest.approx(sd, abs=1e-4)
    assert l['t'] == pytest.approx(mean / (sd / math.sqrt(n)), abs=0.01)
    assert l['needed'] == math.ceil((2.33 * sd / mean) ** 2)
    assert l['needed_at_ref'] == math.ceil((2.33 * sd / 0.02) ** 2)
    assert l['verdict'] == 'not_yet'


def test_luck_from_the_note_example():
    # The note's example: -125 (decimal 1.8) at 57.5% has sd about 0.89; a 2% edge needs about 10,700 picks.
    p, d = 0.575, 1.8
    sd = math.sqrt(p * (d - 1) ** 2 + (1 - p) * 1 - (p * d - 1) ** 2)
    assert sd == pytest.approx(0.89, abs=0.01)
    assert math.ceil((2.33 * sd / 0.02) ** 2) == pytest.approx(10_700, rel=0.02)


def test_luck_verdicts():
    assert T.luck([])['verdict'] == 'too_few' and T.luck([0.5])['verdict'] == 'too_few'
    assert T.luck([0.1, 0.1, 0.1])['verdict'] == 'too_few'  # no spread: t undefined
    assert T.luck([0.5, 0.6] * 30)['verdict'] == 'confirmed'
    assert T.luck([-0.5, -0.6] * 30)['verdict'] == 'losing'
    lose = T.luck([1, -1, -1, 1, -1])
    assert lose['verdict'] == 'no_edge' and lose['needed'] is None


def test_tally_reports_luck_for_profit_and_clv():
    es = []
    for i, (pay, clv) in enumerate([(1, 0.02), (0, -0.01), (1, 0.03), (1, 0.0)]):
        es.append(dict(cand(f'X{i}'), result=T.WON if pay else T.LOST, payout=float(pay), stake_share=0.01, clv=clv))
    t = T.tally(es)
    assert t['luck']['profit']['n'] == 4 and t['luck']['clv']['n'] == 4
    assert t['luck']['clv']['mean'] == pytest.approx(0.01)


def test_js_shows_luck_and_parlay_cost():
    js = (ROOT / 'tracker.js').read_text()
    assert 'luckSection(root, s)' in js and 'Skill or luck?' in js
    ex = (ROOT / 'extras.js').read_text()
    assert 'function parlayCost' in ex and 'function capGroup' in ex
    # kalshi_sport.js (NBA) dropped the parlay cost box in v0.21.21: parlay card is header, legs, payout.
    for f in ('daily_picks.js', 'cfb_picks.js'):
        assert 'parlayCost(' in (ROOT / f).read_text(), f
