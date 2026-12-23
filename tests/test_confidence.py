"""v0.21.30: take it / skip it (model/confidence.py + confidence.js)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import confidence as C  # noqa: E402

CONF = C.build()


def test_committed_json_matches_builder():
    on_disk = json.loads((ROOT / 'model' / 'confidence.json').read_text(encoding='utf-8'))
    assert on_disk == json.loads(json.dumps(CONF)), 'run python3 model/confidence.py'


def test_cutoffs_follow_past_results():
    assert {s: v['take_at'] for s, v in CONF['sports'].items()} == {
        'NFL': 0.70, 'NBA': 0.65, 'NCAAF': 0.70, 'CDL': 0.70, 'SOCCER': 0.60}
    for sport, v in CONF['sports'].items():
        take, skip = (v[k]['hits'] / v[k]['picks'] for k in ('take', 'skip'))
        assert v['take']['picks'] >= 200 and take >= C.TARGET > skip, sport


def test_main_calls_need_a_record():
    assert {s: v['proven'] for s, v in CONF['main'].items()} == {'NFL': True, 'NCAAF': True, 'NBA': False, 'CDL': False, 'SOCCER': False}
    assert not C.main_record((99, 99, 0, 0))['proven']      # too few
    assert C.main_record((100, 60, 0, 0))['proven'] and not C.main_record((1000, 599, 0, 0))['proven']


def test_cutoff_needs_every_level_above_it_to_hold_up():
    assert C.cutoff([(.5, 100, 90), (.6, 100, 50), (.7, 100, 80)]) == .7   # a lucky low level doesn't count
    assert C.cutoff([(.5, 100, 90), (.6, 100, 50)]) is None


JS = r"""
const fs = require('fs'), assert = require('node:assert/strict');
const [, , json, root] = process.argv;
global.window = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(fs.readFileSync(json, 'utf8'))) });
require(root + '/confidence.js');
require(root + '/prediction.js');
const C = window.JLConfidence, P = window.JLPrediction;
assert.equal(C.callForPick('NFL', { own: 0.9 }), null); // cutoffs not loaded yet
const pred = (main, x) => Object.assign({ homeFav: true, favName: 'Washington', other: 'Arizona State', prob: 0.74, own: 0.74, main }, x);
const bet = (x) => Object.assign({ market: 'spread', side: 'home', team: 'WASH', line: -7.5, ask: 0.55, bid: 0.54, ask_now: 0.55, own: 0.62 }, x);
C.ready().then(() => {
  const call = (s, own) => C.callForPick(s, { own }).call;
  assert.equal(call('NFL', 0.70), 'take');
  assert.equal(call('NFL', 0.697), 'take'); // the card says 70%
  assert.equal(call('NFL', 0.694), 'skip');
  assert.equal(call('NBA', 0.65), 'take');
  assert.equal(call('NCAAF', 0.65), 'skip');
  assert.match(C.callForPick('NFL', { own: 0.3 }).reason, /leans the other way/);
  assert.match(C.callForPick('NFL', { own: null }).reason, /enough data/);
  assert.equal(C.callForPick('NFL', { even: true, own: 0.5 }), null);
  assert.equal(C.callForPick('NFL', null), null);

  // Kalshi's price can change the pick, but never the confidence we show for a side.
  const nba = (k) => P.fromNBA({ home: 'OKC', away: 'DET', kalshi_home_win: k, blend_home_win: k, model: { home_win: 0.7, home_margin: 6, total: 220 } }, { model: { w: 0 } });
  for (const k of [0.51, 0.6, 0.95]) assert.equal(C.callForPick('NBA', nba(k)).confidence, 0.7);
  const away = C.callForPick('NBA', nba(0.4)); // the card picks DET, our own data has OKC
  assert.equal(away.call, 'skip');
  assert.ok(Math.abs(away.confidence - 0.3) < 1e-9);
  // College football: the team model, not the number blended with the line.
  const cfb = P.fromCFB({ home: 'ORE', away: 'HOU', home_name: 'Oregon', away_name: 'Houston', kalshi_home_win: 0.6, line: { spread_home: 3, total: 56 },
    outlook: {}, model: { home_win: 0.5956, home_margin: 4.2, total: 55.7 }, team_model: { home_win: 0.8375, home_margin: 16.7, total: 48.7 } }, {});
  assert.equal(cfb.prob, 0.5956);
  assert.equal(C.callForPick('NCAAF', cfb).confidence, 0.8375);
  assert.equal(C.callForPick('NCAAF', cfb).call, 'take');

  const m = { home: 0.62, draw: 0.2, away: 0.18 };
  assert.equal(C.callForSoccer({ model: m }, { pick: { who: 'home' } }).call, 'take');
  assert.match(C.callForSoccer({ model: m }, { pick: { who: 'away' } }).reason, /leans the other way/);
  assert.equal(C.callForSoccer({ model: m, started: true }, { pick: { who: 'home' } }), null);
  assert.equal(C.callForCdl({ own: 0.72 }).call, 'take');
  assert.equal(C.callForCdl({ own: 0.45 }).call, 'skip');
  assert.equal(C.callForCdl({ even: true, own: 0.5 }), null);

  // The main pick: the saved bet, our own chance for that exact bet, and only sports with a record say Take it.
  let x = C.mainPick('NCAAF', pred(bet()));
  assert.deepEqual([x.label, x.market, x.price, x.call, x.confidence, x.cutoff], ['Washington −7.5', 'spread', 0.55, 'take', 0.62, 0.6]);
  assert.equal(C.mainPick('NCAAF', pred(bet({ own: 0.594 }))).call, 'skip');
  assert.match(C.mainPick('NBA', pred(bet())).reason, /only hit 53%/);
  assert.match(C.mainPick('NCAAF', pred(bet({ ask_now: 0.66 }))).reason, /moved past/);
  assert.match(C.mainPick('NFL', pred(bet({ market: 'winner', line: null, own: 0.4 }))).reason, /leans the other way/);
  assert.equal(C.mainPick('NFL', pred(bet({ side: 'away' }))).label, 'Arizona State −7.5');
  assert.equal(C.mainPick('NFL', pred(null)), null);                      // 74% to win and no saved bet: nothing in range
  assert.equal(C.waiting('NFL', pred(null)).call, 'skip');
  assert.equal(C.waiting('NFL', pred(null)).confidence, 0.74);
  assert.equal(C.mainPick('NFL', pred(null, { prob: 0.55, own: 0.55 })).label, 'Washington to win');
  assert.equal(C.mainPick('NFL', pred(null, { even: true })), null);

  const row = (label, ask) => ({ label, ask, bid: ask - 0.01 });
  const u = (...markets) => ({ event_ticker: 'E1', home_short: 'Real Madrid', away_short: 'Getafe', markets, model: { home: 0.7, draw: 0.2, away: 0.1, home_by: { 2: 0.48 } } });
  const n = { pick: { who: 'home', name: 'Real Madrid', prob: 0.7 }, home: 0.7, draw: 0.2, away: 0.1 };
  x = C.mainSoccer(u(row('Real Madrid wins', 0.7), row('Real Madrid wins by 2+', 0.47)), n);
  assert.deepEqual([x.label, x.price, x.confidence, x.call], ['Real Madrid −1.5', 0.47, 0.48, 'skip']);
  assert.equal(C.mainSoccer(u(row('Real Madrid wins', 0.58), row('Real Madrid wins by 2+', 0.41)), n).label, 'Real Madrid to win');
  assert.equal(C.mainSoccer(u(row('Real Madrid wins', 0.7), row('Real Madrid wins by 2+', 0.35)), n), null);
  // Three results: 44% can still be the one our own numbers like most.
  const close = Object.assign(u(row('Real Madrid wins', 0.45)), { model: { home: 0.44, draw: 0.28, away: 0.28 } });
  assert.match(C.mainSoccer(close, n).reason, /60% or higher/);
  assert.equal(C.waitingSoccer(u(), n).confidence, 0.7);
  assert.equal(C.mainCdl({ pFav: 0.58, own: 0.7, fav: 'FaZe Vegas', kalshi: {} }).call, 'skip'); // too few past results
  assert.equal(C.mainCdl({ pFav: 0.7, own: 0.7, fav: 'FaZe Vegas' }), null);
}).catch((e) => { console.error(e); process.exit(1); });
"""


def test_calls_use_our_own_chance(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    script = tmp_path / 'run.js'
    script.write_text(JS)
    p = subprocess.run([node, str(script), str(ROOT / 'model' / 'confidence.json'), str(ROOT)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr


def test_pages_load_confidence_script():
    for page in ('slate.html', 'cdl.html', 'epl.html', 'laliga.html'):
        assert 'src="confidence.js?v=' in (ROOT / page).read_text(encoding='utf-8'), page
