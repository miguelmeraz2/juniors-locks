"""v0.21.46: the NFL, NBA and college game models. Offline, made-up data only."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'model'), str(ROOT / 'tests')]

import cloud  # noqa: E402
import nba_model as B  # noqa: E402
import nba_picks as N  # noqa: E402
import nfl_model as F  # noqa: E402
import walkforward as W  # noqa: E402
from test_nba_picks import CODES, synthetic_logs  # noqa: E402

NOW = datetime(2026, 12, 1, 15, tzinfo=timezone.utc)


# ------------------------------------------------------------------ shared
def test_walk_never_uses_a_later_game():
    rng = np.random.default_rng(1)
    n = 600
    X, day = rng.normal(size=(n, 3)), np.arange(n)
    Y = X @ np.array([[1., 0], [2, 1], [0, 3]]) + rng.normal(size=(n, 2))
    args = (day, np.repeat([1, 2, 3], 200), day // 7, 10, 5, 2)
    a = W.walk(X, Y, *args)
    changed = Y.copy(); changed[450:] += 100
    b = W.walk(X, changed, *args)
    same = day // 7 <= 450 // 7
    assert np.isnan(a[:196]).all() and np.isfinite(a[203:]).all()
    assert np.allclose(a[same], b[same], equal_nan=True) and not np.allclose(a[-50:], b[-50:])


def test_ratings_find_the_better_team_through_the_schedule():
    rng = np.random.default_rng(2)
    off, dfn, rows = np.array([6., 0, -6, 0]), np.array([0, -5., 0, 5]), []
    for t in range(200):
        h, a = rng.permutation(4)[:2]
        rows += [(t, h, a, 1, 22 + off[h] + dfn[a] + 1.5 + rng.normal(0, 2)), (t, a, h, -1, 22 + off[a] + dfn[h] - 1.5 + rng.normal(0, 2))]
    o, d, mean = W.ratings(np.array(rows, float), 4, 200, 1000, 1000, 1)
    assert np.argmax(o) == 0 and np.argmin(o) == 2 and np.argmin(d) == 1 and np.argmax(d) == 3 and mean == pytest.approx(22, abs=1)
    assert W.ratings(np.array(rows, float), 4, 40, 12, 44, 1) is None     # too few games


def test_logistic_finds_the_curve():
    rng = np.random.default_rng(3)
    x = rng.normal(0, 8, 20000)
    won = (rng.random(20000) < 1 / (1 + np.exp(-.1 * x - .2))).astype(float)
    a, b = W.logistic(x, won)
    assert a == pytest.approx(.2, abs=.05) and b == pytest.approx(.1, abs=.01)


# -------------------------------------------------------------------- NFL
def nfl_data(seasons=range(2017, 2027), last_done=(2026, 8)):
    rng = np.random.default_rng(4)
    teams = sorted(F.PLACES)
    good = dict(zip(teams, rng.normal(0, 5, 32)))
    games, tg, qb, wind = [], [], [], []
    for y in seasons:
        for w in range(1, 11):
            order = rng.permutation(teams)
            for h, a in order.reshape(-1, 2):
                gid, done = f'{y}_{w:02d}_{a}_{h}', (y, w) <= last_done
                mph = float(rng.integers(0, 25))
                hs, as_ = (int(max(0, 25 - mph / 3 + good[t] / 2 - good[u] / 2 + rng.normal(0, 9))) for t, u in ((h, a), (a, h)))
                games.append(dict(game_id=gid, season=y, game_type='REG', week=w, gameday=str((pd.Timestamp(y, 9, 7) + pd.Timedelta(days=7 * w)).date()), gametime='13:00',
                                  home_team=h, away_team=a, home_score=hs if done else np.nan, away_score=as_ if done else np.nan, location='Home',
                                  home_qb_id='QB' + h, away_qb_id='QB' + a, roof='outdoors', wind=np.nan))
                if done:
                    wind.append(dict(game_id=gid, wind=mph))
                    for t in (h, a):
                        tg.append(dict(game_id=gid, team=t, **{n: rng.normal(good[t] / 50, .1) for n in F.NAMES}))
                        qb.append(dict(game_id=gid, posteam=t, id='QB' + t, dropbacks=35, value=35 * (good[t] / 40 + rng.normal(0, .1))))
    return pd.DataFrame(games), tuple(pd.DataFrame(x) for x in (tg, qb, wind))


@pytest.fixture(scope='module')
def nfl():
    games, data = nfl_data()
    run = lambda g, winds=None: F.forecast(g, None, NOW, first=2024, data=data, winds=winds or {})
    return games, run, run(games)


def test_nfl_forecasts_every_coming_game_and_scores_past_ones(nfl):
    _, _, f = nfl
    ahead = f[f.home_score.isna()]
    assert len(ahead) == 32 and ahead[['margin', 'total', 'home_win', 'low', 'high']].notna().all().all()
    assert ((ahead.home_win > 0) & (ahead.home_win < 1) & (ahead.low < ahead.margin) & (ahead.margin < ahead.high)).all()
    m = F.metrics(f[(f.season == 2026) & f.home_score.notna()])
    assert m['winner_accuracy'] > .5 and 0 < m['brier'] < .3


def test_nfl_result_of_a_game_does_not_change_its_own_forecast(nfl):
    games, run, f = nfl
    last = f[f.home_score.notna()].iloc[-1]
    changed = games.copy()
    changed.loc[changed.game_id == last.game_id, 'home_score'] = 70
    g = run(changed)
    before = f.home_score.notna()
    assert np.allclose(f.margin[before], g.margin[before], equal_nan=True) and not np.allclose(f.margin[~before], g.margin[~before])


def test_nfl_backup_quarterback_and_wind_move_the_forecast(nfl):
    games, run, f = nfl
    gid = f[f.home_score.isna()].iloc[0].game_id
    best = max(games.home_qb_id.dropna().unique(), key=lambda q: f[f.home_team == q[2:]].home_qb_value.iloc[-1])
    row = f[f.home_score.isna() & (f.home_team == best[2:])]
    gid = row.iloc[0].game_id if len(row) else gid
    out = games.copy(); out.loc[out.game_id == gid, 'home_qb_id'] = 'UNKNOWN'
    pick = lambda d: d[d.game_id == gid].iloc[0]
    assert pick(run(out)).home_qb_change < 0 and pick(run(out)).margin != pick(f).margin
    assert pick(run(games, {gid: 25.})).wind == 25 and pick(run(games, {gid: 25.})).total < pick(f).total
    assert pick(f).wind == F.WIND_UNKNOWN


def test_nfl_wind_comes_from_the_kickoff_hour(nfl):
    games, _, _ = nfl
    df = F.prepare(games)
    ahead = df[df.home_score.isna()].head(3).assign(gameday=pd.Timestamp('2026-12-03'), roof=['outdoors', 'dome', np.nan], home_team=['BUF', 'NO', 'ATL'])
    hour = lambda h, w: dict(startTime=f'2026-12-03T{h}:00:00-05:00', endTime=f'2026-12-03T{h + 1}:00:00-05:00', windSpeed=w)
    asked = []
    def get(url):
        asked.append(url)
        return dict(forecastHourly='hourly') if 'points' in url else dict(periods=[hour(12, '5 mph'), hour(13, '15 to 20 mph'), hour(14, '3 mph')])
    assert F.wind_forecasts(ahead, NOW, get) == {ahead.game_id.iloc[0]: 20.} and len(asked) == 2   # nothing asked for domes
    assert F.wind_forecasts(ahead, datetime(2026, 11, 1, tzinfo=timezone.utc), get) == {}


def test_nfl_files_from_the_older_model_are_refreshed_first(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud, 'MODEL', tmp_path)
    (tmp_path / 'nfl_results.json').write_text('{"forecasts": []}')
    assert cloud.older_nfl_file()
    (tmp_path / 'nfl_results.json').write_text('{"walk_forward": []}')
    assert not cloud.older_nfl_file()


# -------------------------------------------------------------------- NBA
def test_injury_names_and_age():
    raw = dict(generated_at='2026-12-01T12:00:00+00:00', teams=[dict(team='LA Clippers', abbreviation='LAC', players=[
        dict(player='Nikola Jokić Jr.', status='Out', return_date='2026-12-20'), dict(player="D'Angelo Smith-Jones", status='Day-To-Day')])])
    r = B.injury_report(raw, NOW)
    assert r == {'LAC': {'nikolajokic': ('out', '2026-12-20'), 'dangelosmithjones': ('day-to-day', None)}}
    assert B.injury_report(dict(raw, generated_at='2026-11-20T12:00:00+00:00'), NOW) is None and B.injury_report(None, NOW) is None
    day = pd.Timestamp('2026-12-05')
    assert B.Rotations.chance_out(('out', '2026-12-20'), day) == 1 and B.Rotations.chance_out(('out', '2026-12-04'), day) == .45
    assert B.Rotations.chance_out(None, day) == 0


@pytest.fixture(scope='module')
def nba():
    logs = pd.concat([synthetic_logs(60, s).assign(GAME_DATE=lambda d, y=y: (pd.to_datetime(d.GAME_DATE) + pd.DateOffset(years=y)).dt.strftime('%Y-%m-%d'),
                                                   GAME_ID=lambda d, y=y: '0022' + str(5 + y) + d.GAME_ID.str[5:]) for s, y in ((3, -3), (4, -2), (5, -1), (6, 0))])
    p = N.pairs(logs)
    rows = [dict(player_id=f'{r.code}{i}', player_name=f'{r.code} Player {"ABCDEFGH"[i]}', team_abbreviation=r.code, game_id=r.game_id, min=36 - 3 * i, pts=26 - 3 * i,
                 fgm=9 - i, fga=18 - 2 * i, ftm=4, fta=5, oreb=1, dreb=4, stl=1, ast=4, blk=1, pf=2, tov=2, plus_minus=r.points - r.allowed) for r in p.itertuples() for i in range(8)]
    return p, pd.DataFrame(rows)


def test_nba_star_out_hurts_his_team(nba):
    p, players = nba
    day = p.date.max() + pd.Timedelta(days=2)
    game = [dict(date=f'{day:%Y-%m-%d}', home='BOS', away='MIA', rest=dict(home=2, away=2))]
    rot = B.Rotations(players)
    for r in p.drop_duplicates(['game_id', 'code']).itertuples():
        rot.add(r.game_id, r.code)
    full, short = rot.lineup('BOS', day, {}), rot.lineup('BOS', day, {'BOS': {B.name_key('BOS Player A'): ('out', None)}})
    assert full[0] == 0 and short[0] > 10 and short[2] < full[2]
    past, coming, info = B.forecast(p, players, game, {})
    assert len(coming) == 1 and 0 < coming.home_win[0] < 1 and 150 < coming.total[0] < 290 and info['injuries'] == 'injury report'
    assert past.home_win.notna().sum() > 500 and 8 < info['sd_margin'] < 25
    assert B.forecast(p, players, game, None)[2]['injuries'] == 'who missed the last game'


def test_nba_games_ahead_use_kalshis_schedule_for_rest():
    ev = lambda d, t: dict(date=d, event_teams=t)
    last = {c: pd.Timestamp('2026-12-20') for c in CODES}
    snap = dict(markets=[ev('2026-12-22', 'MIABOS'), ev('2026-12-22', 'MIABOS'), ev('2026-12-23', 'BOSNYK'), ev('2026-12-30', 'LALPHX')], played={'2026-12-22': ['BOS', 'MIA']})
    g = N.games_ahead(snap, last, '2026-12-22')
    assert [(x['date'], x['away'], x['home']) for x in g] == [('2026-12-22', 'MIA', 'BOS'), ('2026-12-23', 'BOS', 'NYK')]
    assert g[0]['rest'] == dict(away=2, home=2) and g[1]['rest'] == dict(away=1, home=3)


# -------------------------------------------------------------- track record
def test_benchmarks_score_every_row_on_the_same_games():
    d = json.loads((ROOT / 'model' / 'benchmarks.json').read_text())
    for s in ('nfl', 'nba', 'cfb'):
        assert {r['games'] for r in d['sports'][s]['benchmarks']} == {d['sports'][s]['games']}
        assert sum(b['n'] for b in d['sports'][s]['calibration']) == d['sports'][s]['calibration_games']


def test_benchmarks_are_shares_not_counts():
    """The Performance page multiplies `right` by 100."""
    data = json.loads((ROOT / 'model/benchmarks.json').read_text())
    for sport in data['sports'].values():
        assert {r['games'] for r in sport['benchmarks']} == {sport['games']}   # all on the same games
        assert all(0.4 < r['right'] < 1 for r in sport['benchmarks'])


def test_a_busy_download_server_is_tried_again():
    calls = []
    def get():
        calls.append(1)
        if len(calls) < 3:
            raise OSError('HTTP Error 503')
        return 'data'
    assert W.again(get, wait=0) == 'data' and len(calls) == 3
    with pytest.raises(OSError):
        W.again(lambda: (_ for _ in ()).throw(OSError('down')), wait=0)
