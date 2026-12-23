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
    # v0.21.22: winner, spread and total, all from our pick.
    pick = dict(home_margin=1.75, total=45.45, home_win=0.53)
    mk = dict(spread_home=1.5, total=44.5, kalshi_home_win=0.45)   # JAX +1.5
    preds = {p['market']: p for p in G.predictions(pick, mk, 'PIT', 'JAX')}
    assert preds['winner']['pick'] == 'JAX' and preds['winner']['price'] == 0.45 and preds['winner']['model_prob'] == 0.53
    assert preds['spread']['label'] == 'JAX +1.5' and preds['total']['label'] == 'Over 44.5'
    # PIT wins by 1: JAX loses (winner miss) but covers +1.5 (hit); total 41 under (miss).
    assert [G.grade_one(preds[k], 21, 20) for k in ('winner', 'spread', 'total')] == ['miss', 'hit', 'miss']
    # Our number on the line: no spread or total call (the blend followed the market there).
    assert [p['market'] for p in G.predictions(dict(home_margin=3, total=47, home_win=0.6), dict(spread_home=-3, total=47), 'A', 'B')] == ['winner']
    # Exact landings are pushes.
    s = G.predictions(dict(home_margin=-5), dict(spread_home=3), 'A', 'B')[1]
    assert s['pick'] == 'A' and s['label'] == 'A −3' and G.grade_one(s, 13, 10) == 'push'
    # Winner falls back to the margin when there is no win chance.
    w = G.predictions(dict(home_margin=-2.0), {}, 'A', 'B')[0]
    assert w['pick'] == 'A' and w['model_prob'] is None


def test_nfl_total_leans_with_model_weight(tmp_path):
    nfl_files(tmp_path)
    d = json.loads((tmp_path / 'daily_picks_results.json').read_text())
    d['calibration'] = dict(nfl_team=dict(weights=dict(margin=0.0, total=0.1)))
    (tmp_path / 'daily_picks_results.json').write_text(json.dumps(d))
    r = G.build(tmp_path, offline=True, now=NOW)['games'][0]
    assert r['pick']['home_margin'] == -1.5 and r['pick']['total'] == pytest.approx(44.6, abs=0.01)
    # v0.21.24: our margin sits on the line, so the spread is graded on the team model's lean (JAX by 1.75).
    assert [(p['market'], p['label'], p.get('lean')) for p in r['predictions']] == [
        ('winner', 'PIT to win', None), ('spread', 'JAX +1.5', True), ('total', 'Over 44.5', False)]


def test_blend_follows_market_by_weight():
    model = dict(home_margin=7.7, total=45.4, home_win=0.74)
    market = dict(spread_home=-5.5, total=43.5, kalshi_home_win=0.705)
    assert G.blend(model, market) == dict(home_win=0.705, home_margin=5.5, total=43.5)
    b = G.blend(model, market, 0.0, 0.1)
    assert b['home_margin'] == 5.5 and b['total'] == pytest.approx(43.69)
    # No market at all: the model's own numbers.
    assert G.blend(model, {}) == dict(home_win=0.74, home_margin=7.7, total=45.4)


