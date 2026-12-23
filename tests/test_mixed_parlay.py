"""v0.21.33: the mixed parlay follows its fixed rule, stays put for the day, and is graded by the Pick tracker."""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import mixed_parlay as M  # noqa: E402
import tracker as T  # noqa: E402

NOW = datetime(2026, 12, 19, 17, 0, tzinfo=timezone.utc)   # 9 AM Pacific
CONF = json.loads((ROOT / 'model' / 'confidence.json').read_text())


def game(sport, home, ask, own, start=None, side='home', gap=0.01, age=0, away=None):
    away = away or home + 'X'
    start = start or NOW + timedelta(hours=5)
    team = home if side == 'home' else away
    return dict(key=f'{sport}:{away}@{home}', sport=sport, home=home, away=away, home_name=home + ' Town', away_name=away + ' City',
                kickoff=start.isoformat(), snapshot_at=NOW.isoformat(), market=dict(lines_at=(NOW - timedelta(hours=age)).isoformat()),
                model=dict(home_win=own if side == 'home' else 1 - own),
                winner_quotes={side: dict(ticker='K-' + team, url='https://kalshi.com/markets/x', ask=ask, bid=round(ask - gap, 2), fee=0.01)},
                predictions=[dict(market='winner', side=side, pick=team, model_prob=round(ask - 0.01, 2))])


def build(*games, old=None, now=NOW):
    return M.build(dict(games=list(games)), CONF, old, now)


def test_takes_the_most_likely_set_across_sports():
    d = build(game('nba', 'AAA', 0.70, 0.71), game('nba', 'BBB', 0.74, 0.8), game('cfb', 'CCC', 0.72, 0.75, side='away'), game('nfl', 'DDD', 0.62, 0.72))
    p = d['parlay']
    assert [x['label'] for x in p['legs']] == ['BBB Town to win', 'CCCX City to win']   # .74 x .72 = .533
    assert p['price_product'] == pytest.approx(0.5328) and p['payout_multiple'] == pytest.approx(1 / 0.5328, abs=1e-3)
    assert p['price_with_fees'] == pytest.approx(0.75 * 0.73) and p['combined_model_prob'] == pytest.approx(0.73 * 0.71)
    assert d['date'] == '2026-12-19' and d['parlay_note'] is None and p['price_now'] == p['price_product'] and p['changed'] == []


@pytest.mark.parametrize('why,bad', [
    ('one sport only', game('nba', 'BBB', 0.72, 0.8)),
    ('our confidence is under the cutoff', game('cfb', 'BBB', 0.72, 0.69)),
    ('already started', game('cfb', 'BBB', 0.72, 0.8, start=NOW - timedelta(minutes=1))),
    ('tomorrow in Pacific time', game('cfb', 'BBB', 0.72, 0.8, start=NOW + timedelta(hours=16))),
    ('wide bid-ask gap', game('cfb', 'BBB', 0.72, 0.8, gap=0.08)),
    ('old price', game('cfb', 'BBB', 0.72, 0.8, age=4)),
    ('pays too little', game('cfb', 'BBB', 0.90, 0.95)),
    ('pays too much', game('cfb', 'BBB', 0.55, 0.8)),
    ('leg too expensive', game('cfb', 'BBB', 0.95, 0.97)),
    ('sport not in the test', dict(game('cfb', 'BBB', 0.72, 0.8), sport='cdl')),
])
def test_no_parlay_unless_every_rule_is_met(why, bad):
    good = game('nba', 'AAA', 0.70, 0.71)
    d = build(good, bad)
    assert d['parlay'] is None and d['parlay_note'] == M.NONE, why
    assert build(good, game('cfb', 'BBB', 0.72, 0.8))['parlay'], 'the same day with a good second leg has one'


