"""v0.21.6: checks for the Kalshi reader and the daily picks / parlay builder.

Runs offline on synthetic data: no network, no model files needed.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import kalshi  # noqa: E402
import daily_picks as dp  # noqa: E402


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    # The fixture slate is dated 2026-12-13. Pin "now" to that morning so legs are
    # never flagged "Game has started" just because the suite runs on a later day.
    from datetime import datetime, timezone
    monkeypatch.setattr(dp, 'now_utc', lambda: datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc))


def test_fee_matches_published_formula():
    # 10 contracts at 50c: 0.07*10*0.25 = 0.175 -> rounds up to 0.18 -> 1.8c each
    assert kalshi.fee_per_contract(0.5, 10) == pytest.approx(0.018)
    # 1 contract at 50c: 0.0175 -> 0.02
    assert kalshi.fee_per_contract(0.5, 1) == pytest.approx(0.02)
    # 10 at 92c: 0.07*10*0.92*0.08 = 0.05152 -> 0.06
    assert kalshi.fee_per_contract(0.92, 10) == pytest.approx(0.006)
    assert kalshi.fee_per_contract(0.0) == 0 and kalshi.fee_per_contract(1.0) == 0
    assert kalshi.fee_per_contract(0.5, 10, multiplier=0) == 0


def test_event_parsing_and_team_split():
    ev = kalshi.parse_event('KXNFLGAME-26DEC13BUFGB')
    assert ev == {'date': '2026-12-13', 'teams': 'BUFGB', 'time': None}
    ev = kalshi.parse_event('KXCODGAME-26DEC131530TEXPAR')
    assert ev['date'] == '2026-12-13' and ev['teams'] == 'TEXPAR'
    known = {'NYG', 'SEA', 'LAR', 'SF', 'LAC', 'LV'}
    assert kalshi.split_teams('NYGSEA', known) == ('NYG', 'SEA')
    assert kalshi.split_teams('LARSF', known) == ('LAR', 'SF')
    assert kalshi.split_teams('LACLV', known) == ('LAC', 'LV')


def _m(ticker, event, title, label, strike=None, yb=.5, ya=.51, oi=1000, kind='GAME'):
    return {'ticker': ticker, 'event_ticker': event, 'title': title, 'yes_sub_title': label, 'floor_strike': strike,
            'yes_bid_dollars': str(yb), 'yes_ask_dollars': str(ya), 'no_bid_dollars': str(round(1 - ya, 2)),
            'no_ask_dollars': str(round(1 - yb, 2)), 'open_interest_fp': str(oi), 'volume_fp': '10',
            'occurrence_datetime': '2026-12-13T18:00:00Z', 'status': 'active', 'rules_primary': ''}


def test_prop_team_assignment_uses_real_codes(monkeypatch):
    # A NYG player whose name starts with S must not be read as team "NYGS".
    markets = {
        'KXNFLGAME': [_m('KXNFLGAME-26DEC13NYGSEA-NYG', 'KXNFLGAME-26DEC13NYGSEA', 'New York G wins', 'New York G'),
                      _m('KXNFLGAME-26DEC13NYGSEA-SEA', 'KXNFLGAME-26DEC13NYGSEA', 'Seattle wins', 'Seattle')],
        'KXNFLRSHYDS': [_m('KXNFLRSHYDS-26DEC13NYGSEA-NYGCSKATTEBO44-50', 'KXNFLRSHYDS-26DEC13NYGSEA', 'Cam Skattebo: 50+ rushing yards', 'Cam Skattebo: 50+', 49.5),
                        _m('KXNFLRSHYDS-26DEC13NYGSEA-SEAZCHARBONNET26-50', 'KXNFLRSHYDS-26DEC13NYGSEA', 'Zach Charbonnet: 50+ rushing yards', 'x', 49.5)],
    }
    monkeypatch.setattr(kalshi, 'fetch_series', lambda s: markets.get(s, []))
    monkeypatch.setattr(kalshi, '_get', lambda path, params: {'series': {'fee_multiplier': 1}})
    snap = kalshi.snapshot(['KXNFLGAME', 'KXNFLRSHYDS'])
    props = {r['player']: r for r in snap['markets'] if r['kind'] == 'prop'}
    assert props['Cam Skattebo']['team'] == 'NYG'
    assert props['Zach Charbonnet']['team'] == 'SEA'
    assert all(r['home'] == 'SEA' and r['away'] == 'NYG' for r in snap['markets'])
    assert props['Cam Skattebo']['url'] == 'https://kalshi.com/markets/kxnflrshyds/event/kxnflrshyds-26dec13nygsea'


def _games_csv(tmp_path):
    rng = np.random.default_rng(0)
    rows = []
    teams = ['AAA', 'BBB', 'CCC', 'DDD']
    for i in range(3000):
        line = float(rng.choice([-7, -3, -2.5, 1, 3, 6.5]))
        margin = int(round(line + rng.normal(0, 13)))
        rows.append(dict(game_id=f'g{i}', season=2010 + i // 300, game_type='REG', week=1, gameday='2015-09-10', gametime='13:00',
                         away_team='AAA', home_team='BBB', away_score=20, home_score=20 + margin, spread_line=line, total_line=44.5,
                         home_moneyline=None, away_moneyline=None, roof='outdoors', temp=50, wind=5, location='Home',
                         home_qb_name='Q1', away_qb_name='Q2'))
    rows.append(dict(game_id='up1', season=2026, game_type='REG', week=14, gameday='2026-12-13', gametime='13:00', away_team='CCC',
                     home_team='DDD', away_score=None, home_score=None, spread_line=3.0, total_line=44.5, home_moneyline=-150,
                     away_moneyline=130, roof='dome', temp=None, wind=None, location='Home', home_qb_name='Q3', away_qb_name='Q4'))
    p = tmp_path / 'games.csv'
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


def _snapshot():
    def m(kind, team, strike, yb, ya, oi=1000, title=None):
        series = {'moneyline': 'KXNFLGAME', 'spread': 'KXNFLSPREAD', 'total': 'KXNFLTOTAL'}[kind]
        return dict(ticker=f'{series}-26DEC13CCCDDD-{team}{strike or ""}', event=f'{series}-26DEC13CCCDDD', series=series, sport='nfl',
                    kind=kind, stat=None, title=title or f'{team} {kind} {strike}', yes_label=title or f'{team} {kind} {strike}', rules='',
                    date='2026-12-13', event_teams='CCCDDD', strike=strike, yes_bid=yb, yes_ask=ya, no_bid=round(1 - ya, 2),
                    no_ask=round(1 - yb, 2), last=None, volume=10, open_interest=oi, occurs='2026-12-13T18:00:00Z', close_time=None,
                    status='active', team=team, away='CCC', home='DDD', fee_multiplier=1.0, url='https://kalshi.com/x')
    mk = [m('moneyline', 'DDD', None, .58, .59), m('moneyline', 'CCC', None, .41, .42),
          m('spread', 'DDD', 2.5, .49, .50), m('spread', 'DDD', 6.5, .30, .31), m('spread', 'CCC', 2.5, .36, .37, oi=10),
          m('total', 'GAME', 30.5, .90, .91, title='Over 30.5'), m('total', 'GAME', 44.5, .49, .50, title='Over 44.5')]
    return dict(retrieved_at='2026-12-13T07:00:00+00:00', markets=mk, errors=[], fee_note='')


def _fake_backtest(df):
    h = df[df.home_score.notna()]
    hm = pd.DataFrame(dict(line=np.r_[h.spread_line, -h.spread_line], margin=np.r_[h.home_score - h.away_score, h.away_score - h.home_score]))
    ht = pd.DataFrame(dict(line=h.total_line, total=h.home_score + h.away_score))
    names = ['off_epa', 'def_epa_allowed', 'off_success', 'def_success_allowed', 'dropback_epa', 'redzone_epa', 'games']
    eff = dict(home=dict(zip(names, [0.05, -0.02, .46, .44, .1, .2, 8])), away=dict(zip(names, [0.0, 0.01, .45, .45, .0, .1, 8])))
    return dict(hist_margin=hm, hist_total=ht, weights=dict(margin=0.0, total=0.1), resid_m=np.zeros(10), resid_t=np.zeros(10),
                games=len(h), folds=[], lean_spread=[], lean_total=[], seasons=[2022, 2026],
                preds={'up1': dict(home_margin=5.0, total=47.0, home_pts=26.0, away_pts=21.0, efficiency=eff)})


def test_build_prices_rank_and_parlay(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, 'nfl_team_backtest', _fake_backtest)
    monkeypatch.setattr(dp, 'PICK_MIN_OI', 0)
    out = dp.build('2026-12-13', _snapshot(), _games_csv(tmp_path), tmp_path, tmp_path / 'none.json', tmp_path / 'none.json', None, None)
    json.dumps(out, allow_nan=False)
    assert out['markets_seen'] == 7
    for p in out['picks']:
        assert 0 < p['model_prob'] < 1 and 0 < p['ask'] < 1
        assert p['edge'] == pytest.approx(p['model_prob'] - p['ask'] - p['fee'], abs=2e-4)
        assert p['cost'] == pytest.approx(p['ask'] + p['fee'], abs=2e-4)
    # sorted by edge, one side per contract
    edges = [p['edge'] for p in out['picks']]
    assert edges == sorted(edges, reverse=True)
    # v0.21.18: the parlay builder's pool, one side per contract, no flags, 12-90c.
    pool = out['parlay_pool']
    assert pool and len({lg['ticker'] for lg in pool}) == len(pool)
    assert all(0.12 <= lg['ask'] <= 0.90 and 'flags' not in lg and 'why' not in lg for lg in pool)
    assert len({p['ticker'] for p in out['picks']}) == len(out['picks'])
    # thin market (10 open) never appears
    assert not any(p['open_interest'] == 10 for p in out['picks'])
    # P(win by > k) falls as k rises; moneyline >= cover 2.5
    by = {(p['ticker'], p['side']): p['model_prob'] for p in out['picks']}
    g = out['games'][0]
    assert g['blend']['home_margin'] == 3.0  # weight 0: stays on the line
    # one leg per game: this slate has one game, so at most one leg
    assert out['parlay'] is None or len(out['parlay']['legs']) == 1
    if out['parlay']:
        leg = out['parlay']['legs'][0]
        assert out['parlay']['combined_model_prob'] == pytest.approx(leg['model_prob'], abs=1e-4)
        assert leg['edge'] >= dp.EDGE_FLOOR and leg['ask'] <= dp.MAX_LEG_PRICE


def test_cover_probabilities_are_monotone(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, 'nfl_team_backtest', _fake_backtest)
    monkeypatch.setattr(dp, 'MIN_OPEN_INTEREST', 0)
    monkeypatch.setattr(dp, 'PICK_PRICE', (0.0, 1.0))
    monkeypatch.setattr(dp, 'PICK_MIN_OI', 0)
    snap = _snapshot()
    out = dp.build('2026-12-13', snap, _games_csv(tmp_path), tmp_path, tmp_path / 'x', tmp_path / 'x', None, None)
    # Recompute every yes-probability from the internal legs via a second build with all sides kept.
    yes = {}
    for p in out['picks']:
        q = p['model_prob'] if p['side'] == 'yes' else 1 - p['model_prob']
        yes[p['ticker']] = q
    win = yes.get('KXNFLGAME-26DEC13CCCDDD-DDD')
    c25 = yes.get('KXNFLSPREAD-26DEC13CCCDDD-DDD2.5')
    c65 = yes.get('KXNFLSPREAD-26DEC13CCCDDD-DDD6.5')
    assert win is not None and c25 is not None and c65 is not None
    assert win > c25 > c65
    o30 = yes['KXNFLTOTAL-26DEC13CCCDDD-GAME30.5']; o44 = yes['KXNFLTOTAL-26DEC13CCCDDD-GAME44.5']
    assert o30 > o44


def test_qb_change_and_flags_exclude_legs(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, 'nfl_team_backtest', _fake_backtest)
    p = _games_csv(tmp_path)
    df = pd.read_csv(p)
    # Team DDD's last completed game had a different QB than today's listed starter.
    df.loc[len(df)] = dict(game_id='last', season=2026, game_type='REG', week=13, gameday='2026-12-06', gametime='13:00', away_team='AAA',
                           home_team='DDD', away_score=10, home_score=20, spread_line=1, total_line=40, location='Home',
                           home_qb_name='Someone Else', away_qb_name='Q2')
    df.to_csv(p, index=False)
    out = dp.build('2026-12-13', _snapshot(), p, tmp_path, tmp_path / 'x', tmp_path / 'x', None, None)
    assert any('QB change' in f for f in out['games'][0]['flags'])
    assert out['picks'] == [] and out['parlay'] is None


def test_cdl_is_comparison_only(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, 'nfl_team_backtest', _fake_backtest)
    cdl = tmp_path / 'cdl_results.json'
    cdl.write_text(json.dumps({'upcoming': [{'date': '2026-12-13T20:30:00Z', 'team1': 'OpTic Texas', 'team2': 'Paris Gentle Mates',
                                             'python_forecast': {'p_win': 0.56}}]}))
    snap = _snapshot()
    for team, yb, ya in (('TEX', .60, .61), ('PAR', .39, .40)):
        snap['markets'].append(dict(ticker=f'KXCODGAME-26DEC131530TEXPAR-{team}', event='KXCODGAME-26DEC131530TEXPAR', series='KXCODGAME',
                                    sport='cdl', kind='moneyline', stat=None, date='2026-12-13', event_teams='TEXPAR', strike=None,
                                    title=f'Will {"OpTic Texas" if team == "TEX" else "Paris Gentle Mates"} win the OpTic Texas vs. Paris Gentle Mates match?',
                                    yes_label='OpTic Texas' if team == 'TEX' else 'Paris Gentle Mates', yes_bid=yb, yes_ask=ya,
                                    no_bid=round(1 - ya, 2), no_ask=round(1 - yb, 2), open_interest=5000, volume=1, occurs='2026-12-14T00:30:00Z',
                                    url='https://kalshi.com/x', fee_multiplier=1.0, team=team))
    out = dp.build('2026-12-13', snap, _games_csv(tmp_path), tmp_path, tmp_path / 'x', cdl, None, None)
    assert {r['team'] for r in out['cdl_compare']} == {'OpTic Texas', 'Paris Gentle Mates'}
    tex = [r for r in out['cdl_compare'] if r['team'] == 'OpTic Texas'][0]
    assert tex['model_prob'] == pytest.approx(0.56) and tex['kalshi_mid'] == pytest.approx(0.605)
    par = [r for r in out['cdl_compare'] if r['team'] == 'Paris Gentle Mates'][0]
    assert par['model_prob'] == pytest.approx(0.44)
    assert not any(p['sport'] == 'cdl' for p in out['picks'])
    assert not out['parlay'] or not any(p['sport'] == 'cdl' for p in out['parlay']['legs'])


def _leg(game, kind, ask, p, player=None):
    fee = 0.01
    return dict(sport='nfl', game_key=f'nfl:2026-12-14:{game}', game=game, kind=kind, player=player, label=f'{game} {kind} {player}',
                ask=ask, cost=ask + fee, model_prob=p, market_prob=ask, edge=p - ask - fee, starts=None, flags=[])


def test_parlay_aims_for_about_2x_one_leg_per_game():
    legs = [_leg(g, 'total', a, a + 0.01) for g, a in (('A@B', 0.9), ('C@D', 0.8), ('E@F', 0.75), ('G@H', 0.7), ('I@J', 0.65))]
    p = dp.choose_parlay(legs, dp.PARLAY_TARGET, 'x', 'y')
    assert p and not p['same_game']
    assert dp.PARLAY_TARGET[0] <= p['payout_multiple'] <= dp.PARLAY_TARGET[1]
    assert len({l['game_key'] for l in p['legs']}) == len(p['legs']) >= 2
    # nothing reaches the target -> no forced parlay
    assert dp.choose_parlay(legs[:1] + [_leg('C@D', 'total', 0.9, 0.91)], dp.PARLAY_TARGET, 'x', 'y') is None


def test_parlay_single_game_left_uses_distinct_players_and_is_marked():
    legs = [_leg('PIT@JAX', 'total', 0.92, 0.93), _leg('PIT@JAX', 'spread', 0.9, 0.92),
            _leg('PIT@JAX', 'prop', 0.85, 0.86, 'P1'), _leg('PIT@JAX', 'prop', 0.84, 0.85, 'P1'),
            _leg('PIT@JAX', 'prop', 0.7, 0.71, 'P2'), _leg('PIT@JAX', 'prop', 0.8, 0.8, 'P3')]
    p = dp.choose_parlay(legs, dp.PARLAY_TARGET, 'x', 'y')
    assert p and p['same_game'] and 'same game' in p['note']
    assert dp.PARLAY_TARGET[0] <= p['payout_multiple'] <= dp.PARLAY_TARGET[1]
    assert sum(l['kind'] != 'prop' for l in p['legs']) <= 1
    players = [l['player'] for l in p['legs'] if l['kind'] == 'prop']
    assert len(players) == len(set(players))


def _play(player, line, edge, side='yes', kind='prop'):
    label = f'{player}: {line}+ receptions' if kind == 'prop' else f'{player} wins by {line}+'
    return dict(ticker=f'T-{player}-{line}', side=side, kind=kind, game='A @ B', player=player, label=label, edge=edge)


def test_best_plays_need_an_edge_and_one_bet_per_player():
    # v0.21.27: nothing at or below zero edge after the fee, and one line per player or game market.
    top = [_play('P1', 4, 0.03), _play('P1', 5, 0.02), _play('BUF', 3, 0.02, kind='spread'), _play('BUF', 7, 0.01, kind='spread'),
           _play('P2', 4, 0.0), _play('P3', 4, -0.004)]
    assert [p['ticker'] for p in dp.choose_best_plays(top)] == ['T-P1-4', 'T-BUF-3']
    assert dp.choose_best_plays(top[-2:]) == []


def test_best_plays_keep_the_players_first_bet_of_the_day():
    row = dict(_play('P1', 5, 0.01), category='best_play', sport='nfl', date='2026-12-13')
    shown = dp.shown_plays([row, dict(row, ticker='T-P1-9'), dict(row, date='2026-12-12', label='P2: 4+ receptions'),
                            dict(row, category='model_pick', label='P3: 4+ receptions')], '2026-12-13')
    assert shown == {('p', 'P1'): ('T-P1-5', 'yes')}
    # The first bet still has an edge: it stays. A new line on the same player is never added.
    assert [p['ticker'] for p in dp.choose_best_plays([_play('P1', 4, 0.05), _play('P1', 5, 0.01), _play('P2', 4, 0.01)], shown)] == ['T-P1-5', 'T-P2-4']
    assert dp.choose_best_plays([_play('P1', 4, 0.05), _play('P1', 5, 0.01, side='no')], shown) == []
