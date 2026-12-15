"""v0.21.12: pregame prediction archive and finished-game grading (offline, no network)."""
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import game_results as G  # noqa: E402

KICK = '2026-12-15T01:15:00+00:00'
BEFORE = '2026-12-14T20:00:00+00:00'
AFTER = '2026-12-15T02:00:00+00:00'
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


def nfl_files(tmp, gen=BEFORE, pgen=BEFORE, line=-1.5, total=44.5):
    """Model: JAX by 1.75, total 45.45, JAX 53%. nflverse line -1.5 means PIT favoured by 1.5."""
    (tmp / 'nfl_results.json').write_text(json.dumps(dict(generated_at=gen, forecasts=[dict(
        game_id='2026_14_PIT_JAX', date='2026-12-14', home='JAX', away='PIT', home_score=23.6, away_score=21.85,
        home_win_probability=0.5292)])))
    (tmp / 'daily_picks_results.json').write_text(json.dumps(dict(generated_at=pgen, games=[dict(
        game_id='2026_14_PIT_JAX', date='2026-12-14', home='JAX', away='PIT', kickoff_utc=KICK,
        line_spread_home=line, line_total=total, home_moneyline=105, away_moneyline=-125,
        kalshi_win={'PIT': 0.55, 'JAX': 0.45})])))


def nba_file(tmp, gen=BEFORE):
    (tmp / 'nba_picks_results.json').write_text(json.dumps(dict(generated_at=gen, games=[dict(
        away='SAS', home='CLE', away_name='San Antonio Spurs', home_name='Cleveland Cavaliers', start=KICK,
        kalshi_home_win=0.355, kalshi_total=225.5, kalshi_spread=dict(team='SAS', points=6.0),
        model=dict(home_score=109.3, away_score=118.66, home_margin=-9.36, total=227.96, home_win=0.197))])))


def scoreboard(away, home, ap, hp, date=KICK, done=True):
    def comp(abbr, side, pts):
        return dict(homeAway=side, score=str(pts), team=dict(abbreviation=abbr, displayName=abbr))
    st = dict(state='post' if done else 'in', completed=done, name='STATUS_FINAL' if done else 'STATUS_IN_PROGRESS', shortDetail='Final')
    return dict(events=[dict(id='401', date=date, status=dict(type=st),
                             competitions=[dict(competitors=[comp(away, 'away', ap), comp(home, 'home', hp)])])])


def test_rules():
    m = dict(home_margin=1.75, total=45.45, home_win=0.53)
    mk = dict(spread_home=1.5, total=44.5, kalshi_home_win=0.45)   # JAX +1.5
    preds = {p['market']: p for p in G.predictions(m, mk, 'PIT', 'JAX')}
    assert preds['winner']['pick'] == 'JAX' and preds['winner']['price'] == 0.45 and preds['winner']['model_prob'] == 0.53
    assert preds['spread']['pick'] == 'JAX' and preds['spread']['label'] == 'JAX +1.5'
    assert preds['total']['label'] == 'Over 44.5'
    # PIT wins by 1: JAX loses (winner miss) but covers +1.5 (hit); total 41 under (miss).
    assert [G.grade_one(preds[k], 21, 20) for k in ('winner', 'spread', 'total')] == ['miss', 'hit', 'miss']
    # Exact landings are pushes.
    s = G.predictions(dict(home_margin=-5), dict(spread_home=3), 'A', 'B')[1]
    assert s['pick'] == 'A' and s['label'] == 'A −3' and G.grade_one(s, 13, 10) == 'push'
    t = G.predictions(dict(total=50), dict(total=47), 'A', 'B')[0]
    assert t['label'] == 'Over 47' and G.grade_one(t, 20, 27) == 'push'
    # No call when the model sits exactly on the line.
    assert [p['market'] for p in G.predictions(dict(home_margin=3, total=47), dict(spread_home=-3, total=47), 'A', 'B')] == ['winner']
    # Winner falls back to the margin when there is no win chance.
    w = G.predictions(dict(home_margin=-2.0), {}, 'A', 'B')[0]
    assert w['pick'] == 'A' and w['model_prob'] is None


