"""v0.21.44: the automatic data checks, and how a failed one turns a game into a Pass."""
import copy
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import data_checks as C  # noqa: E402
import recommend as R  # noqa: E402
import refresh_all  # noqa: E402

NOW = datetime(2026, 12, 24, 20, tzinfo=timezone.utc)
AT = '2026-12-24T19:45:00+00:00'


def quotes(a, h, pa=0.45, ph=0.55):
    return dict(winner={a: dict(ask=pa + .01, bid=pa - .01), h: dict(ask=ph + .01, bid=ph - .01)})


def nfl_player(i, team, week=15, **kw):
    log = dict(season=2026, week=week, team=team, attempts=0, completions=0, passing_yards=0, passing_tds=0, carries=5, rushing_yards=20, targets=3, receptions=2, receiving_yards=15)
    return dict(id=f'{team}{i}', name=f'Player {team} {"abcdefghij"[i]}', team=team, logs=[dict(log, **kw)])


def nba_player(i, team, **kw):
    log = dict(season=2027, date='2026-12-23', game_id='0022600400', team=team, min=20, pts=10, reb=3, ast=2, stl=1, blk=0, fg3m=1, fg3a=3, fgm=4, fga=8, ftm=1, fta=2, tov=1)
    return dict(id=f'{team}{i}', name=f'Hooper {team} {"abcdefghij"[i]}', team=team, logs=[dict(log, **kw)])


@pytest.fixture
def data():
    nba = [nba_player(i, t) for t in ('BOS', 'MIA') for i in range(9)]
    return dict(
        nfl=dict(latest_completed_game='2026-12-21'),
        nfl_players=dict(players=[nfl_player(i, t) for t in ('HOU', 'PHI') for i in range(8)], coverage=[dict(season=2026, latest_week=15)]),
        nfl_yards=dict(models=dict(rushing_yards=dict(players=[]))),
        daily_picks=dict(kalshi_retrieved_at=AT, games=[dict(sport='nfl', away='HOU', home='PHI', kickoff_utc='2026-12-25T01:15:00+00:00', away_qb='C.J. Stroud', home_qb='Jalen Hurts',
                         away_injuries=[dict(player='X', status='Out')], home_injuries=[dict(player='Y', status='Out')], line_spread_home=-3.0,
                         model=dict(home_margin=2.0, total=44.0), quotes=quotes('HOU', 'PHI'))]),
        nba=dict(latest_completed_game='2026-12-23', teams=[dict(team='Boston Celtics', last_game='2026-12-23'), dict(team='Miami Heat', last_game='2026-12-23')]),
        nba_players=dict(players=nba), nba_player_forecast=dict(players=nba, teams={t: dict(last_date='2026-12-23') for t in ('BOS', 'MIA')}),
        nba_injuries=dict(generated_at=AT, teams=[dict(abbreviation='BOS', players=[dict(player='Hooper BOS a', status='Out')])]),
        nba_picks=dict(kalshi_retrieved_at=AT, games=[dict(away='MIA', home='BOS', away_name='Miami Heat', home_name='Boston Celtics', date='2026-12-25', start='2026-12-25T22:00:00+00:00',
                       model=dict(home_margin=5.0, total=225.0), quotes=quotes('MIA', 'BOS'))]),
        cfb=dict(latest_completed_game='2026-12-12', forecast_state=dict(teams=[dict(team='UNLV', team_id='2439', last_date='2026-12-05'), dict(team='San Diego State', team_id='21', last_date='2026-11-28')])),
        cfb_players=dict(players=[dict(id='1', name='Q', logs=[dict(season=2026, date='2026-12-05', game_id='9', team='UNLV', passing_yards=200)])], coverage=[dict(expected_games=5, games_with_offensive_stats=5)]),
        cfb_picks=dict(kalshi_retrieved_at=AT, games=[dict(away='SDSU', home='UNLV', away_name='San Diego State', home_name='UNLV', date='2026-12-24', start='2026-12-25T00:00:00Z', postseason=True,
                       line=dict(spread_home=5.5), team_model=dict(home_margin=8.0, total=48.0), quotes=quotes('SDSU', 'UNLV'))]),
        cdl=dict(data_through='2026-12-13T23:30:00Z', upcoming=[dict(date='2027-01-15T19:00:00Z', team1='FaZe Vegas', team2='OpTic Texas')]),
        laliga=dict(data_through='2026-12-21', results=[], upcoming=[]), epl=dict(data_through='2026-12-21', results=[], upcoming=[]))


