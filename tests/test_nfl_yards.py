"""NFL player projections: rushing, passing and receiving. Synthetic league, no network."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import daily_picks as dp  # noqa: E402
import nfl_player_forecast as npf  # noqa: E402
import nfl_receiving as nr  # noqa: E402
import nfl_yards as ny  # noqa: E402

TEAMS = ['AAA', 'BBB', 'CCC', 'DDD', 'EEE', 'FFF', 'GGG', 'HHH']
SEASON, WEEK, TODAY = 2026, 9, '2026-11-01'


def day(s, w):
    return (pd.Timestamp(f'{s}-09-06') + pd.Timedelta(weeks=w - 1)).strftime('%Y-%m-%d')


@pytest.fixture(scope='module')
def league():
    rng = np.random.default_rng(1)
    games, stats, snaps, rosters, depth = [], [], [], [], []
    for s in range(2022, 2027):
        for w in range(1, 13 if s < SEASON else 11):
            order = rng.permutation(TEAMS); played = s < SEASON or w < WEEK
            for h, a in zip(order[:4], order[4:]):
                games.append(dict(game_id=f'{s}_{w}_{a}_{h}', season=s, game_type='REG', week=w, gameday=day(s, w), home_team=h, away_team=a,
                                  home_score=20.0 if played else np.nan, spread_line=float(rng.integers(-7, 8)), total_line=44.5, roof='outdoors',
                                  home_qb_id=h + '-QB', away_qb_id=a + '-QB'))
                for t, o in ((h, a), (a, h)):
                    for who, pos in (('QB', 'QB'), ('RB1', 'RB'), ('RB2', 'RB'), ('WR1', 'WR'), ('WR2', 'WR'), ('TE1', 'TE')):
                        pid = f'{t}-{who}'; name = f'{t.title()} {who.title().replace("1", "One").replace("2", "Two")}'
                        if s < SEASON or w <= WEEK:
                            rosters.append(dict(season=s, week=w, team=t, position=pos, status='ACT', gsis_id=pid, full_name=name))
                        if pos != 'QB':
                            depth.append(dict(season=s if s < 2025 else 0, week=w if s < 2025 else 0, team=t, gsis_id=pid, dep=int(who[-1]), spot=pos,
                                              day='' if s < 2025 else (pd.Timestamp(day(s, w)) - pd.Timedelta(days=1)).strftime('%Y-%m-%d')))
                        if not played:
                            continue
                        c = {'QB': 4, 'RB1': 17, 'RB2': 6}.get(who, 0); c += int(rng.integers(-2, 3)) if c else 0; att = 33 if pos == 'QB' else 0
                        tg = {'RB1': 4, 'RB2': 2, 'WR1': 10, 'WR2': 6, 'TE1': 5}.get(who, 0); tg += int(rng.integers(-1, 2)) if tg else 0
                        ypc = {'RB': 7, 'WR': 13, 'TE': 10, 'QB': 0}[pos]; caught = round(tg * .7)
                        stats.append(dict(player_id=pid, player_display_name=name, position=pos, season=s, week=w, season_type='REG', team=t, opponent_team=o,
                                          attempts=att, passing_yards=float(rng.normal(230, 50)) if att else 0.0, passing_air_yards=260.0 if att else 0.0,
                                          sacks_suffered=2, carries=c, rushing_yards=float(c * rng.normal(4.3, 1)), targets=tg, completions=22 if att else 0,
                                          passing_epa=2.0 if att else 0.0, receptions=caught, receiving_yards=float(caught * rng.normal(ypc, 2)), receiving_air_yards=float(tg * ypc * .7),
                                          receiving_yards_after_catch=caught * 4.0, receiving_first_downs=caught // 2))
                        snaps.append(dict(season=s, week=w, team=t, player=name, offense_pct=(pct := {'QB': 1.0, 'RB1': .7, 'RB2': .3, 'WR1': .9, 'WR2': .7, 'TE1': .8}[who]), offense_snaps=int(65 * pct)))
    inj = pd.DataFrame(columns=['season', 'week', 'gsis_id', 'report_status', 'practice_status'])
    return dict(stats=pd.DataFrame(stats), snaps=pd.DataFrame(snaps), injuries=inj, rosters=pd.DataFrame(rosters), depth=pd.DataFrame(depth)), pd.DataFrame(games)


@pytest.fixture(scope='module')
def built(league):
    return ny.build(*league, SEASON, WEEK, TODAY)


def est(out, stat='rushing_yards'):
    return {x['id']: x['estimate'] for x in out['models'][stat]['players']}


def test_builds_a_valid_week(built):
    json.dumps(built, allow_nan=False)
    info = ny.validate(built)
    assert info['week'] == WEEK and info['projections'] == {'rushing_yards': 24, 'passing_yards': 8, 'receiving_yards': 40, 'receptions': 32}
    assert info['data_through'] == f'{SEASON} week {WEEK - 1}' and info['projects'] == f'{SEASON} week {WEEK}'
    e = est(built)
    assert all(e[f'{t}-RB1'] > e[f'{t}-RB2'] + 15 for t in TEAMS)
    assert built['models']['rushing_yards']['pred'] == sorted(built['models']['rushing_yards']['pred'])


def test_results_of_the_week_itself_never_leak(league, built):
    """Changing what happened in a week must not move that week's own features, only later ones."""
    data, games = league
    base = ny.features(data, games)
    st = data['stats'].copy(); hit = (st.season == 2026) & (st.week == 5)
    st.loc[hit, ['rushing_yards', 'passing_yards', 'carries', 'attempts']] *= 3
    moved = ny.features(dict(data, stats=st), games)
    cols = sorted(set(ny.FEATURES['rushing_yards'] + ny.FEATURES['passing_yards']))
    wk = lambda p, w: p[(p.season == 2026) & (p.week == w)].sort_values('player_id')[cols].astype(float).to_numpy()
    np.testing.assert_allclose(wk(base, 5), wk(moved, 5))
    assert not np.allclose(wk(base, 6), wk(moved, 6), equal_nan=True)