def test_old_records_without_pick_are_regraded_from_saved_prices():
    # Saved before v0.21.22: team model said JAX (53%), Kalshi had PIT 55%. Our pick follows Kalshi: PIT.
    rec = G.grade(dict(away='PIT', home='JAX', model=dict(home_margin=1.75, total=45.45, home_win=0.53),
                       market=dict(spread_home=1.5, total=44.5, kalshi_home_win=0.45), final=dict(away=24, home=20)))
    assert rec['pick'] == dict(home_win=0.45, home_margin=-1.5, total=44.5)
    # Spread and total sit on the line, so they are graded on the team model's lean (JAX, over).
    assert [(p['market'], p['pick'], p['result']) for p in rec['predictions']] == [
        ('winner', 'PIT', 'hit'), ('spread', 'JAX', 'miss'), ('total', 'over', 'miss')]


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
    # NFL: nflverse line -1.5 (home margin) -> JAX +1.5 spread. Team model says JAX; our pick follows
    # Kalshi (PIT 55%) and the line (PIT by 1.5): PIT, which won.
    assert nfl['market']['spread_home'] == 1.5
    assert nfl['pick'] == dict(home_win=0.45, home_margin=-1.5, total=44.5)
    assert [(p['label'], p['result']) for p in nfl['predictions']] == [('PIT to win', 'hit'), ('JAX +1.5', 'miss'), ('Over 44.5', 'miss')]
    # NBA: Kalshi "SAS wins by over 5.5" (file stores 6.0 = win by 6+) -> SAS -5.5.
    assert nba['market']['spread_home'] == 5.5
    assert nba['pick'] == dict(home_win=0.355, home_margin=-5.5, total=225.5)
    assert [(p['label'], p['result']) for p in nba['predictions']] == [('SAS to win', 'hit'), ('SAS −5.5', 'hit'), ('Over 225.5', 'hit')]
    assert nba['final'] == dict(away=120, home=110, status='Final', espn_id='401', observed_at=G.iso(NOW), source='ESPN scoreboard')
    assert d['totals']['all']['hit'] == 4 and d['totals']['all']['miss'] == 2
    assert d['totals']['nba:spread']['hit'] == 1 and d['totals']['total']['miss'] == 1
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
              dict(home_margin=-5, total=50), dict(home_margin=3, total=47, home_win=0.5), dict(home_margin=0, total=40)):
        for mk in (dict(spread_home=1.5, total=44.5, kalshi_home_win=0.45), dict(spread_home=5.5, total=225.5),
                   dict(spread_home=3, total=47), dict(spread_home=-3, total=47), {}):
            for score in ((21, 20), (120, 110), (13, 10), (20, 27), (24, 24)):
                cases.append(dict(model=m, market=mk, final=dict(away=score[0], home=score[1])))
    script = ("const R=require(process.argv[1]);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "console.log(JSON.stringify(cases.map(c=>[R.ourPick(c),R.grade(Object.assign({away:'A',home:'B'},c),c.final)"
              ".map(p=>[p.market,p.side,p.label,p.result,p.playable,p.model_prob,p.price])])))")
    out = subprocess.run([node, '-e', script, str(ROOT / 'results.js')], input=json.dumps(cases),
                         capture_output=True, text=True, check=True).stdout
    js = json.loads(out)
    py = []
    for c in cases:
        rec = G.grade(dict(away='A', home='B', model=c['model'], market=c['market'], final=c['final']))
        py.append([rec['pick'], [[p['market'], p['side'], p['label'], p['result'], p['playable'], p.get('model_prob'), p.get('price')]
                                 for p in rec['predictions']]])
    assert js == py


def test_winner_worse_than_minus_150_is_info_only():
    heavy = G.predictions(dict(home_margin=-9.36, home_win=0.197), dict(kalshi_home_win=0.145), 'SF', 'LAC')[0]
    assert heavy['pick'] == 'SF' and heavy['price'] == 0.855 and heavy['playable'] is False
    ok = G.predictions(dict(home_margin=2, home_win=0.56), dict(kalshi_home_win=0.60), 'A', 'B')[0]
    assert ok['playable'] is True          # exactly -150 counts
    rec = G.grade(dict(sport='nfl', away='SF', home='LAC', model=dict(home_margin=-9.36, home_win=0.197, total=48.9),
                       market=dict(kalshi_home_win=0.145, spread_home=11.5, total=49.5), final=dict(away=30, home=20)))
    t = G.totals([rec])
    # SF at 85.5c: the winner call is info only, so the playable record has just the spread and total.
    assert t['winner']['hit'] + t['winner']['miss'] == 1 and t['playable']['hit'] + t['playable']['miss'] == 2


def test_nba_spread_strike_new_format(tmp_path):
    nba_file(tmp_path)
    d = json.loads((tmp_path / 'nba_picks_results.json').read_text())
    d['games'][0]['kalshi_spread'] = dict(team='SAS', points=5.5, strike=5.5)   # v0.21.12 nba_picks format
    (tmp_path / 'nba_picks_results.json').write_text(json.dumps(d))
    r = G.build(tmp_path, offline=True, now=NOW)['games'][0]
    assert r['market']['spread_home'] == 5.5 and r['pick']['home_margin'] == -5.5


def test_pending_game_saved_before_picks_existed_takes_pick_from_same_file(tmp_path):
    nba_file(tmp_path)
    d = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=10))
    for r in d['games']:
        r.pop('pick')                       # as saved by v0.21.20
    (tmp_path / G.OUTPUT).write_text(json.dumps(d))
    f = json.loads((tmp_path / 'nba_picks_results.json').read_text())
    f['games'][0]['blend_home_win'] = 0.36
    (tmp_path / 'nba_picks_results.json').write_text(json.dumps(f))
    d2 = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=9))
    assert d2['games'][0]['pick']['home_win'] == 0.36 and d2['updated'] == 1
    G.validate(d2, d)


