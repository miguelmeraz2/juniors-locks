"""v0.21.11: NBA injury report parsing and its place in the 30-minute refresh (offline)."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import nba_injuries as N  # noqa: E402

RAW = {'injuries': [
    {'id': '13', 'displayName': 'Los Angeles Lakers', 'injuries': [
        {'status': 'Day-To-Day', 'date': '2026-12-14T20:10Z', 'shortComment': 'Probable for Monday.',
         'athlete': {'displayName': 'Player B', 'position': {'abbreviation': 'G'}, 'team': {'abbreviation': 'LAL'}},
         'details': {'type': 'Ankle', 'side': 'Left', 'returnDate': '2026-12-16'}},
        {'status': 'Out', 'athlete': {'displayName': 'Player A', 'position': {'abbreviation': 'F'}}, 'details': {'type': 'Knee', 'side': 'Not Specified'}},
        {'status': '', 'athlete': {'displayName': 'No Status'}},
    ]},
    {'id': '2', 'displayName': 'Boston Celtics', 'injuries': [
        {'type': {'description': 'questionable'}, 'athlete': {'fullName': 'Player C'}}]},
    {'injuries': []},
]}


def test_parse_groups_sorts_and_cleans():
    d = N.build(RAW, at='2026-12-15T06:00:00+00:00')
    assert [t['team'] for t in d['teams']] == ['Boston Celtics', 'Los Angeles Lakers']
    lal = d['teams'][1]
    assert lal['team_id'] == '13' and lal['abbreviation'] == 'LAL'
    assert [p['player'] for p in lal['players']] == ['Player A', 'Player B']   # Out before Day-To-Day; no-status row dropped
    a, b = lal['players']
    assert a['detail'] == 'Knee' and a['pos'] == 'F'
    assert b['detail'] == 'Left Ankle' and b['comment'] == 'Probable for Monday.' and b['return_date'] == '2026-12-16'
    assert d['teams'][0]['players'][0]['status'] == 'Questionable'
    assert N.validate(d) == {'teams': 2, 'players': 3}


def test_validate_refuses_empty_download():
    with pytest.raises(ValueError, match='empty'):
        N.validate(N.build({'injuries': []}))


def test_injuries_run_in_the_quick_refresh():
    import cloud
    assert 'nba-injuries' in cloud.plan('quick') and 'nba-injuries' in cloud.plan('full')
    src = (ROOT / 'model' / 'refresh_all.py').read_text()
    assert "'nba-injuries':('nba_injuries.py','nba_injuries_results.json')" in src
    import refresh_all
    assert refresh_all.validate(N.build(RAW), 'nba-injuries') == {'teams': 2, 'players': 3}


def test_cards_read_the_nba_file():
    js = (ROOT / 'extras.js').read_text()
    assert 'model/nba_injuries_results.json' in js
    assert re.search(r'sport === "NBA"', js)