@pytest.fixture
def status():
    return dict(jobs={j: dict(state='completed', last_success=AT) for v in C.JOBS.values() for j, _ in v})


def event(start, a, h, **kw):
    e = dict(date=start, season=dict(type=2), week=dict(number=15), status=dict(type=dict(completed=True, name='STATUS_FINAL')),
             competitions=[dict(competitors=[dict(team=dict(id=str(t[0]), abbreviation=t[1], displayName=t[2])) for t in (a, h)])])
    return dict(e, **kw)


def run(d, status, events=()):
    return C.build(d, status, NOW, fetch=lambda url: dict(events=[e for k, e in events if k in url]))


def state(h, sport, name):
    return next(c['status'] for c in h['sports'][sport]['checks'] if c['name'] == name)


NFL, NBA, CFB = 'nfl:2026-12-24:HOU@PHI', 'nba:2026-12-25:MIA@BOS', 'cfb:2026-12-24:SDSU@UNLV'


def test_good_data_blocks_nothing(data, status):
    h = run(data, status)
    assert h['games'] == {} and not h.get('players')
    assert {s: x['status'] for s, x in h['sports'].items()} == {s: 'ok' for s in C.SPORTS}
    assert C.validate(h)['blocked_games'] == 0
    assert not any('could not run' in c['detail'] for s in h['sports'].values() for c in s['checks'])


@pytest.mark.parametrize('change, key, words', [
    (lambda d: d['daily_picks']['games'][0]['home_injuries'].append(dict(player='Jalen Hurts', status='Out')), NFL, 'ruled out'),
    (lambda d: d['daily_picks']['games'][0].update(home_qb=None), NFL, 'No starting quarterback'),
    (lambda d: d['daily_picks']['games'][0].update(line_spread_home=None), NFL, 'No sportsbook line'),
    (lambda d: d['nba_picks']['games'][0].update(quotes=quotes('MIA', 'BOS', 0.3, 0.45)), NBA, "don't add up"),
    (lambda d: d['nba_picks']['games'][0]['model'].update(home_margin=70), NBA, 'outside anything realistic'),
    (lambda d: d['cfb_picks']['games'][0].update(line=None), CFB, 'No sportsbook line'),
    (lambda d: d['cfb_picks']['games'][0].update(postseason=False), CFB, 'regular-season game'),
    (lambda d: d['nba_picks']['games'].append(d['nba_picks']['games'][0]), NBA, 'twice'),
    (lambda d: d['nba_players'].update(players=d['nba_players']['players'][:12]), NBA, 'incomplete'),
])
def test_a_bad_game_is_blocked_alone(data, status, change, key, words):
    change(data)
    h = run(data, status)
    assert [k for k, g in h['games'].items() if g['status'] == 'blocked'] == [key]
    assert words in C.block_reason(h, key.split(':')[0], key, NOW)
    assert C.block_reason(h, key.split(':')[0], 'other', NOW) is None


def test_a_missing_result_blocks_that_team(data, status):
    late = ('basketball/nba', event('2026-12-23T00:00:00Z', (1, 'NY', 'New York Knicks'), (2, 'BOS', 'Boston Celtics')))
    assert run(data, status, [late])['games'] == {}
    for t in data['nba']['teams']:
        t['last_game'] = '2026-12-20'
    data['nba_player_forecast']['teams']['BOS']['last_date'] = '2026-12-20'
    h = run(data, status, [late])
    assert 'Boston Celtics' in C.block_reason(h, 'nba', NBA, NOW) and state(h, 'nba', 'Missing games') == 'warn'
    cup = ('basketball/nba', dict(late[1], competitions=[dict(late[1]['competitions'][0], notes=[dict(headline='NBA Cup Championship')])]))
    assert NBA not in run(data, status, [cup])['games']      # the Cup final isn't in the regular-season data


