"""v0.21.12: confidence tiers (model/confidence.py + confidence.js)."""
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


def test_every_site_sport_has_evidence():
    assert set(CONF['sports']) == {'NFL', 'NBA', 'NCAAF', 'CDL'}
    for sport, evs in CONF['sports'].items():
        kinds = {k for e in evs for k in e['kinds']}
        assert 'moneyline' in kinds, sport
        for e in evs:
            assert e['summary'] and e['source'], sport
            for b in e['buckets']:
                assert b['lo'] <= b['hi'], (sport, b)


def test_price_cap_is_minus_150():
    # Anything priced above 60c (worse than -150) is never better than Pass.
    assert CONF['rules']['max_price'] == 0.60
    assert C.tier(CONF, 'NCAAF', 'spread', 0.61, 0.20) == 'pass'
    assert C.tier(CONF, 'NCAAF', 'spread', 0.60, 0.02) == 'lean'
    # Long shots under 20c (+400) are left out too.
    assert C.tier(CONF, 'NCAAF', 'spread', 0.19, 0.05) == 'pass'
    assert C.tier(CONF, 'NCAAF', 'spread', 0.20, 0.05) == 'lean'


def test_no_edge_or_flagged_is_pass():
    assert C.tier(CONF, 'NFL', 'total', 0.45, 0.005) == 'pass'
    assert C.tier(CONF, 'NFL', 'total', 0.45, -0.02) == 'pass'
    assert C.tier(CONF, 'NFL', 'total', 0.45, None) == 'pass'
    assert C.tier(CONF, 'NFL', 'total', 0.45, 0.05, flagged=True) == 'pass'


def test_tiers_follow_the_backtest():
    # NFL sides/totals: the weekly-refit blend's ROI interval includes zero -> Lean at best.
    assert C.tier(CONF, 'NFL', 'spread', 0.50, 0.04) == 'lean'
    # NBA: betting model edges lost money with the interval below zero -> Pass.
    assert C.tier(CONF, 'NBA', 'moneyline', 0.50, 0.02) == 'pass'
    # CDL: small edges are noise (Lean); edges of 5+ points lost (interval below zero).
    assert C.tier(CONF, 'CDL', 'moneyline', 0.50, 0.02) == 'lean'
    assert C.tier(CONF, 'CDL', 'moneyline', 0.50, 0.06) == 'pass'
    # No sport has a profitable backtest bucket today, so nothing is Strong.
    for sport in CONF['sports']:
        for edge in (0.01, 0.03, 0.05, 0.1, 0.3):
            assert C.tier(CONF, sport, 'spread', 0.5, edge) != 'strong'
            assert C.tier(CONF, sport, 'moneyline', 0.5, edge) != 'strong'


def test_strong_needs_a_profitable_bucket_with_enough_bets():
    conf = json.loads(json.dumps(CONF))
    conf['sports']['NCAAF'][0]['buckets'] = [dict(min_edge=0.03, bets=150, roi=0.08, lo=0.01, hi=0.15)]
    assert C.tier(conf, 'NCAAF', 'spread', 0.5, 0.04) == 'strong'
    assert C.tier(conf, 'NCAAF', 'spread', 0.5, 0.02) == 'lean'   # below the bucket: untested
    conf['sports']['NCAAF'][0]['buckets'][0]['bets'] = 60
    assert C.tier(conf, 'NCAAF', 'spread', 0.5, 0.04) == 'lean'


JS = r"""
const fs = require('fs');
global.window = {};
const store = {};
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(fs.readFileSync(process.argv[2], 'utf8'))) });
require(process.argv[3]);
const C = window.JLConfidence;
const cases = JSON.parse(process.argv[4]);
C.ready().then(() => {
  const out = cases.map(([s, k, a, e, f]) => C.tier(s, k, a, e, f).tier);
  // pickLeg: -150 cap, skips props and flagged legs, best edge first, de-duplicates.
  const legs = [
    { ticker: 'A', side: 'yes', kind: 'spread', ask: 0.65, edge: 0.09, flags: [] },
    { ticker: 'B', side: 'yes', kind: 'prop', ask: 0.45, edge: 0.08, flags: [] },
    { ticker: 'C', side: 'no', kind: 'total', ask: 0.47, edge: 0.03, flags: ['x'] },
    { ticker: 'D', side: 'no', kind: 'total', ask: 0.55, edge: 0.011, flags: [] },
    { ticker: 'D', side: 'no', kind: 'total', ask: 0.55, edge: 0.011, flags: [] },
    { ticker: 'E', side: 'yes', kind: 'moneyline', ask: 0.40, edge: -0.01, flags: [] },
    { ticker: 'F', side: 'yes', kind: 'moneyline', ask: 0.05, edge: 0.02, flags: [] },
  ];
  const leg = C._pickLeg(legs, 0.6, 0.2);
  console.log(JSON.stringify({ out, leg: leg && leg.ticker, fee50: C._fee(0.5), fee60: C._fee(0.6) }));
});
"""


def test_js_mirror_matches_python(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    cases = [(s, k, a, e, f) for s in CONF['sports'] for k in ('spread', 'total', 'moneyline')
             for a in (0.1, 0.2, 0.4, 0.6, 0.62) for e in (-0.01, 0.005, 0.01, 0.02, 0.04, 0.06, 0.12) for f in (False, True)]
    script = tmp_path / 'run.js'
    script.write_text(JS)
    p = subprocess.run([node, str(script), str(ROOT / 'model' / 'confidence.json'), str(ROOT / 'confidence.js'), json.dumps(cases)],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    r = json.loads(p.stdout)
    assert r['out'] == [C.tier(CONF, *c[:4], flagged=c[4]) for c in cases]
    assert r['leg'] == 'D'
    assert r['fee50'] == 0.02 and r['fee60'] == 0.02


def test_pages_load_confidence_script():
    for page in ('slate.html', 'cdl.html', 'kalshi_picks.html', 'nba_kalshi.html', 'cfb_picks.html'):
        assert 'src="confidence.js?v=' in (ROOT / page).read_text(encoding='utf-8'), page
