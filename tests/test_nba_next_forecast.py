"""v0.21.42: next-game NBA projections. No peeking at the game being predicted, absences move teammates, page math matches."""
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import cloud  # noqa: E402
import nba_next_features as F  # noqa: E402
import nba_next_forecast as N  # noqa: E402

TEAMS = ('ATL', 'BOS')


def game(i, rng=None, minutes=30, skip=()):
    """Eight players a side; the first five start."""
    rng = rng or np.random.default_rng(i)
    day = pd.Timestamp('2026-11-01') + pd.Timedelta(days=2 * i)
    box = {}
    for t in TEAMS:
        rows = []
        for j in range(8):
            q = f'{t}{j}'
            if q in skip:
                rows.append([q, q, j % 3, 0, 1, None])
                continue
            pts = int(rng.poisson(20 - 2 * j))
            rows.append([q, q, j % 3, int(j < 5), 0, [minutes, pts, 5, 1, 4, 2, pts, 4, 2, 3, 2, 1, 1, 2, 5 - j]])
        box[t] = rows
    return dict(id=str(i), starts=f'{day:%Y-%m-%d}T23:00:00+00:00', day=f'{day:%Y-%m-%d}', season=2027, type=2, home='ATL', away='BOS', box=box)


GAMES = [game(i) for i in range(12)]


def rows_for(state, sit=None, day='2026-12-01'):
    sides = {t: state.side(t, pd.Timestamp(day), 2027, {f'{t}{j}': j % 3 for j in range(8)}, sit or {}) for t in TEAMS}
    out = state.rows(dict(home='ATL', away='BOS', day=pd.Timestamp(day), season=2027, playoff=False), sides)
    return {r['pid']: r for r in out}


def test_features_never_see_the_game_itself():
    # the starting rates by position come from the first season on file, so give it one before the season tested
    first = [dict(g, id=f'old{g["id"]}', season=2026, starts='2025' + g['starts'][4:], day='2025' + g['day'][4:]) for g in GAMES]
    _, a = N.replay(first + GAMES)
    _, b = N.replay(first + GAMES[:-1] + [game(11, np.random.default_rng(999))])
    cols = [c for c in a.columns if c not in N.NOT_FEATURES]
    last = a.gid == '11'
    assert last.any() and (a.pts[last].to_numpy() != b.pts[last].to_numpy()).any()
    pd.testing.assert_frame_equal(a[cols], b[cols])


def test_adding_a_game_twice_changes_nothing():
    state, _ = N.replay(GAMES)
    before = rows_for(state)['ATL0']
    state.add(N.game_of(GAMES[-1]), N.rows_of(GAMES[-1]))
    assert rows_for(state)['ATL0'] == before


def test_a_star_out_frees_minutes_and_shots_for_teammates_only():
    state, _ = N.replay(GAMES)
    full, short = rows_for(state), rows_for(state, {'ATL0': 1.0})
    assert 'ATL0' in full and 'ATL0' not in short
    assert short['ATL1']['v0'] == pytest.approx(30) and full['ATL1']['v0'] == 0
    assert short['ATL1']['ush'] > full['ATL1']['ush'] and short['ATL5']['st'] == 1 and full['ATL5']['st'] == 0
    assert short['BOS1']['v0'] == 0 and short['BOS1']['ov0'] == pytest.approx(30)
    half = rows_for(state, {'ATL0': F.SIT_CHANCE['Questionable']})
    assert half['ATL1']['v0'] == pytest.approx(15) and 'ATL0' in half


def test_usage_with_the_same_teammates_missing():
    # ATL1 plays 40 minutes in the games ATL0 misses and 30 otherwise.
    games = []
    for i in range(24):
        g = game(i, skip=('ATL0',) if i % 3 == 0 else ())
        if i % 3 == 0:
            g['box']['ATL'][1][5][0] = 40
        games.append(g)
    state, _ = N.replay(games)
    full, short = rows_for(state, day='2026-12-20'), rows_for(state, {'ATL0': 1.0}, day='2026-12-20')
    assert short['ATL1']['al_min20'] > full['ATL1']['al_min20'] + 3 and abs(short['ATL2']['al_min20'] - 30) < .1
    assert short['BOS1']['al_min20'] == full['BOS1']['al_min20']