def test_receiving_never_uses_the_week_itself(league):
    data, games = league
    cols = sorted(nr.COLUMNS); st = data['stats'].copy(); hit = (st.season == 2026) & (st.week == 5)
    st.loc[hit, ['receiving_yards', 'receptions', 'targets', 'receiving_air_yards', 'attempts', 'passing_yards', 'passing_epa', 'completions']] *= 3
    sn = data['snaps'].copy(); sn.loc[(sn.season == 2026) & (sn.week == 5), ['offense_pct', 'offense_snaps']] = (.5, 30)
    base, moved = nr.features(data, games), nr.features(dict(data, stats=st, snaps=sn), games)
    wk = lambda p, w: p[(p.season == 2026) & (p.week == w)].sort_values('player_id')[cols].astype(float).to_numpy()
    np.testing.assert_allclose(wk(base, 5), wk(moved, 5))
    assert not np.allclose(wk(base, 6), wk(moved, 6), equal_nan=True)


def test_receiving_by_position(built):
    """Every position gets yards; tight ends keep the older receptions estimate. The better receiver projects higher."""
    yards, caught = est(built, 'receiving_yards'), est(built, 'receptions')
    assert all(yards[f'{t}-WR1'] > yards[f'{t}-WR2'] + 10 and caught[f'{t}-WR1'] > caught[f'{t}-WR2'] for t in TEAMS)
    assert not any(i.endswith('-QB') for i in yards) and f'{TEAMS[0]}-TE1' in yards
    assert not any(i.endswith('-TE1') for i in caught)
    groups = {(e['metric'], e.get('group')) for e in built['evaluation']}
    assert groups == {('rushing_yards', None), ('passing_yards', None), *(('receiving_yards', g) for g in ('WR', 'TE', 'RB')), ('receptions', 'WR'), ('receptions', 'RB')}


def test_receiver_ruled_out_moves_targets(league):
    data, games = league
    out = dict(data, injuries=pd.DataFrame([dict(season=SEASON, week=WEEK, gsis_id='AAA-WR1', report_status='Out', practice_status='Did Not Participate')]))
    f = lambda d: nr.features(d, games, nr.upcoming_rows(d, ny.by_team(games), SEASON, WEEK, TODAY)).query('upcoming').set_index('player_id')
    hurt, healthy = f(out), f(data)
    assert 'AAA-WR1' not in hurt.index and 'AAA-WR1' in healthy.index
    assert hurt.share['AAA-WR2'] > healthy.share['AAA-WR2'] + .1 and hurt.rk['AAA-WR2'] == 1


