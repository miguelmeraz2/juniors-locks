"""v0.21.28: La Liga, Premier League and CDL match picks in the Pick tracker (offline, no network)."""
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

import tracker as T  # noqa: E402

KICK = datetime(2026, 12, 26, 17, 30, tzinfo=timezone.utc)


def z(t):
    return t.isoformat().replace('+00:00', 'Z')


def soccer_file(shown, home=0.16, draw=0.21, away=0.64, **kw):
    """Hull City at home to Liverpool: the goals model likes Hull, Kalshi has Liverpool."""
    mk = lambda label, code, ask, model: dict(label=label, ticker=f'KXEPLGAME-26DEC26HULLIV-{code}', ask=ask, bid=round(ask - 0.01, 2),
                                              fee=0.02, model=model, url='https://kalshi.com/x')
    u = dict(event_ticker='KXEPLGAME-26DEC26HULLIV', date='2026-12-26', kickoff=z(KICK), started=False, home_short='Hull City',
             away_short='Liverpool', model=dict(home=0.38, draw=0.26, away=0.36),
             markets=[mk('Hull City wins', 'HUL', home, 0.38), mk('Draw', 'TIE', draw, 0.26), mk('Liverpool wins', 'LIV', away, 0.36)])
    return dict(generated_at=z(shown), upcoming=[dict(u, **kw)])


def cdl_files(shown, mid=0.4, day='2027-01-15', start='2027-01-15T19:00:00Z'):
    res = dict(upcoming=[dict(date=start, team1='Paris Gentle Mates', team2='FaZe Vegas', best_of=5)])
    row = lambda team, code, m: dict(ticker=f'KXCODGAME-27JAN15PARVEG-{code}', team=team, team1='Paris Gentle Mates', team2='FaZe Vegas',
                                     yes_bid=round(m - 0.01, 2), yes_ask=round(m + 0.01, 2), kalshi_mid=m, url='https://kalshi.com/y')
    return res, dict(date=day, kalshi_retrieved_at=shown,
                     cdl_compare=[row('Paris Gentle Mates', 'PAR', mid), row('FaZe Vegas', 'VEG', round(1 - mid, 4))])


def build(tmp, d, at, old=None, fetch=None):
    (tmp / 'epl_results.json').write_text(json.dumps(d))
    return T.build(tmp, old, fetch=fetch or (lambda t: dict(status='active')), candles=lambda *_: [], at=at)


def test_soccer_pick_is_recorded_once_on_match_day_and_graded(tmp_path):
    early = KICK - timedelta(days=3)
    out = build(tmp_path, soccer_file(early), early)
    assert out['ledger'] == []                                     # too early: the pick can still change
    day = KICK - timedelta(hours=20)
    out = build(tmp_path, soccer_file(day), day, out)
    (e,) = out['ledger']
    assert (e['sport'], e['category'], e['label'], e['ask'], e['date']) == ('epl', 'model_pick', 'Liverpool wins', 0.64, '2026-12-26')
    # The favourite flips an hour before kickoff: still one pick for the match, unchanged.
    late = KICK - timedelta(hours=1)
    out = build(tmp_path, soccer_file(late, home=0.6, away=0.2), late, out)
    assert [x['id'] for x in out['ledger']] == [e['id']]
    T.validate(out, dict(ledger=[e]))
    done = KICK + timedelta(hours=4)
    out = build(tmp_path, soccer_file(done, started=True), done, out,
                lambda t: dict(status='finalized', result='yes' if t.endswith('LIV') else 'no'))
    assert out['ledger'][0]['result'] == 'won'
    assert out['units']['by_sport']['epl']['7d']['singles']['won'] == 1


def test_soccer_favourite_over_minus_150_is_recorded_as_a_spread():
    day = KICK - timedelta(hours=2)
    d = soccer_file(day, away=0.7)
    u = d['upcoming'][0]
    u['model']['away_by'] = {'2': 0.4}
    by2 = dict(u['markets'][2], label='Liverpool wins by 2+', ticker='KXEPLSPREAD-26DEC26HULLIV-LIV2', ask=0.47, bid=0.45)
    u['markets'].append(by2)
    (e,) = [c for c in T.soccer_picks(Path('epl_results.json'), d) if c['category'] == 'model_pick']
    assert (e['label'], e['ticker'], e['ask'], e['model_prob']) == ('Liverpool wins by 2+', by2['ticker'], 0.47, pytest.approx(0.46 + 0.1 * (0.4 - 0.46)))
    by2.update(ask=0.39, bid=0.37)            # below +150: nothing in range, so the winner stays the recorded pick
    (e,) = [c for c in T.soccer_picks(Path('epl_results.json'), d) if c['category'] == 'model_pick']
    assert e['label'] == 'Liverpool wins'