def test_on_off_impact():
    # BOS loses by 10, but wins by 10 while BOS0 is on the court.
    games = []
    for i in range(12):
        g = game(i)
        for r in g['box']['BOS']:
            r[5][14] = 10 if r[0] == 'BOS0' else 0
        g['box']['BOS'][0][5][1] += -10 + sum(r[5][1] for r in g['box']['ATL']) - sum(r[5][1] for r in g['box']['BOS'])
        games.append(g)
    state, _ = N.replay(games)
    on, diff = state.players['BOS0'].on_off()
    assert on > 0 and diff > on and state.teams['BOS'].margin < 0 < state.teams['ATL'].margin
    r = rows_for(state, {'BOS0': 1.0})
    assert r['BOS1']['im_t'] == pytest.approx(rows_for(state)['BOS1']['im_t'] - 30 * diff / 48)      # he plays 30 minutes
    assert r['ATL1']['im_o'] == r['BOS1']['im_t'] and r['ATL1']['mg_exp'] == pytest.approx(-r['BOS1']['mg_exp'])


def test_rest_uses_a_game_still_to_be_played():
    state, _ = N.replay(GAMES)
    sides = {t: state.side(t, pd.Timestamp('2026-11-27'), 2027, {f'{t}{j}': j % 3 for j in range(8)}, {}) for t in TEAMS}
    g = dict(home='ATL', away='BOS', day=pd.Timestamp('2026-11-27'), season=2027, playoff=False)
    r = {x['pid']: x for x in state.rows(dict(g, last_day={'ATL': pd.Timestamp('2026-11-26')}), sides)}
    assert r['ATL1']['b2b'] == 1 and r['ATL1']['ob2b'] == 0 and r['BOS1']['b2b'] == 0 and r['BOS1']['ob2b'] == 1


REPORT = """                                         Injury Report: 12/20/26 05:00 PM
Game Date    Game Time    Matchup   Team                       Player Name           Current Status   Reason
12/20/2026   03:00 (ET)   WAS@BKN   Washington Wizards          Champagnie, Justin   Out              Injury/Illness - Right Foot Surgery
                                                                                                      Injury/Illness - Mid / Upper Back
                                                                Davis, Anthony       Available
                                    Brooklyn Nets               Porter Jr., Michael  Questionable     Injury/Illness - Illness
12/21/2026   07:00 (ET)   LAL@LAC   Los Angeles Lakers          NOT YET SUBMITTED
                                    LA Clippers                 Leonard, Kawhi       Doubtful         Injury/Illness - Left Knee
"""


def test_official_report():
    r = N.parse_report(REPORT)
    assert r[('2026-12-20', 'WAS')] == {'justinchampagnie': 'Out', 'anthonydavis': 'Available'}
    assert r[('2026-12-20', 'BKN')] == {'michaelporter': 'Questionable'} and r[('2026-12-21', 'LAC')] == {'kawhileonard': 'Doubtful'}
    assert ('2026-12-21', 'LAL') not in r           # not filed yet is not the same as healthy


def sched(i, day, home, away, status='STATUS_SCHEDULED'):
    return dict(id=i, starts=f'{day}T23:00:00+00:00', day=day, season=2027, type=2, state='pre', status=status, home=home, away=away)


def test_each_team_gets_its_first_unfinished_game():
    s = [sched('a', '2026-12-24', 'ATL', 'BOS', 'STATUS_FINAL'), sched('b', '2026-12-25', 'ATL', 'NYK'), sched('c', '2026-12-26', 'BOS', 'ATL'),
         sched('d', '2026-12-26', 'LAL', 'GSW', 'STATUS_POSTPONED')]
    g = N.next_games(s, set())
    assert [(x['id'], x['first_for']) for x in g] == [('b', ['ATL', 'NYK']), ('c', ['BOS'])]
    assert g[1]['last_day'] == {'ATL': '2026-12-25', 'BOS': '2026-12-24'}


def test_box_score_reader():
    names = ['MIN', 'PTS', 'FG', '3PT', 'FT', 'REB', 'AST', 'TO', 'STL', 'BLK', 'OREB', 'DREB', 'PF', '+/-']

    def athlete(i, stats, reason=N.COACH, dnp=False):
        return dict(athlete=dict(id=i, displayName=f'P{i}', position=dict(abbreviation='PG')), starter=True, didNotPlay=dnp, reason=reason, stats=stats)
    team = lambda a, xs: dict(team=dict(abbreviation=a), statistics=[dict(names=names, athletes=xs)])  # noqa: E731
    d = dict(boxscore=dict(players=[team('GS', [athlete(1, ['35', '23', '8-15', '1-4', '6-8', '9', '3', '1', '2', '3', '4', '5', '1', '-5']), athlete(2, [], dnp=True), athlete(3, [], 'LEFT KNEE', True)]),
                                    team('NY', [athlete(4, [])])]))
    g = N.parse_box(d, dict(id='1', starts='', day='', season=2027, type=2, home='GSW', away='NYK'))
    assert g['box']['GSW'][0] == ['1', 'P1', 0, 1, 0, [35, 23, 9, 4, 3, 1, 15, 4, 1, 8, 6, 2, 3, 1, -5]]
    assert [r[4] for r in g['box']['GSW']] == [0, 0, 1]          # a coach's decision was available; a sore knee was not
    x = N.rows_of(g)['GSW'][0]
    assert (x['oreb'], x['tov'], x['fg3a'], x['fg3m'], x['stl'], x['blk'], x['pf']) == (4, 1, 4, 1, 2, 3, 1)


