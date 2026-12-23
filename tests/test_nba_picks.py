"""v0.21.10: NBA Kalshi picks and the ~2x parlay. Offline, synthetic data only."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import nba_picks as npk  # noqa: E402
import nba_research  # noqa: E402

CODES = sorted(npk.TEAM_NAMES)


def synthetic_logs(n_days=120, seed=3):
    """Team game logs in the NBA Stats layout: every team plays every other day."""
    rng = np.random.default_rng(seed)
    strength = {c: rng.normal(0, 5) for c in CODES}
    rows, gid = [], 0
    for d in range(n_days):
        date = (pd.Timestamp('2025-10-21') + pd.Timedelta(days=2 * d)).strftime('%Y-%m-%d')
        order = rng.permutation(CODES)
        for i in range(0, 30, 2):
            home, away = order[i], order[i + 1]
            gid += 1
            hp = int(112 + strength[home] + 1.5 + rng.normal(0, 11)); ap = int(112 + strength[away] + rng.normal(0, 11))
            if hp == ap:
                hp += 1
            for team, opp, pts, vs in ((home, away, hp, ' vs. '), (away, home, ap, ' @ ')):
                rows.append(dict(GAME_ID=f'00225{gid:05d}', GAME_DATE=date, TEAM_ID=str(1610612700 + CODES.index(team)),
                                 TEAM_NAME=npk.TEAM_NAMES[team], MATCHUP=team + vs + opp, PTS=str(pts), FGA='88', FGM='41',
                                 FG3M='13', FTA='22', OREB='10', DREB='33', TOV='13'))
    return pd.DataFrame(rows)


@pytest.fixture(scope='module')
def logs():
    return npk.pairs(synthetic_logs())


def test_features_match_site_model(logs):
    rows, state = npk.features(logs)
    site = nba_research.features(logs.drop(columns=['code']))
    assert len(rows) == len(site) > 500
    assert np.allclose(np.array([r['x'] for r in rows]), np.array([r[2] for r in site]))
    assert set(state) == set(CODES)


def _market(series, kind, event, suffix, title, strike, yb, ya, oi=500):
    m = dict(ticker=f'{event}-{suffix}', event_ticker=event, title=title, yes_sub_title=title, floor_strike=strike,
             yes_bid_dollars=str(yb), yes_ask_dollars=str(ya), no_bid_dollars=str(round(1 - ya, 2)), no_ask_dollars=str(round(1 - yb, 2)),
             open_interest_fp=str(oi), volume_fp='100', occurrence_datetime='2026-06-19T02:00:00Z', status='active')
    r = npk.normalise(series, kind, m)
    r['fee_multiplier'] = 1.0
    return r


def test_normalise_reads_teams_and_strikes():
    r = _market('KXNBASPREAD', 'spread', 'KXNBASPREAD-25DEC31GSWMEM', 'GSW5', 'Golden State wins by over 4.5 points', 4.5, .4, .42)
    assert r['team'] == 'GSW' and r['date'] == '2025-12-31' and r['strike'] == 4.5
    assert npk.split_event('GSWMEM', set(CODES)) == ('GSW', 'MEM')
    assert npk.split_event('NYKHOU', set(CODES)) == ('NYK', 'HOU')
    assert npk.readable(r, 'yes', npk.TEAM_NAMES) == 'Golden State Warriors win by 5+'
    assert npk.readable(r, 'no', npk.TEAM_NAMES) == 'Golden State Warriors do not win by 5+'
    t = _market('KXNBATOTAL', 'total', 'KXNBATOTAL-25DEC31GSWMEM', '224', 'Over 223.5 points', 223.5, .5, .51)
    assert npk.readable(t, 'no', npk.TEAM_NAMES) == 'Under 223.5 total points'


def _snapshot(prices):
    rows = []
    for i, (away, home, q) in enumerate(prices):
        ev = f'KXNBAGAME-26JUN18{away}{home}'
        rows.append(_market('KXNBAGAME', 'moneyline', ev, home, f'{home} wins', None, round(q - .01, 2), round(q + .01, 2)))
        rows.append(_market('KXNBAGAME', 'moneyline', ev, away, f'{away} wins', None, round(1 - q - .01, 2), round(1 - q + .01, 2)))
        tev = f'KXNBATOTAL-26JUN18{away}{home}'
        for k in (215.5, 225.5, 235.5):
            rows.append(_market('KXNBATOTAL', 'total', tev, str(int(k + .5)), f'Over {k} points', k, .49, .51))
    return dict(retrieved_at='2026-06-18T12:00:00+00:00', markets=rows, errors=[], played={'2026-06-17': [prices[0][0]]})


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(npk, 'now_utc', lambda: datetime(2026, 6, 18, 12, tzinfo=timezone.utc))


def test_no_weight_means_no_edges_and_no_parlay(logs, frozen):
    snap = _snapshot([('GSW', 'MEM', .5), ('NYK', 'HOU', .6), ('ATL', 'PHX', .45)])
    out = npk.build('2026-06-18', snap, logs, {'w': 0.0, 'games': 0})
    assert len(out['games']) == 3
    assert out['top_picks'] == [] and out['parlay'] is None
    assert all(lg['model_prob'] == lg['market_prob'] for lg in out['picks'])
    assert all(lg['model_prob'] == lg['market_prob'] for lg in out['parlay_pool'])
    g = out['games'][0]
    assert {'model', 'kalshi_home_win', 'kalshi_total'} <= set(g)
    # Back-to-back from Kalshi's schedule even when the game logs miss it.
    gsw = next(x for x in out['games'] if x['away'] == 'GSW')
    assert gsw['rest']['away'] == 1 and 'GSW' in gsw['back_to_back']


def test_top_picks_are_even_money_and_beat_kalshi(logs, frozen):
    snap = _snapshot([(a, h, q) for (a, h), q in zip([('GSW', 'MEM'), ('NYK', 'HOU'), ('ATL', 'PHX'), ('MIA', 'CHI'), ('BKN', 'DET')],
                                                       (.5, .55, .45, .7, .3))])
    out = npk.build('2026-06-18', snap, logs, {'w': 1.0, 'games': 500})
    assert out['top_picks'], 'a full-weight model on random data should disagree with 50c somewhere'
    assert len(out['top_picks']) <= npk.TOP_PICKS
    assert len({lg['game_key'] for lg in out['top_picks']}) == len(out['top_picks'])
    for lg in out['top_picks']:
        assert npk.PICK_PRICE[0] <= lg["ask"] <= npk.PICK_PRICE[1] and lg["edge"] > 0
        assert lg['edge'] == pytest.approx(lg['model_prob'] - lg['ask'] - lg['fee'], abs=1e-4)
    edges = [lg['edge'] for lg in out['top_picks']]
    assert edges == sorted(edges, reverse=True)


def _leg(game, ask, p):
    fee = npk.kalshi.fee_per_contract(ask)
    return dict(game_key=game, ask=ask, cost=ask + fee, model_prob=p, market_prob=ask, model_raw=p, edge=p - ask - fee, flags=[], occurs='')


def test_parlay_targets_about_2x_with_every_leg_beating_kalshi():
    legs = [_leg('a', .70, .76), _leg('b', .72, .78), _leg('c', .55, .52), _leg('d', .85, .90), _leg('d', .66, .70), _leg('e', .30, .40)]
    p = npk.choose_parlay(legs)
    assert p and 2 <= len(p['legs']) <= npk.PARLAY_MAX_LEGS
    assert npk.PARLAY_TARGET[0] <= p['payout_multiple'] <= npk.PARLAY_TARGET[1]
    assert all(lg['edge'] > 0 for lg in p['legs'])
    assert len({lg['game_key'] for lg in p['legs']}) == len(p['legs'])
    assert 'c' not in {lg['game_key'] for lg in p['legs']}  # negative edge never used
    assert p['combined_model_prob'] == pytest.approx(np.prod([lg['model_prob'] for lg in p['legs']]), abs=1e-4)


def test_parlay_none_when_nothing_beats_kalshi():
    assert npk.choose_parlay([_leg('a', .70, .66), _leg('b', .72, .70)]) is None


def test_candle_prices_are_home_win_probabilities():
    c = lambda b, a: dict(yes_bid=dict(close_dollars=str(b)), yes_ask=dict(close_dollars=str(a)))
    candles = {'KXNBAGAME-26JAN05PHXHOU': dict(ticker='KXNBAGAME-26JAN05PHXHOU-PHX', candles=[c(.30, .32), c(.34, .36)]),
               'KXNBAGAME-26JAN06GSWMEM': dict(ticker='KXNBAGAME-26JAN06GSWMEM-MEM', candles=[c(.60, .62)]),
               'KXNBAGAME-26JAN07ATLMIA': dict(ticker='KXNBAGAME-26JAN07ATLMIA-ATL', candles=[c(.30, .45)])}  # too wide
    prices = npk.candles_to_prices(candles)
    assert prices['2026-01-05:PHXHOU'] == pytest.approx(1 - .35)
    assert prices['2026-01-06:GSWMEM'] == pytest.approx(.61)
    assert '2026-01-07:ATLMIA' not in prices


def test_archived_candles_use_close_not_close_dollars():
    c = dict(yes_bid=dict(close='0.70'), yes_ask=dict(close='0.72'))
    prices = npk.candles_to_prices({'KXNBAGAME-26JAN01UTALAC': dict(ticker='KXNBAGAME-26JAN01UTALAC-LAC', candles=[c])})
    assert prices['2026-01-01:UTALAC'] == pytest.approx(.71)


def test_consensus_parlay_only_uses_agreed_main_lines():
    def leg(game, ask, raw, mid, main=True):
        lg = _leg(game, ask, mid)
        lg.update(model_raw=raw, market_prob=mid, main=main)
        return lg
    legs = [leg('a', .80, .84, .79), leg('b', .64, .72, .63), leg('c', .64, .90, .63),  # c: model 27 pts away
            leg('d', .70, .40, .69), leg('e', .70, .75, .69, main=False)]
    p = npk.choose_parlay(legs, 'consensus')
    assert p and p['mode'] == 'consensus'
    assert {lg['game_key'] for lg in p['legs']} == {'a', 'b'}
    assert npk.choose_parlay(legs, 'edge') is None  # no leg's blended chance beats the price


def test_player_props_reach_the_bet_builder_pool_only(logs, frozen):
    # v0.21.35: Kalshi's NBA player props go into parlay_pool (so "Player props only" works in the
    # Bet Builder) at Kalshi's own price, and never into picks, leans or the parlay of the day.
    snap = _snapshot([('GSW', 'MEM', .5), ('NYK', 'HOU', .6), ('ATL', 'PHX', .45)])
    for away, home, player, code in (('GSW', 'MEM', 'Stephen Curry', 'GSWSCURRY30'), ('NYK', 'HOU', 'Alperen Sengun', 'HOUASENGUN28'),
                                     ('ATL', 'PHX', 'Trae Young', 'ATLTYOUNG11')):
        ev = f'KXNBAPTS-26JUN18{away}{home}'
        for n, (yb, ya) in ((20, (.62, .64)), (25, (.44, .46)), (30, (.24, .26))):
            snap['markets'].append(_market('KXNBAPTS', 'prop', ev, f'{code}-{n}', f'{player}: {n}+ points', n - .5, yb, ya))
    r = next(m for m in snap['markets'] if m['kind'] == 'prop')
    assert r['player'] == 'Stephen Curry' and r['stat'] == 'points'
    assert npk.readable(r, 'yes', npk.TEAM_NAMES) == 'Stephen Curry: 20+ points'
    assert npk.readable(r, 'no', npk.TEAM_NAMES) == 'Stephen Curry: under 20 points'
    out = npk.build('2026-06-18', snap, logs, {'w': 0.0, 'games': 0})
    props = [lg for lg in out['parlay_pool'] if lg['kind'] == 'prop']
    assert len({lg['game'] for lg in props}) == 3
    assert {lg['team'] for lg in props} == {'GSW', 'HOU', 'ATL'}
    assert all(lg['model_prob'] == lg['market_prob'] and lg['player'] for lg in props)
    assert not any(lg['kind'] == 'prop' for lg in out['picks'] + out['leans'] + out['top_picks'])
    assert out['parlay'] is None or not any(lg['kind'] == 'prop' for lg in out['parlay']['legs'])
    assert out['props_priced'] == 18


def _props_snapshot():
    snap = _snapshot([('GSW', 'MEM', .5), ('NYK', 'HOU', .6), ('ATL', 'PHX', .45)])
    for away, home, player, code in (('GSW', 'MEM', 'Stephen Curry', 'GSWSCURRY30'), ('NYK', 'HOU', 'Alperen Sengun', 'HOUASENGUN28')):
        ev = f'KXNBAPTS-26JUN18{away}{home}'
        for n, (yb, ya) in ((20, (.62, .64)), (25, (.44, .46)), (30, (.40, .42))):
            snap['markets'].append(_market('KXNBAPTS', 'prop', ev, f'{code}-{n}', f'{player}: {n}+ points', n - .5, yb, ya))
    return snap


CURRY, SENGUN = 'KXNBAPTS-26JUN18GSWMEM-GSWSCURRY30-', 'KXNBAPTS-26JUN18NYKHOU-HOUASENGUN28-'


def test_tested_player_model_puts_props_in_best_plays(logs, frozen):
    model = dict(weight=.5, min_edge=.02, probs={CURRY + '20': .95, CURRY + '25': .75, CURRY + '30': .60, SENGUN + '25': .47})
    out = npk.build('2026-06-18', _props_snapshot(), logs, {'w': 0.0, 'games': 0}, model)
    # 20+ costs 64c (out of the price range); 25+ and 30+ are the same player; Sengun has no edge.
    assert [lg['ticker'] for lg in out['best_plays']] == [CURRY + '25']
    lg = out['best_plays'][0]
    assert lg['side'] == 'yes' and lg['model_raw'] == .75 and lg['model_prob'] == pytest.approx(.6)  # halfway from 45c to 75%
    assert lg['edge'] == pytest.approx(.6 - .46 - lg['fee'], abs=1e-4)
    assert not any(x['kind'] == 'prop' for x in out['picks'] + out['leans'] + out['top_picks'])
    # A player already in today's record keeps that first bet.
    rec = dict(category='best_play', sport='nba', date='2026-06-18', kind='prop', game=lg['game'], label='Stephen Curry: 30+ points', ticker=CURRY + '30', side='yes')
    again = npk.build('2026-06-18', _props_snapshot(), logs, {'w': 0.0, 'games': 0}, model, [rec])
    assert [x['ticker'] for x in again['best_plays']] == [CURRY + '30']


def test_untested_player_model_changes_nothing(logs, frozen, tmp_path):
    import json
    f = tmp_path / npk.PROP_MODEL
    good = dict(passed=True, date='2026-06-18', weight=.5, min_edge=.02, probs={CURRY + '25': .75, CURRY + '30': None})
    assert npk.load_prop_model(f, '2026-06-18') is None  # no file
    for bad in (dict(good, passed=False), dict(good, passed='yes'), dict(good, date='2026-06-17'), dict(good, weight=0), dict(good, probs=[]), []):
        f.write_text(json.dumps(bad))
        assert npk.load_prop_model(f, '2026-06-18') is None
    f.write_text(json.dumps(good))
    assert npk.load_prop_model(f, '2026-06-18') == dict(weight=.5, min_edge=.02, probs={CURRY + '25': .75})
    out = npk.build('2026-06-18', _props_snapshot(), logs, {'w': 0.0, 'games': 0})
    assert out['best_plays'] == []
