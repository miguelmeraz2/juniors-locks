"""v0.21.39: one Best Pick, Lean or Pass per game (model/recommend.py + recommend.js), the same on every page."""
import copy
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import confidence  # noqa: E402
import game_results as GR  # noqa: E402
import kalshi  # noqa: E402
import recommend as R  # noqa: E402

NOW = datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)
CONF = confidence.build()


def bet(**kw):
    b = dict(market='moneyline', team='Houston Texans', line=None, label='Houston Texans to win', ask=0.55, fee=0.02, own=0.65,
             priced_at=GR.iso(NOW - timedelta(minutes=20)), ticker='T', win_chance=0.6)
    b.update(kw)
    b['required'] = max(0.6, (b['ask'] or 0) + (b['fee'] or 0))
    return b


def call(sport='nfl', review=(), **kw):
    return R.decide(sport, bet(**kw), list(review), CONF, NOW)


@pytest.mark.parametrize('want, kw, says', [
    ('best', {}, 'Past picks like this hit 62%'),
    ('best', dict(own=0.596), '60%'),                                 # the page shows 60%
    ('lean', dict(own=0.594), 'needs 60%'),
    ('best', dict(ask=0.60, own=0.62), 'we need 62%'),                # 60c and the fee: 62% is needed
    ('pass', dict(ask=0.60, own=0.61), 'We need 62%'),
    ('pass', dict(own=0.56), 'We need 60%'),
    ('pass', dict(own=0.40), 'likes the other side'),
    ('pass', dict(own=None), 'no number'),
    ('pass', dict(ask=None), 'have a Kalshi price'),
    ('pass', dict(ask=0.61, own=0.9), 'more than −150'),
    ('pass', dict(ask=0.61, own=0.9, moved=True), 'price has moved'),
    ('pass', dict(ask=0.39, own=0.9), 'likely enough'),
    ('lean', dict(priced_at=GR.iso(NOW - timedelta(hours=4))), '3 hours old'),
    ('lean', dict(priced_at=None), '3 hours old'),
    ('lean', dict(review=['Philadelphia Eagles quarterback is listed as out.']), 'needs checking'),
    ('lean', dict(sport='nba'), 'only hit 53%'),
    ('lean', dict(sport='cdl'), 'enough past CDL results'),
    ('lean', dict(sport='epl'), 'enough past soccer results'),
    ('lean', dict(sport='cfb'), 'only hit 59.9%. We need 60%'),
])
def test_the_rule(want, kw, says):
    got, reason = call(**kw)
    assert got == want and says in reason, (got, reason)


def test_a_likely_winner_can_still_be_a_pass():
    """The Texans at Eagles case: 73% to win, 45% to cover."""
    got, reason = call(market='spread', line=-4.5, label='Houston Texans −4.5', own=0.45, win_chance=0.73)
    assert got == 'pass'
    assert reason == 'Houston Texans should win (73%), but our model gives them only a 45% chance to cover −4.5. We need 60% at this price.'


def soccer(kick=NOW + timedelta(hours=5), win=0.55, own=0.62):
    row = lambda label, ask, p: dict(label=label, ticker='K-' + label, url='https://kalshi.com/x', ask=ask, bid=ask - 0.02, fee=0.02, model=p)
    return dict(event_ticker='E1', date=kick.date().isoformat(), kickoff=GR.iso(kick), home='Real Madrid CF', away='Getafe CF', home_short='Real Madrid',
                away_short='Getafe', started=False, model=dict(home=own, draw=0.22, away=0.78 - own, home_by={'2': 0.4}, away_by={'2': 0.05}),
                markets=[row('Real Madrid wins', win, own), row('Draw', 0.26, 0.22), row('Getafe wins', 0.22, 0.78 - own), row('Real Madrid wins by 2+', win - 0.2, 0.4)])


def folder(tmp_path, u):
    shutil.copy(ROOT / 'model' / 'confidence.json', tmp_path)
    (tmp_path / 'laliga_results.json').write_text(json.dumps(dict(generated_at=GR.iso(NOW), upcoming=[u])))
    return tmp_path


def run(path, now):
    d = R.build(path, now)
    R.validate(d, R.read(path / R.OUTPUT))
    (path / R.OUTPUT).write_text(json.dumps(d))
    return d['games'][0] if d['games'] else None


def test_result_is_frozen_at_the_start_then_dropped(tmp_path):
    u = soccer()
    first = run(folder(tmp_path, u), NOW)
    assert (first['call'], first['headline'], first['started']) == ('lean', 'Real Madrid to win', False)
    folder(tmp_path, soccer(win=0.2, own=0.1))                         # new numbers after the start change nothing
    late = run(tmp_path, NOW + timedelta(hours=6))
    assert late == dict(first, started=True)
    assert run(tmp_path, NOW + timedelta(days=2)) == late
    assert run(tmp_path, NOW + timedelta(days=5)) is None