def test_missing_nfl_week_and_bowl_games(data, status):
    wk = event('2026-12-20T18:00:00Z', (1, 'HOU', 'Houston Texans'), (2, 'WSH', 'Washington Commanders'), week=dict(number=16))
    assert 'Houston Texans' in C.block_reason(run(data, status, [('football/nfl', wk)]), 'nfl', NFL, NOW)
    bowl = event('2026-12-19T18:00:00Z', (2439, 'UNLV', 'UNLV'), (21, 'SDSU', 'San Diego State'))
    assert CFB in run(data, status, [('college-football', bowl)])['games']
    assert CFB not in run(data, status, [('college-football', dict(bowl, season=dict(type=3)))])['games']   # bowls are left out on purpose


def test_sport_wide_problems(data, status):
    old = copy.deepcopy(data)
    old['nba_picks']['kalshi_retrieved_at'] = '2026-12-24T10:00:00+00:00'
    assert '10 hours old' in C.block_reason(run(old, status), 'nba', NBA, NOW)
    old = copy.deepcopy(data)
    old['nba_injuries']['generated_at'] = '2026-12-22T10:00:00+00:00'
    assert 'injury report' in C.block_reason(run(old, status), 'nba', NBA, NOW)
    old = copy.deepcopy(data)
    old['nfl_players']['players'][0]['logs'] *= 2
    assert 'duplicate' in C.block_reason(run(old, status), 'nfl', NFL, NOW)
    old = copy.deepcopy(data)
    old['nba_players']['players'][0]['logs'][0]['game_id'] = '0042600400'
    assert 'regular season' in C.block_reason(run(old, status), 'nba', NBA, NOW)


def test_a_failed_refresh_warns_then_blocks(data, status):
    status['jobs']['cfb-team'] = dict(state='failed', error='HTTP 429', last_success='2026-12-23T19:00:00+00:00')
    h = run(data, status)
    assert h['sports']['cfb']['status'] == 'warn' and C.block_reason(h, 'cfb', CFB, NOW) is None
    status['jobs']['cfb-team']['last_success'] = '2026-12-10T19:00:00+00:00'
    assert "hasn't refreshed since Dec 10" in C.block_reason(run(data, status), 'cfb', CFB, NOW)


def test_traded_players_and_impossible_stats_hold_back_props(data, status):
    data['nba_injuries']['teams'][0]['players'].append(dict(player='Hooper MIA b', status='Out'))
    data['nfl_players']['players'][0]['logs'][0]['rushing_yards'] = 900
    h = run(data, status)
    assert 'MIA' in C.block_reason(h, 'nba', NBA, NOW, player='Hooper MIA b')
    assert C.block_reason(h, 'nba', NBA, NOW) is None
    assert 'impossible' in C.block_reason(h, 'nfl', NFL, NOW, player='Player HOU a')


def test_a_check_that_crashes_does_not_stop_the_rest(data, status):
    del data['nfl_players']
    h = run(data, status)
    assert any('could not run' in c['detail'] for c in h['sports']['nfl']['checks'])
    assert h['sports']['nba']['status'] == 'ok'
    C.validate(h)


def test_missing_or_stale_check_file():
    assert C.block_reason(None, 'nba', NBA, NOW) is None
    assert "haven't run" in C.block_reason(dict(generated_at='2026-12-24T12:00:00+00:00', sports={}), 'nba', NBA, NOW)


# ------------------------------------------------------------------ the shared result
def health(**kw):
    return dict(dict(schema_version=1, generated_at=AT, sports={s: dict(status='ok') for s in C.SPORTS}, games={}, players={}), **kw)