def test_snapshots_and_grading(tmp_path):
    nfl_files(tmp_path)
    nba_file(tmp_path)
    calls = []

    def fetch(url):
        calls.append(url)
        if 'football/nfl' in url:
            return scoreboard('PIT', 'JAX', 24, 20)     # PIT by 4, total 44
        if 'basketball/nba' in url:
            return scoreboard('SA', 'CLE', 120, 110)    # ESPN "SA" = file "SAS"; SAS by 10, total 230
        return dict(events=[])
    d = G.build(tmp_path, fetch=fetch, now=NOW)
    G.validate(d)
    by = {r['key']: r for r in d['games']}
    nfl, nba = by['nfl:2026-12-14:PIT@JAX'], by['nba:2026-12-14:SAS@CLE']
    # NFL: nflverse line -1.5 (home margin) -> JAX +1.5 spread.
    assert nfl['market']['spread_home'] == 1.5
    assert {p['market']: (p['label'], p['result']) for p in nfl['predictions']} == {
        'winner': ('JAX to win', 'miss'), 'spread': ('JAX +1.5', 'miss'), 'total': ('Over 44.5', 'miss')}
    # NBA: Kalshi "SAS wins by over 5.5" (file stores 6.0 = win by 6+) -> SAS -5.5.
    assert nba['market']['spread_home'] == 5.5
    assert {p['market']: (p['label'], p['result']) for p in nba['predictions']} == {
        'winner': ('SAS to win', 'hit'), 'spread': ('SAS −5.5', 'hit'), 'total': ('Over 225.5', 'hit')}
    assert nba['final'] == dict(away=120, home=110, status='Final', espn_id='401', observed_at=G.iso(NOW), source='ESPN scoreboard')
    assert d['totals']['all']['hit'] == 3 and d['totals']['all']['miss'] == 3 and d['totals']['all']['hit_rate'] == 0.5
    assert d['totals']['nba:spread']['hit'] == 1
    # Graded games are frozen: a later run with a "new" model file changes nothing and asks ESPN nothing.
    (tmp_path / G.OUTPUT).write_text(json.dumps(d))
    nfl_files(tmp_path, gen='2026-12-14T23:00:00+00:00', line=-7)
    calls.clear()
    d2 = G.build(tmp_path, fetch=fetch, now=NOW + timedelta(hours=1))
    G.validate(d2, d)
    assert {r['key']: r for r in d2['games']}['nfl:2026-12-14:PIT@JAX'] == nfl and not calls


def test_only_pregame_files_count(tmp_path):
    nfl_files(tmp_path, gen=AFTER)            # team model made after kickoff
    nba_file(tmp_path, gen=AFTER)
    d = G.build(tmp_path, offline=True, now=NOW)
    assert d['games'] == []
    nfl_files(tmp_path, gen=BEFORE, pgen=AFTER)  # lines (and kickoff time) only from after kickoff
    assert G.build(tmp_path, offline=True, now=NOW)['games'] == []


def test_newer_pregame_file_replaces_snapshot_and_keeps_lines(tmp_path):
    nba_file(tmp_path)
    d = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=10))
    (tmp_path / G.OUTPUT).write_text(json.dumps(d))
    # A later pregame file without Kalshi lines: new model numbers, old lines kept.
    later = json.loads((tmp_path / 'nba_picks_results.json').read_text())
    later['generated_at'] = '2026-12-14T23:30:00+00:00'
    g = later['games'][0]
    g.update(kalshi_total=None, kalshi_spread=None)
    g['model']['home_margin'] = -3.0
    (tmp_path / 'nba_picks_results.json').write_text(json.dumps(later))
    d2 = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=9))
    r = d2['games'][0]
    assert r['snapshot_at'] == '2026-12-14T23:30:00+00:00' and r['model']['home_margin'] == -3.0
    assert r['market']['total'] == 225.5 and r['market']['spread_home'] == 5.5
    G.validate(d2, d)