def test_a_postponed_match_opens_again(tmp_path):
    run(folder(tmp_path, soccer()), NOW)
    assert run(tmp_path, NOW + timedelta(hours=6))['started']
    folder(tmp_path, soccer(kick=NOW + timedelta(days=2)))
    assert not run(tmp_path, NOW + timedelta(hours=7))['started']


def test_soccer_bet_stays_for_the_last_day(tmp_path):
    run(folder(tmp_path, soccer()), NOW)
    folder(tmp_path, soccer(win=0.63))                                 # now over −150: same bet, and a pass
    g = run(tmp_path, NOW + timedelta(hours=1))
    assert g['call'] == 'pass' and g['headline'] == R.NO_PICK and g['pick']['label'] == 'Real Madrid to win' and 'price has moved' in g['reason']


def test_validate_refuses_a_loose_best_pick(tmp_path):
    d = R.build(folder(tmp_path, soccer()), NOW)
    R.validate(d)
    for change in (dict(call='best', review=['Starter out.']), dict(call='maybe'), dict(reason='')):
        bad = copy.deepcopy(d)
        bad['games'][0].update(change)
        with pytest.raises(ValueError):
            R.validate(bad)
    bad = copy.deepcopy(d)
    bad['games'][0]['pick']['own'] = 0.5
    with pytest.raises(ValueError):
        R.validate(bad)


def test_props_are_never_best_and_parlays_follow_the_games():
    leg = dict(kind='prop', ticker='P', side='no', label='Under 60.5', ask=0.5, fee=0.02, model_prob=0.9, why=dict(player_model_prob=0.1))
    rows = R.prop_rows('nfl', dict(best_plays=[leg, dict(leg, kind='total')]))
    assert [r['call'] for r in rows] == ['lean'] and rows[0]['pick']['own'] == pytest.approx(0.9)
    games = {'k': dict(key='k', sport='nfl', away='HOU', home='PHI', away_name='Houston Texans', home_name='Philadelphia Eagles',
                       win=dict(side='away', team='Houston Texans', chance=0.7), pick=dict(team_side='away'))}
    ours, other = (dict(key='k', sport='nfl', game='HOU @ PHI', kind='moneyline', team=t, side='yes', label=t + ' to win') for t in ('HOU', 'PHI'))
    tested = dict(hits=48, parlays=85)
    assert R.parlay_row('mixed', dict(legs=[ours], step='usual', tested=tested), games)['call'] == 'lean'
    assert R.parlay_row('mixed', dict(legs=[ours], step='thin', tested=tested), games)['call'] == 'pass'
    # v0.21.55: Today's parlay from every kind of bet is rated on its price, like the others.
    assert R.parlay_row('mixed', dict(legs=[ours], step='all', ev_per_dollar=-0.05), games)['call'] == 'pass'
    assert R.parlay_row('mixed', dict(legs=[ours], step='all', ev_per_dollar=0.02), games)['call'] == 'lean'
    assert R.parlay_row('nfl', dict(legs=[ours], ev_per_dollar=0.02), games)['call'] == 'lean'
    assert 'against our pick' in R.parlay_row('nfl', dict(legs=[ours, other], ev_per_dollar=0.02), games)['reason']
    assert R.parlay_row('nfl', None, games) is None


def test_parlay_leg_against_the_pick():
    leg = lambda **kw: dict(dict(kind='moneyline', team='PHI', side='yes'), **kw)
    assert kalshi.against_pick(leg(), 'HOU') and not kalshi.against_pick(leg(team='HOU'), 'HOU')
    assert kalshi.against_pick(leg(team='HOU', side='no'), 'HOU') and not kalshi.against_pick(leg(side='no'), 'HOU')
    assert not kalshi.against_pick(leg(kind='total', team=None), 'HOU')


def test_refresh_order():
    s = (ROOT / 'model' / 'refresh_all.py').read_text(encoding='utf-8')
    at = [s.index(f"'{j}'") for j in ('picks-mixed', 'picks-recommend', 'picks-tracker')]
    assert at == sorted(at)
    assert 'python3 model/recommend.py' in (ROOT / '.github/workflows/site.yml').read_text(encoding='utf-8')


PAGES = ('slate.html', 'today.html', 'cdl.html', 'epl.html', 'laliga.html', 'kalshi_picks.html', 'nba_kalshi.html', 'cfb_picks.html')


def test_every_page_reads_the_one_result():
    for page in PAGES:
        s = (ROOT / page).read_text(encoding='utf-8')
        assert 'src="recommend.js?v=' in s, page
    for f in ROOT.glob('*.js'):
        s = f.read_text(encoding='utf-8')
        assert 'JLConfidence' not in s and 'JLFair' not in s, f.name
        # Only recommend.js reads the file or names a call: a second engine can't come back unnoticed.
        assert f.name == 'recommend.js' or 'recommendations_results' not in re.sub(r'//.*', '', s), f.name
    for f in ROOT.glob('*.html'):
        assert not re.search(r'(confidence|fair_price)\.js', f.read_text(encoding='utf-8')), f.name