def test_chance_matches_the_distribution_and_the_page():
    from scipy.stats import nbinom
    cases = [(22.4, 3.1, 24.5), (0.7, 1.05, .5), (6.2, 1.4, 5.5), (38.0, 3.6, 0.5), (4.1, 1.3, 11.5)]
    js = f"const M=require({json.dumps(str(ROOT / 'nba_player_model.js'))});console.log(JSON.stringify({json.dumps(cases)}.map(([m,p,l])=>[M.nextOver([m,p],l),M.nextQuantile([m,p],.1),M.nextQuantile([m,p],.9)])))"
    page = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
    for (mu, phi, line), (over, lo, hi) in zip(cases, page):
        d = nbinom(mu / (phi - 1), 1 / phi)
        want = min(.995, max(.005, float(d.sf(math.floor(line)))))
        assert N.chance(mu, phi, line) == pytest.approx(want, abs=1e-9) == over
        assert (lo, hi) == (d.ppf(.1), d.ppf(.9))


def test_page_attaches_by_team_and_name():
    js = f"""const M=require({json.dumps(str(ROOT / 'nba_player_model.js'))});
    const d={{players:[{{name:'Luka Dončić',team:'LAL'}},{{name:'Jaren Jackson Jr.',team:'MEM'}},{{name:'Nobody Here',team:'ATL'}}]}};
    const g={{id:'1',date:'2026-12-25',starts:'x',injuries:{{LAL:'NBA',UTA:'ESPN'}}}};
    const n=M.attachNext(d,{{games:[g],players:[{{name:'Luka Doncic',team:'LAL',game:'1'}},{{name:'Jaren Jackson',team:'UTA',game:'1'}}]}});
    console.log(JSON.stringify([n,d.players.map(p=>p.next&&[p.next.team,p.next.injuries]),M.attachNext(d,null)]))"""
    assert json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout) == [2, [['LAL', 'NBA'], ['UTA', 'ESPN'], None], 0]


def test_small_model_end_to_end(monkeypatch):
    pytest.importorskip('lightgbm')
    monkeypatch.setitem(N.PARAMS, 'min_child_samples', 5)
    monkeypatch.setattr(N, 'THREADS', 1)
    state, rows = N.replay([game(i) for i in range(30)])
    m = N.fit(rows, 2027)
    rosters = {t: {f'{t}{j}': dict(name=f'{t}{j}', pos=j % 3) for j in range(8)} for t in TEAMS}
    g = dict(sched('z', '2027-01-05', 'ATL', 'BOS'), first_for=list(TEAMS), last_day={})
    info, players = N.describe(state, m, [g], rosters, {('2027-01-05', 'ATL'): {F.name_key('ATL1'): 'Out'}}, {})
    by = {p['id']: p for p in players}
    assert info[0]['injuries'] == {'ATL': 'NBA', 'BOS': 'ESPN'} and len(players) == 16
    assert by['ATL1']['out'] and by['ATL1']['status'] == 'Out' and not by['BOS1']['out']
    s = by['BOS0']['stats']
    assert s['pra'][0] == pytest.approx(s['pts'][0] + s['reb'][0] + s['ast'][0], abs=.01) and s['pts'][0] > by['BOS7']['stats']['pts'][0]
    d = dict(schema_version=1, generated_at='x', trained_at='x', data_through='2026-12-29', injury_report=None, games=info, players=players)
    assert N.validate(d)['players'] == 16
    with pytest.raises(ValueError):
        N.validate(dict(d, players=players[:5]))
    with pytest.raises(ValueError):
        N.validate(d, dict(d, data_through='2026-12-30'))


def test_runs_with_every_refresh_before_the_paper_test():
    for mode in ('quick', 'full'):
        plan = cloud.plan(mode)
        assert plan.index('nba-lineup-projections') < plan.index('nba-early-picks')