def test_espn_down_stays_pending(tmp_path):
    nba_file(tmp_path)

    def down(url):
        raise OSError('blocked')
    d = G.build(tmp_path, fetch=down, now=NOW)
    assert d['errors'] and all(p['result'] == 'pending' for p in d['games'][0]['predictions'])
    assert d['games'][0]['final'] is None
    # Not complete yet (in progress): still pending.
    d = G.build(tmp_path, fetch=lambda u: scoreboard('SA', 'CLE', 50, 40, done=False), now=NOW)
    assert d['games'][0]['final'] is None


def test_validate_refuses_edits(tmp_path):
    nba_file(tmp_path)
    d = G.build(tmp_path, fetch=lambda u: scoreboard('SA', 'CLE', 120, 110), now=NOW)
    bad = json.loads(json.dumps(d))
    bad['games'][0]['final']['home'] = 130
    with pytest.raises(ValueError):
        G.validate(bad, d)
    gone = dict(d, games=[])
    with pytest.raises(ValueError):
        G.validate(gone, d)
    late = json.loads(json.dumps(d))
    late['games'][0]['snapshot_at'] = AFTER
    with pytest.raises(ValueError):
        G.validate(late)


def test_refresh_job_registered():
    src = (ROOT / 'model' / 'refresh_all.py').read_text()
    assert "'picks-results':('game_results.py','game_results.json')" in src
    assert src.index("'picks-results'") < src.index("'picks-tracker':(")


def test_js_grading_matches_python():
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    cases = []
    for m in (dict(home_margin=1.75, total=45.45, home_win=0.53), dict(home_margin=-9.36, total=227.96, home_win=0.197),
              dict(home_margin=-5, total=50), dict(home_margin=3, total=47, home_win=0.5)):
        for mk in (dict(spread_home=1.5, total=44.5, kalshi_home_win=0.45), dict(spread_home=5.5, total=225.5),
                   dict(spread_home=3, total=47), dict(spread_home=-3, total=47), {}):
            for score in ((21, 20), (120, 110), (13, 10), (20, 27), (24, 24)):
                cases.append(dict(model=m, market=mk, final=dict(away=score[0], home=score[1])))
    script = ("const R=require(process.argv[1]);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "console.log(JSON.stringify(cases.map(c=>R.grade(Object.assign({away:'A',home:'B'},c),c.final)"
              ".map(p=>[p.market,p.side,p.label,p.result,p.playable]))))")
    out = subprocess.run([node, '-e', script, str(ROOT / 'results.js')], input=json.dumps(cases),
                         capture_output=True, text=True, check=True).stdout
    js = json.loads(out)
    py = []
    for c in cases:
        rec = G.grade(dict(away='A', home='B', model=c['model'], market=c['market'], final=c['final']))
        py.append([[p['market'], p['side'], p['label'], p['result'], p['playable']] for p in rec['predictions']])
    assert js == py


def test_winner_worse_than_minus_150_is_info_only():
    heavy = G.predictions(dict(home_margin=-9.36, home_win=0.197), dict(kalshi_home_win=0.145), 'SF', 'LAC')[0]
    assert heavy['pick'] == 'SF' and heavy['price'] == 0.855 and heavy['playable'] is False
    ok = G.predictions(dict(home_margin=2, home_win=0.56), dict(kalshi_home_win=0.60), 'A', 'B')[0]
    assert ok['playable'] is True          # exactly -150 counts
    rec = G.grade(dict(sport='nfl', away='SF', home='LAC', model=dict(home_margin=-9.36, home_win=0.197, total=48.9),
                       market=dict(kalshi_home_win=0.145, spread_home=11.5, total=49.5), final=dict(away=30, home=20)))
    t = G.totals([rec])
    assert t['all']['hit'] + t['all']['miss'] == 3 and t['playable']['hit'] + t['playable']['miss'] == 2


def test_nba_spread_strike_new_format(tmp_path):
    nba_file(tmp_path)
    d = json.loads((tmp_path / 'nba_picks_results.json').read_text())
    d['games'][0]['kalshi_spread'] = dict(team='SAS', points=5.5, strike=5.5)   # v0.21.12 nba_picks format
    (tmp_path / 'nba_picks_results.json').write_text(json.dumps(d))
    r = G.build(tmp_path, offline=True, now=NOW)['games'][0]
    assert r['market']['spread_home'] == 5.5 and r['predictions'][1]['label'] == 'SAS −5.5'