def test_stays_for_the_day_and_says_when_a_pick_changes():
    a, b = game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8)
    first = build(a, b)
    better = [game('nba', 'AAA', 0.66, 0.71), game('cfb', 'BBB', 0.72, 0.8), game('nfl', 'CCC', 0.75, 0.9)]
    second = build(*better, old=first, now=NOW + timedelta(minutes=30))
    assert [x['ticker'] for x in second['parlay']['legs']] == [x['ticker'] for x in first['parlay']['legs']]
    assert second['parlay']['price_product'] == first['parlay']['price_product'] and second['parlay']['picked_at'] == first['parlay']['picked_at']
    assert second['parlay']['price_now'] == pytest.approx(0.66 * 0.72)
    better[0]['predictions'][0]['side'] = 'away'
    assert build(*better, old=second, now=NOW + timedelta(hours=1))['parlay']['changed'] == ['AAA Town to win']
    # After a game starts there is no price to compare with; the next day starts fresh.
    assert build(*better, old=second, now=NOW + timedelta(hours=6))['parlay']['price_now'] is None
    assert build(*better, old=second, now=NOW + timedelta(days=1))['parlay'] is None


def test_tracker_records_and_grades_it_once(tmp_path):
    d = build(game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8))
    (tmp_path / M.OUTPUT).write_text(json.dumps(d))
    result = {}
    fetch = lambda t: dict(ticker=t, status='finalized' if t in result else 'active', result=result.get(t, ''), yes_bid_dollars='0.70', yes_ask_dollars='0.71')
    led = T.build(tmp_path, None, fetch=fetch, candles=lambda *a, **k: [], at=NOW)
    (e,) = led['ledger']
    assert (e['category'], e['sport'], e['name'], e['date']) == ('parlay', 'mixed', 'Mixed parlay', '2026-12-19')
    assert [x['sport'] for x in e['legs']] == ['cfb', 'nba'] or [x['sport'] for x in e['legs']] == ['nba', 'cfb']
    assert e['cost'] == d['parlay']['price_with_fees']
    (tmp_path / M.OUTPUT).write_text(json.dumps(build(game('nba', 'AAA', 0.60, 0.71), game('cfb', 'BBB', 0.72, 0.8), old=d, now=NOW + timedelta(minutes=30))))
    result.update({'K-AAA': 'yes', 'K-BBB': 'yes'})
    led = T.build(tmp_path, led, fetch=fetch, candles=lambda *a, **k: [], at=NOW + timedelta(hours=12))
    T.validate(led)
    assert len(led['ledger']) == 1 and led['ledger'][0]['result'] == 'won'
    assert led['summary']['by_sport']['mixed']['parlay']['won'] == 1


def test_refresh_runs_it_between_the_saved_picks_and_the_tracker(tmp_path):
    src = (ROOT / 'model' / 'refresh_all.py').read_text(encoding='utf-8')
    assert src.index("'picks-results':(") < src.index("'picks-mixed':('mixed_parlay.py','mixed_picks_results.json')") < src.index("'picks-tracker':(")
    import refresh_all
    d = build(game('nba', 'AAA', 0.70, 0.71), game('cfb', 'BBB', 0.72, 0.8))
    assert refresh_all.validate(d, 'picks-mixed')['parlay_legs'] == 2
    assert refresh_all.validate(build(), 'picks-mixed')['parlay_legs'] == 0
    out = subprocess.run([sys.executable, str(ROOT / 'model' / 'refresh_all.py'), '--only', 'picks-mixed', '--dry-run'], capture_output=True, text=True)
    planned = re.findall(r'picks-\w+', out.stdout)
    assert planned == [] or planned[0] == 'picks-mixed' and len(planned) == len(set(planned))


def test_page_shows_the_file_and_the_tested_record():
    js = (ROOT / 'today.js').read_text(encoding='utf-8')
    assert 'file("mixed_picks")' in js and 'id="td-parlay"' in (ROOT / 'today.html').read_text(encoding='utf-8')
    for f in ('tracker.js', 'units.js'):
        assert 'mixed: "Mixed parlay"' in (ROOT / f).read_text(encoding='utf-8')
    assert build()['tested']['hits'] <= build()['tested']['parlays']
