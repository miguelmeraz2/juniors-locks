"""v0.21.30: the confidence cutoffs (model/confidence.py). The result built on them: test_recommend.py."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import confidence as C  # noqa: E402

CONF = C.build()


def test_committed_json_matches_builder():
    on_disk = json.loads((ROOT / 'model' / 'confidence.json').read_text(encoding='utf-8'))
    assert on_disk == json.loads(json.dumps(CONF)), 'run python3 model/confidence.py'


def test_cutoffs_follow_past_results():
    assert {s: v['take_at'] for s, v in CONF['sports'].items()} == {
        'NFL': 0.65, 'NBA': 0.65, 'NCAAF': 0.70, 'CDL': 0.70, 'SOCCER': 0.60}
    for sport, v in CONF['sports'].items():
        take, skip = (v[k]['hits'] / v[k]['picks'] for k in ('take', 'skip'))
        assert v['take']['picks'] >= 200 and take >= C.TARGET > skip, sport


def test_main_calls_need_a_record():
    assert {s: v['proven'] for s, v in CONF['main'].items()} == {'NFL': True, 'NCAAF': False, 'NBA': False, 'CDL': False, 'SOCCER': False}
    assert not C.main_record((99, 99, 0, 0))['proven']      # too few
    assert C.main_record((100, 60, 0, 0))['proven'] and not C.main_record((1000, 599, 0, 0))['proven']


def test_cutoff_needs_every_level_above_it_to_hold_up():
    assert C.cutoff([(.5, 100, 90), (.6, 100, 50), (.7, 100, 80)]) == .7   # a lucky low level doesn't count
    assert C.cutoff([(.5, 100, 90), (.6, 100, 50)]) is None