JS = r"""
const assert = require('node:assert/strict');
const [, , root] = process.argv;
global.window = {};
class Node {
  constructor(t) { this.tag = t; this.kids = []; this.style = {}; this.own = ''; }
  set textContent(t) { this.own = String(t); } get textContent() { return this.own + this.kids.map((k) => k.textContent).join(' '); }
  appendChild(k) { this.kids.push(k); return k; }
}
global.document = { createElement: (t) => new Node(t) };
const results = require(root + '/results.js');
window.JLResults = results;
require(root + '/recommend.js');
const JR = window.JLRecommend;
assert.match(JR.forKey('x') === null && JR.forSoccer({}).reason, /can’t be loaded/); // before the file is read
assert.equal(JR.forSoccer({}).call, null); // no result is not a Pass
const soon = new Date(Date.now() + 36e5).toISOString(), past = new Date(Date.now() - 36e5).toISOString();
const row = (x) => Object.assign({ sport: 'cfb', date: '2026-12-27', start: soon, away: 'ARIZ', home: 'ASU', away_name: 'Arizona', home_name: 'Arizona State', started: false, review: [],
  projected: { away: 31, home: 20 }, win: { side: 'away', team: 'Arizona', chance: 0.7 }, call: 'best', headline: 'Arizona −3.5', reason: 'Because.', markets: [],
  pick: { market: 'spread', team_side: 'away', team: 'Arizona', line: -3.5, label: 'Arizona −3.5', ask: 0.57, odds: '−133', own: 0.66, required: 0.6, url: 'https://kalshi.com/x' } }, x);
const none = { call: 'pass', headline: 'No qualifying pick', pick: null };
JR.use({ schema_version: 1, props: [], parlays: { nfl: { call: 'lean', reason: 'r' } }, games: [
  row({ key: 'cfb:2026-12-27:ARIZ@ASU' }), row({ key: 'L', call: 'lean' }), row(Object.assign({ key: 'P' }, none)), row({ key: 'S', start: past }),
  row({ key: 'E1', sport: 'epl', home: 'Leeds United', away: 'Everton FC' }), row({ key: '2026-12-27|faze|optic', sport: 'cdl' })] });
assert.equal(JR.forSoccer({ event_ticker: 'E1' }).key, 'E1');
assert.equal(JR.forSoccer({ home: 'Leeds United', away: 'Everton FC', kickoff: soon }).key, 'E1');
assert.equal(JR.forSoccer({ home: 'Leeds United', away: 'Everton FC', kickoff: '2025-01-01T12:00:00Z' }).key, null);
assert.equal(JR.forCdl({ team1: 'OpTic', team2: 'FaZe', date: '2026-12-27T20:00:00Z' }).key, '2026-12-27|faze|optic');
assert.equal(JR.forCdl({ team1: 'OpTic', team2: 'FaZe' }).key, null);           // the Matchup tab has no date
assert.deepEqual(JR.games('cfb').map((r) => r.key), ['cfb:2026-12-27:ARIZ@ASU', 'L', 'P']); // started games are not offered
assert.equal(JR.parlay('nfl').call, 'lean');
assert.equal(JR.parlay('nba'), null);

// A neutral-site game ESPN lists the other way round: the same call, with home and away exchanged.
results.setData({ games: [{ key: 'cfb:2026-12-27:ARIZ@ASU', sport: 'cfb', date: '2026-12-27', kickoff: '2026-12-27T20:00:00Z', away: 'ARIZ', home: 'ASU', away_name: 'Arizona', home_name: 'Arizona State', predictions: [] }] });
const side = (a, n) => ({ team: { abbreviation: a, displayName: n }, score: '' });
const g = (a, h) => ({ id: '1', state: 'pre', date: '2026-12-27T20:00:00Z', away: a, home: h });
const A = side('ARIZ', 'Arizona'), S = side('ASU', 'Arizona State');
const same = JR.forGame('NCAAF', g(A, S)), turned = JR.forGame('NCAAF', g(S, A));
assert.equal(same.pick.team_side, 'away');
assert.deepEqual([turned.pick.team_side, turned.win.side, turned.projected.home, turned.headline, turned.call], ['home', 'home', 31, 'Arizona −3.5', 'best']);

const text = (r, how) => { const n = new Node('div'); JR.draw(n, r, how); return n.textContent; };
assert.match(text(same), /Best Pick Arizona −3\.5.*−133 on Kalshi.*Our confidence 66% · we need 60%.*Because\./);
assert.match(text(JR.forKey('P')), /^Pass No qualifying pick/);
assert.equal(text(same, 'tag'), 'Best Pick');
const list = new Node('div');
JR.list(list, JR.games('cfb'));
assert.match(list.textContent, /3 bets checked: 1 Best, 1 Lean, 1 Pass/);
const empty = new Node('div');
JR.list(empty, [JR.forKey('P')]);
assert.match(empty.textContent, /No Best Pick right now/);
"""


def test_pages_find_and_draw_the_saved_result(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    (tmp_path / 'run.js').write_text(JS)
    p = subprocess.run([node, str(tmp_path / 'run.js'), str(ROOT)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