def soccer_folder(tmp_path, h):
    u = dict(event_ticker='KX1', date='2026-12-25', kickoff='2026-12-25T15:00:00Z', home='A', away='B', home_short='A', away_short='B',
             model=dict(home=.62, draw=.2, away=.18), markets=[dict(label='A wins', ticker='T', ask=.55, bid=.53, fee=.02), dict(label='Draw', ticker='D', ask=.25, bid=.23, fee=.02), dict(label='B wins', ticker='E', ask=.22, bid=.2, fee=.02)])
    (tmp_path / 'laliga_results.json').write_text(json.dumps(dict(generated_at=AT, upcoming=[u])))
    (tmp_path / 'confidence.json').write_text((ROOT / 'model' / 'confidence.json').read_text())
    (tmp_path / C.OUTPUT).write_text(json.dumps(h))
    return R.build(tmp_path, NOW)


def test_a_blocked_game_is_a_pass_and_gets_its_bet_back(tmp_path):
    good = soccer_folder(tmp_path, health())['games'][0]
    assert good['call'] == 'lean' and good['pick']['ticker'] == 'T'
    bad = soccer_folder(tmp_path, health(games={'KX1': dict(status='blocked', reason='Prices are wrong.')}))
    R.validate(bad)
    g = bad['games'][0]
    assert (g['call'], g['headline'], g['reason'], g['pick'], g['projected']) == ('pass', 'Data problem', 'Prices are wrong.', None, None)
    assert all(m['call'] == 'pass' for m in g['markets']) and bad['counts']['pass'] == 1
    (tmp_path / R.OUTPUT).write_text(json.dumps(bad))
    assert soccer_folder(tmp_path, health())['games'][0]['pick']['ticker'] == 'T'
    assert soccer_folder(tmp_path, health(games={'KX1': dict(status='warn', reason='x')}))['games'][0]['call'] == 'lean'


def test_a_parlay_with_a_blocked_leg_is_a_pass():
    g = dict(key='k', sport='nba', away='MIA', home='BOS', away_name='Heat', home_name='Celtics', started=False, data_problem=True, reason='Why.', win=None)
    p = R.parlay_row('nba', dict(legs=[dict(sport='nba', game='MIA @ BOS')], ev_per_dollar=1), {'k': g})
    assert p['call'] == 'pass' and 'Heat at Celtics: Why.' in p['reason']


# ------------------------------------------------------------------ the refresh
def test_the_checks_run_after_every_refresh_and_before_the_result():
    order = list(refresh_all.JOBS)
    assert order.index('picks-mixed') < order.index('picks-data-check') < order.index('picks-recommend')
    import cloud
    assert 'picks-data-check' in cloud.plan('quick') and 'picks-data-check' in cloud.plan('full')


def test_every_engine_has_a_cutoff():
    f = refresh_all.cutoff
    assert f(dict(generated_at=AT, coverage=[dict(season=2026, latest_week=15)])) == '2026 week 15'
    assert f(dict(generated_at=AT, coverage=[dict(latest_date='2026-12-12')])) == '2026-12-12'
    assert f(dict(generated_at=AT, kalshi_retrieved_at='K')) == 'K' and f(dict(generated_at=AT)) == AT


def test_kalshi_errors_read_plainly_under_the_right_sport(data):
    url = 'Kalshi request failed: https://api.elections.kalshi.com/trade-api/v2/markets?x=1: HTTP Error '
    f = dict(kalshi_errors=[dict(series='KXCODGAME', error=url + '429: Too Many Requests'), dict(series='KXNFLGAME', error=url + '502: Bad Gateway')])
    assert C.kalshi_errors(f, cdl=True) == ["Kalshi didn't send KXCODGAME prices (too many requests)"]
    assert C.kalshi_errors(f, cdl=False) == ["Kalshi didn't send KXNFLGAME prices (Bad Gateway)"]
    assert C.kalshi_errors({}, cdl=False) == []


def test_the_publish_step_needs_no_model_packages():
    """site.yml publishes a merged change with plain python3; -S hides every installed package."""
    p = subprocess.run([sys.executable, '-S', str(ROOT / 'model' / 'recommend.py'), '--help'], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