def test_soccer_pick_needs_a_price_and_a_kickoff_ahead():
    p, day = Path('epl_results.json'), KICK - timedelta(hours=2)
    assert T.soccer_picks(p, soccer_file(day))
    assert not T.soccer_picks(p, soccer_file(day, markets=[]))
    assert not T.soccer_picks(p, soccer_file(day, started=True))
    assert not T.soccer_picks(p, soccer_file(day, kickoff=None))
    assert not T.soccer_picks(p, soccer_file(KICK + timedelta(minutes=5)))


def test_cdl_pick_is_kalshis_favourite():
    (c,) = T.cdl_picks(*cdl_files('2027-01-15T15:00:00+00:00'))
    assert (c['label'], c['ticker'], c['ask'], c['model_prob'], c['sport']) == ('FaZe Vegas to win', 'KXCODGAME-27JAN15PARVEG-VEG', 0.61, 0.6, 'cdl')
    (c,) = T.cdl_picks(*cdl_files('2027-01-15T15:00:00+00:00', mid=0.7))
    assert c['label'] == 'Paris Gentle Mates to win'
    assert T.cdl_picks(*cdl_files('2027-01-15T15:00:00+00:00', mid=0.5)) == []      # dead even: the card has no pick
    assert T.cdl_picks(*cdl_files('2027-01-15T15:00:00+00:00', day='2027-01-22')) == []  # prices for another day
    assert T.cdl_picks(*cdl_files('2027-01-15T19:30:00+00:00')) == []               # already started


def test_soccer_picks_match_the_cards():
    """Same pick and same chance as soccer_lines.js, for every priced match in the shipped files."""
    js = (ROOT / 'soccer_lines.js').read_text(encoding='utf-8')
    assert float(re.search(r'MODEL_WEIGHT = ([0-9.]+);', js).group(1)) == T.SOCCER_MODEL_WEIGHT
    page = (ROOT / 'soccer.js').read_text(encoding='utf-8')
    assert (float(re.search(r'PLAY_MIN = ([0-9.]+)', page).group(1)), float(re.search(r'PLAY_MAX = ([0-9.]+)', page).group(1)),
            float(re.search(r'const LEAN = ([0-9.]+)', page).group(1))) == T.SOCCER_PLAY
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    script = ('const L=require(process.argv[1]),d=JSON.parse(require("fs").readFileSync(process.argv[2],"utf8"));'
              'console.log(JSON.stringify(d.upcoming.filter(u=>!u.started&&u.event_ticker).map(u=>{const n=L.numbers(u);return [u.event_ticker,n.pick.who,n.pick.prob]})))')
    for name in T.SOCCER_FILES:
        f = ROOT / 'model' / name
        d = json.loads(f.read_text())
        shown = {t: (who, p) for t, who, p in json.loads(subprocess.run([node, '-e', script, str(ROOT / 'soccer_lines.js'), str(f)],
                                                                      capture_output=True, text=True, check=True).stdout)}
        for u in d['upcoming']:
            if u['event_ticker'] not in shown or not u.get('kickoff'):
                continue
            now = z(T.parse_time(u['kickoff']) - timedelta(hours=1))
            got = [c for c in T.soccer_picks(f, dict(generated_at=now, upcoming=[u])) if c['category'] == 'model_pick']
            who, p = shown[u['event_ticker']]
            label = {'home': f"{u['home_short']} wins", 'draw': 'Draw', 'away': f"{u['away_short']} wins"}[who]
            for c in got:
                if c['label'] == label + ' by 2+':   # v0.21.32: the club costs more than -150 to win
                    assert next(m['ask'] for m in u['markets'] if m['label'] == label) > T.MAIN_PRICE[1] >= c['ask'] >= T.MAIN_PRICE[0]
                    continue
                assert c['label'] == label and c['model_prob'] == pytest.approx(p, abs=1e-4)
            assert got or not any(m['label'] == label and m.get('bid') is not None for m in u['markets'])


def test_refresh_gives_the_tracker_the_match_files():
    s = (ROOT / 'model' / 'refresh_all.py').read_text(encoding='utf-8')
    for name in [*T.SOCCER_FILES, T.CDL_FILE]:
        assert s.count(f"'{name}'") >= 2, name