def test_starter_ruled_out_moves_work_to_the_backup(league, built):
    data, games = league
    out = pd.DataFrame([dict(season=SEASON, week=WEEK, gsis_id='AAA-RB1', report_status='Out', practice_status='Did Not Participate')])
    p = ny.features(dict(data, injuries=out), games, ny.upcoming_rows(dict(data, injuries=out), ny.by_team(games), SEASON, WEEK, TODAY))
    q = ny.features(data, games, ny.upcoming_rows(data, ny.by_team(games), SEASON, WEEK, TODAY))
    row = lambda f, i: f[f.upcoming & (f.player_id == i)]
    assert row(p, 'AAA-RB1').empty and len(row(q, 'AAA-RB1')) == 1
    assert row(p, 'AAA-RB2').share.iloc[0] == pytest.approx(1) and row(q, 'AAA-RB2').share.iloc[0] < 0.4


def test_next_week_and_season_end(league):
    _, games = league
    assert ny.current_season(games, TODAY) == SEASON
    assert ny.next_week(games, SEASON, TODAY) == WEEK
    assert ny.next_week(games, SEASON, '2027-03-01') is None


def test_only_used_for_its_own_week(built):
    assert set(ny.overrides(built, SEASON, WEEK)) == {*ny.FEATURES, *ny.RECEIVING}
    for bad in ((SEASON, WEEK + 1), (SEASON - 1, WEEK), (SEASON, None)):
        assert ny.overrides(built, *bad) == {}
    assert ny.overrides(None, SEASON, WEEK) == {}


def _players():
    logs = [dict(season=s, week=w, team='BUF', passing_yards=0.0, rushing_yards=50.0 + w % 3, receiving_yards=10.0, receptions=1.0)
            for s in (2024, 2025, 2026) for w in range(1, 13)]
    return dict(players=[dict(id='p1', name='Sam Back', position='RB', team='BUF', logs=logs)], coverage=[dict(season=s) for s in (2024, 2025, 2026)])


def _yards(week=14, estimate=90.0):
    m = {k: dict(pred=[float(i) for i in range(500)], resid=[-5.0, 5.0] * 250, players=[]) for k in ny.FEATURES}
    m['rushing_yards']['players'] = [dict(id='p1', name='Sam Back', team='BUF', opponent='GB', estimate=estimate, last5=51.0, last_season=2026, last_week=12)]
    return dict(schema_version=1, generated_at='x', season=2026, week=week, models=m, note='n', evaluation=[dict(metric='rushing_yards', n=9, mae=1.0, baseline_mae=2.0)])