def q(ask, team=None, strike=None, bid=None):
    d = dict(ticker=f'K-{team}-{strike}-{ask}', url='https://kalshi.com/x', ask=ask, bid=ask - 0.01 if bid is None else bid, fee=0.02)
    return d if strike is None else dict(d, team=team, strike=strike)


def test_main_pick_is_the_winner_or_the_same_teams_spread():
    spreads = [q(0.65, 'WAS', 4.5), q(0.59, 'WAS', 6.5), q(0.55, 'WAS', 7.5), q(0.60, 'ASU', 1.5)]
    pick = lambda ask, sp=spreads: G.choose_main('home', 'WAS', dict(winner={'WAS': q(ask)}, spreads=sp))
    assert (pick(0.60)['market'], pick(0.60)['line']) == ('winner', None)              # -150 itself is in
    assert (pick(0.74)['market'], pick(0.74)['line'], pick(0.74)['team']) == ('spread', -6.5, 'WAS')
    assert pick(0.74, spreads[:1]) is None and pick(0.74, []) is None                  # nothing from -150 to +150 yet
    assert pick(0.74, [q(0.59, 'WAS', 6.5, bid=0.30)]) is None                         # no real price
    assert G.choose_main('home', 'WAS', None) is None


def test_own_chance_has_no_price_in_it():
    model = dict(home_win=0.7446, home_margin=10.6)
    assert G.own_chance('cfb', model, dict(market='winner', side='away')) == 0.2554
    assert G.own_chance('cfb', model, dict(market='spread', side='home', line=-7.5)) == pytest.approx(0.5744, abs=2e-3)
    assert G.own_chance('nba', dict(home_win=0.5, home_margin=9), dict(market='spread', side='away', line=-3.5)) < 0.5
    assert G.own_chance('nfl', {}, dict(market='spread', side='home', line=-3.5)) is None


def test_first_main_pick_is_kept_and_graded(tmp_path):
    nba_file(tmp_path)
    f = tmp_path / 'nba_picks_results.json'
    d = json.loads(f.read_text())
    d['games'][0]['quotes'] = dict(winner=dict(SAS=q(0.66), CLE=q(0.36)), spreads=[q(0.58, 'SAS', 2.5), q(0.52, 'SAS', 4.5)])
    f.write_text(json.dumps(d))
    one = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=10))
    m = one['games'][0]['main']
    assert (m['team'], m['side'], m['line'], m['ask']) == ('SAS', 'away', -2.5, 0.58)
    assert [p['label'] for p in one['games'][0]['predictions'] if p.get('main')] == ['SAS −2.5']
    win = one['games'][0]['predictions'][0]
    assert (win['label'], win['ask'], win['fee']) == ('SAS to win', 0.66, 0.02) and win['ticker']   # for the parlay
    (tmp_path / G.OUTPUT).write_text(json.dumps(one))
    # Later the price moves and Kalshi's favourite flips: same bet, same price, with today's price next to it.
    d['generated_at'] = '2026-12-14T23:30:00+00:00'
    d['games'][0].update(kalshi_home_win=0.55, quotes=dict(winner=dict(SAS=q(0.46), CLE=q(0.55)), spreads=[dict(q(0.44, 'SAS', 2.5), ticker=m['ticker'])]))
    f.write_text(json.dumps(d))
    two = G.build(tmp_path, offline=True, now=NOW - timedelta(hours=9))
    r = two['games'][0]
    assert (r['main']['ticker'], r['main']['ask'], r['main']['ask_now']) == (m['ticker'], 0.58, 0.44)
    assert [p['label'] for p in r['predictions'][:2]] == ['SAS to win', 'SAS −2.5']
    G.validate(two, one)
    (tmp_path / G.OUTPUT).write_text(json.dumps(two))
    done = G.build(tmp_path, fetch=lambda u: scoreboard('SA', 'CLE', 112, 110), now=NOW)
    assert [p['result'] for p in done['games'][0]['predictions'][:2]] == ['hit', 'miss']      # won by 2, not by 3
    assert done['totals']['main'] == dict(hit=0, miss=1, push=0, pending=0, hit_rate=0.0)
    G.validate(done, two)
    bad = json.loads(json.dumps(done))
    bad['games'][0]['main']['ask'] = 0.5
    with pytest.raises(ValueError):
        G.validate(bad, done)