@pytest.mark.parametrize('yards,used', [(_yards(), True), (_yards(week=13), False), (None, False)])
def test_picks_use_it_and_fall_back(tmp_path, monkeypatch, yards, used):
    from datetime import datetime, timezone
    monkeypatch.setattr(dp, 'now_utc', lambda: datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(dp, 'nfl_team_backtest', lambda *a, **k: (_ for _ in ()).throw(AssertionError('not needed')))
    monkeypatch.setattr(dp, 'PICK_MIN_OI', 0); monkeypatch.setattr(dp, 'PICK_PRICE', (0.05, 0.95)); monkeypatch.setattr(dp, 'DISAGREE', 2)
    seen = {}
    real = dp.leg
    monkeypatch.setattr(dp, 'leg', lambda m, side, p, why: (seen.update({(m['stat'], side): (p, why)}), real(m, side, p, why))[1])
    pf = tmp_path / 'players.json'; pf.write_text(json.dumps(_players()))
    g = tmp_path / 'games.csv'
    pd.DataFrame([dict(game_id='g', season=2026, week=14, game_type='REG', gameday='2026-12-13', gametime='13:00', away_team='BUF', home_team='GB', home_score=np.nan,
                       away_score=np.nan, spread_line=np.nan, total_line=np.nan, home_moneyline=np.nan, away_moneyline=np.nan, temp=np.nan, wind=np.nan, home_qb_name='A', away_qb_name='B', roof='outdoors', div_game=0, location='Home')]).to_csv(g, index=False)
    mk = dict(sport='nfl', kind='prop', stat='rushing_yards', strike=69.5, player='Sam Back', team='BUF', away='BUF', home='GB', date='2026-12-13', ticker='T', title='Sam Back: 70+ rushing yards',
              yes_label='Sam Back: 70+', yes_bid=.5, yes_ask=.52, no_bid=.48, no_ask=.5, open_interest=900, volume=9, occurs='2026-12-13T21:00:00Z', url='u', event='E', event_teams='BUFGB')
    snap = dict(markets=[mk], retrieved_at='x', errors=[], fee_note='')
    try:
        out = dp.build('2026-12-13', snap, g, tmp_path, pf, tmp_path / 'none.json', None, None, skip_team_model=True, yards=yards)
    except AssertionError as e:
        pytest.fail(str(e))
    p, why = seen[('rushing_yards', 'yes')]
    assert out['calibration']['nfl_yards']['used'] is used
    assert (why['estimate'] == 90.0) is used
    assert why['player_model_prob'] > 0.9 if used else why['player_model_prob'] < 0.1
    assert p == pytest.approx(dp.PROP_WEIGHT * why['player_model_prob'] + (1 - dp.PROP_WEIGHT) * 0.51, abs=1e-3)   # still 90% Kalshi


def test_projection_page_file():
    base = lambda: dict(coverage=[dict(season=2026)], profiles=[dict(id='wr', metric='rushing_yards'), dict(id='wr', metric='receptions')],
                        evaluation=[dict(metric='rushing_yards', n=1, mae=9.0, baseline_mae=9.0), dict(metric='receptions', n=1, mae=1.0, baseline_mae=1.0)])
    d = npf.with_yards(base(), _yards())
    assert [(p['id'], p['metric']) for p in d['profiles']] == [('wr', 'receptions'), ('p1', 'rushing_yards')]
    assert d['evaluation'][0]['mae'] == 1.0 and d['upcoming']['metrics'] == ['rushing_yards']
    assert npf.with_yards(base(), None) == base() and npf.with_yards(base(), dict(_yards(), week=None)) == base()


def test_projection_page_keeps_older_tight_end_receptions():
    """Only tight ends on an active roster this week, with this week's team and opponent; other old receiving rows go."""
    row = lambda i, pos, e: dict(id=i, name=i, position=pos, team='BUF', opponent='GB', estimate=e, last5=1.0, last_season=2026, last_week=12)
    y = _yards(); y['data_through'] = '2026 week 13'
    y['models']['receiving_yards'] = dict(pred=[], resid=[], players=[row('te', 'TE', 40.0), row('wr', 'WR', 60.0)])
    y['models']['receptions'] = dict(pred=[], resid=[], players=[row('wr', 'WR', 5.0)])
    y['evaluation'] += [dict(metric='receptions', group='WR', n=5, mae=1.0, baseline_mae=1.1)]
    old = lambda i, e: dict(id=i, name=i, team='OLD', metric='receptions', season=2026, week=12, estimate=e, last5=3.0)
    d = npf.with_yards(dict(coverage=[dict(season=2026)], profiles=[old('te', 3.5), old('hurt-te', 4.0), old('wr', 1.0), old('qb', 0.2)], note='old',
                            evaluation=[dict(metric='receptions', n=99, mae=2.0, baseline_mae=1.0, tight_ends=dict(n=7, mae=1.3, baseline_mae=1.4))]), y)
    got = {p['id']: (p['team'], p['opponent'], p['estimate'], p['position']) for p in d['profiles'] if p['metric'] == 'receptions'}
    assert got == {'wr': ('BUF', 'GB', 5.0, 'WR'), 'te': ('BUF', 'GB', 3.5, 'TE')}
    assert [(e['group'], e['n']) for e in d['evaluation']] == [('WR', 5), ('TE', 7)]
    assert d['upcoming']['data_through'] == '2026 week 13'


def test_refresh_runs_it_before_the_jobs_that_read_it():
    import refresh_all
    jobs = list(refresh_all.JOBS)
    assert refresh_all.JOBS['nfl-yards'] == ('nfl_yards.py', 'nfl_yards_results.json')
    assert jobs.index('nfl-yards') < jobs.index('nfl-player-forecast') < jobs.index('picks-daily')
    assert 'nfl_yards_results.json' in refresh_all.PICKS_INPUTS['picks-daily']
