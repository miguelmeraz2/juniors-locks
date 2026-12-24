"""v0.21.29 stress test: the side a card shows before kickoff is the side it is graded on, for every sport.

On Dec 21 a card read KC -10.5 while the saved pick, the one Hit or Miss used, was NE +10.5. This plays thousands of
made-up games (fixed seed) through the real code: model/game_results.py saves and grades them, prediction.js and
results.js draw them. Each game is refreshed three times, with lines that move, appear and vanish, numbers that land
exactly on the line, 50/50 games, missing Kalshi prices and swapped neutral-site games. Then it is given a final score.
The grade is worked out a third way here, from nothing but the text on the card and the score.
"""
import json
import random
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))

import game_results as G  # noqa: E402
import recommend as RC  # noqa: E402

GAMES, REFRESHES = 1200, 3          # per sport
KICK = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
START = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
SLATE = {'nfl': 'NFL', 'nba': 'NBA', 'cfb': 'NCAAF'}
MARK = {'hit': '✓ Hit', 'miss': '✗ Miss', 'push': 'Push'}


def half(x):
    return round(x * 2) / 2


def near(rng, line):
    """A number of ours: often exactly on the line or a hair off it, otherwise anywhere."""
    if line is None or rng.random() < 0.6:
        return round(rng.gauss(0 if line is None else line, 6), rng.choice([1, 2, 4]))
    return line + rng.choice([0, 0, 0.004, -0.004, 0.005, -0.005, 0.006, -0.006, 0.01, -0.01, 0.5, -0.5])


def chance(rng):
    return rng.choice([None, 0.5, 0.505, 0.495, 0.50004, 0.49996]) if rng.random() < 0.35 else round(rng.uniform(0.03, 0.97), 4)


def maybe(rng, x, p=0.8):
    return x if rng.random() < p else None


def ladder(rng, a, h, kw):
    """Kalshi's winner prices and spread rungs for both teams, each now and then missing or without a real price."""
    if kw is None or rng.random() < (0.8 if abs(kw - 0.5) < 0.01 else 0.3):
        return None
    quote = lambda t, p: dict(ticker=t, url='https://kalshi.com/x', ask=min(0.99, round(p + 0.01, 2)), bid=max(0.01, round(p - rng.choice([0.01, 0.01, 0.2]), 2)), fee=0.02)
    spreads = [dict(quote(f'S-{t}{k}', p - 0.03 * k), team=t, strike=k + 0.5) for t, p in ((h, kw), (a, 1 - kw)) for k in range(1, 14)
               if p - 0.03 * k > 0.03 and rng.random() < 0.6]
    return dict(winner={h: quote('W-' + h, kw), a: quote('W-' + a, 1 - kw)}, spreads=spreads)


def make_files(rng, at):
    """One refresh: picks files for GAMES games a sport. Numbers are redrawn every time, so lines move, come and go."""
    gen = G.iso(at)
    nfl_f, nfl_g, nba, cfb = [], [], [], []
    wm, wt, wn = rng.choice([0, 0.1]), rng.choice([0, 0.12]), rng.choice([0, 0.15])
    for i in range(GAMES):
        a, h = f'A{i}', f'H{i}'
        # NFL. The file stores the expected home margin; the line is its negative.
        lm, lt = maybe(rng, half(rng.gauss(0, 6))), maybe(rng, half(rng.gauss(44, 5)))
        mm, mt = near(rng, lm), abs(near(rng, 44.0 if lt is None else lt)) + 1
        hs, as_ = (mt + mm) / 2, (mt - mm) / 2
        mm, mt = hs - as_, hs + as_
        nfl_f.append(dict(away=a, home=h, date='2026-12-27', home_score=hs, away_score=as_, home_win_probability=chance(rng) or 0.5))
        kw = chance(rng)
        nfl_g.append(dict(away=a, home=h, date='2026-12-27', kickoff_utc=G.iso(KICK), line_spread_home=lm, line_total=lt,
                          kalshi_win=None if kw is None else {h: kw, a: round(1 - kw, 4)}, model=dict(home_margin=mm, total=mt),
                          blend=dict(home_margin=mm if lm is None else wm * mm + (1 - wm) * lm, total=mt if lt is None else wt * mt + (1 - wt) * lt),
                          outlook=dict(favourite=rng.choice([a, h]), favourite_win=round(rng.uniform(0.5, 0.95), 4), line_home=lm)))
        # NBA. Kalshi often prices the winner before the spread and total.
        km, kt = maybe(rng, half(rng.gauss(0, 7)), 0.65), maybe(rng, half(rng.gauss(222, 8)), 0.65)
        kw = chance(rng)
        mh = chance(rng) or 0.5
        m = dict(home_margin=near(rng, km), total=near(rng, kt if kt is not None else 222.0), home_win=mh)
        spread = None if km is None else dict(team=h if km > 0 else a, points=abs(km), strike=abs(km))
        nba.append(dict(away=a, home=h, start=G.iso(KICK), model=m, kalshi_home_win=kw, kalshi_spread=spread, kalshi_total=kt,
                        blend_home_win=None if kw is None else round(wn * mh + (1 - wn) * kw, 4)))
        # College football: sportsbook line and Kalshi's line can differ; some opponents have no model at all.
        km, kt, kw = maybe(rng, half(rng.gauss(0, 9))), maybe(rng, half(rng.gauss(50, 6))), chance(rng)
        line = maybe(rng, dict(spread_home=(km or 0) + rng.choice([0, 0, 1, -1.5]), total=(kt or 50) + rng.choice([0, 0, 1])))
        g = dict(away=a, home=h, away_name='Away ' + str(i), home_name='Home ' + str(i), start=G.iso(KICK), line=line, kalshi_home_win=kw, kalshi_total=kt,
                 kalshi_spread=None if km is None else dict(team=h if km > 0 else a, points=abs(km), strike=abs(km)), model=None, team_model=None, outlook=None)
        if line:
            hw = chance(rng) or 0.5
            g.update(team_model=dict(home_margin=near(rng, km), total=near(rng, kt if kt is not None else 50.0), home_win=chance(rng) or 0.5),
                     model=dict(home_margin=near(rng, km if km is not None else line['spread_home']), total=near(rng, kt if kt is not None else line['total']), home_win=hw),
                     outlook=dict(favourite=g['home_name'] if hw >= 0.5 else g['away_name'], favourite_win=max(hw, 1 - hw)))
        cfb.append(g)
    for g in nfl_g:
        g['quotes'] = ladder(rng, g['away'], g['home'], (g['kalshi_win'] or {}).get(g['home']))
    for g in nba + cfb:
        g['quotes'] = ladder(rng, g['away'], g['home'], g['kalshi_home_win'])
    return dict(nfl_results=dict(generated_at=gen, forecasts=nfl_f),
                daily_picks_results=dict(generated_at=gen, games=nfl_g, calibration=dict(nfl_team=dict(weights=dict(margin=wm, total=wt)))),
                nba_picks_results=dict(generated_at=gen, games=nba, model=dict(w=wn)), cfb_picks_results=dict(generated_at=gen, games=cfb))


def slate_game(sport, i, swap=False, final=None):
    sides = [dict(team=dict(abbreviation=f'{c}{i}', displayName=f'{n} {i}')) for c, n in (('A', 'Away'), ('H', 'Home'))]
    for s, pts in zip(sides, final or ('', '')):
        s['score'] = str(pts)
    if swap:
        sides.reverse()
    return dict(id=str(i), state='post' if final else 'pre', date=G.iso(KICK), status='Final', away=sides[0], home=sides[1])


def draw(steps):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed')
    p = subprocess.run([node, str(ROOT / 'tests' / 'stress_shown_vs_graded.js')], input=json.dumps(steps), capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr[-3000:]
    return {r['id']: r for r in json.loads(p.stdout)}


def wanted(rec):
    """The card's text for each market, from the saved record alone."""
    pr = {p['market']: p for p in rec['predictions']}
    out = {k.title(): pr[k]['label'] if k in pr else '—' for k in ('spread', 'total')}
    return dict(out, winner=pr['winner']['pick'] if 'winner' in pr else None)


def shown_sides(card):
    ml = card['Moneyline']
    return dict(Spread=card['Spread'], Total=card['Total'], winner=None if ml == 'Even' else ml.split()[0])


def grade_from_text(shown, i, final):
    """Hit, miss or push from only what the visitor saw and the final score (away, home)."""
    pts = {f'A{i}': final[0], f'H{i}': final[1]}
    result = lambda x: '✓ Hit' if x > 0 else '✗ Miss' if x < 0 else 'Push'
    other = lambda t: next(v for k, v in pts.items() if k != t)
    out = {}
    if shown['winner']:
        out['Moneyline'] = result(pts[shown['winner']] - other(shown['winner']))
    if shown['Spread'] != '—':
        team, line = shown['Spread'].split()
        out['Spread'] = result(pts[team] - other(team) + (0 if line == 'PK' else float(line.replace('−', '-'))))
    if shown['Total'] != '—':
        side, line = shown['Total'].split()
        out['Total'] = result((sum(final) - float(line)) * (1 if side == 'Over' else -1))
    return out


def test_every_card_is_graded_on_the_side_it_shows(tmp_path):
    rng = random.Random(20261222)
    steps, expect, seen = [], {}, Counter()
    shutil.copy(ROOT / 'model' / 'confidence.json', tmp_path)
    for r in range(REFRESHES):
        at = START + timedelta(hours=6 * r)
        files = make_files(rng, at)
        for name, d in files.items():
            (tmp_path / f'{name}.json').write_text(json.dumps(d))
        first = {k: G.grade({f: v for f, v in c.items() if f != 'quotes'}) for c in (G.nfl_snapshots(files['nfl_results'], files['daily_picks_results'])
                                               + G.kalshi_sport_snapshots('nba', files['nba_picks_results'])
                                               + G.kalshi_sport_snapshots('cfb', files['cfb_picks_results'])) for k in [c['key']]}
        old = G.read(tmp_path / G.OUTPUT)
        saved = G.build(tmp_path, offline=True, now=at)
        G.validate(saved, old)
        (tmp_path / G.OUTPUT).write_text(json.dumps(saved))
        recs = {g['key']: g for g in saved['games']}
        results = RC.build(tmp_path, at)             # v0.21.39: Best Pick, Lean or Pass
        RC.validate(results, RC.read(tmp_path / RC.OUTPUT))
        (tmp_path / RC.OUTPUT).write_text(json.dumps(results))
        calls = {g['key']: g for g in results['games']}
        cards = []
        for sport in SLATE:
            for i in range(GAMES):
                key = f'{sport}:2026-12-27:A{i}@H{i}'
                f = files['nfl_results']['forecasts'][i] if sport == 'nfl' else None
                f = f and dict(home_score=f['home_score'], away_score=f['away_score'], home_win_probability=f['home_win_probability'])
                swap = sport == 'cfb' and i % 5 == 0
                # Drawn from the saved record, and as if the record had not been saved yet.
                for kind, rec in (('saved', recs.get(key)), ('unsaved', None)):
                    cid = f'{r}|{kind}|{key}'
                    cards.append(dict(id=cid, sport=SLATE[sport], g=slate_game(sport, i, swap), forecast=f, saved=rec))
                    expect[cid] = recs.get(key) if kind == 'saved' else first.get(key)
        steps.append(dict(results=results, files=dict(nfl=files['daily_picks_results'], nba=files['nba_picks_results'], cfb=files['cfb_picks_results']), cards=cards))
    before = draw(steps)
    wrong, kept = [], {}
    for cid, rec in expect.items():
        card = before[cid]
        if rec is None or 'Moneyline' not in card:
            if (rec is None) != ('Moneyline' not in card):
                wrong.append((cid, 'shown' if rec is None else 'saved', 'only', card))
            continue
        if '|saved|' in cid and cid.startswith(f'{REFRESHES - 1}|'):
            assert card['call'] == {'best': 'Best Pick', 'lean': 'Lean', 'pass': 'Pass'}[calls[rec['key']]['call']], (cid, card)
            seen.update(['call ' + calls[rec['key']]['call']])
        want, got = wanted(rec), shown_sides(card)
        if want != got:
            wrong.append((cid, want, got, rec['pick'], rec['market']))
        m = rec.get('main')
        if m:
            # The bet that leads the card is the saved one, in the range, and is the call that gets graded.
            pr = next(p for p in rec['predictions'] if p['market'] == m['market'])
            assert G.MIN_PRICE <= m['ask'] <= G.MAX_PRICE and pr['main'] and pr['pick'] == m['team'] == got['winner'], (cid, m, pr)
            name = ('Home ' if m['side'] == 'home' else 'Away ') + re.search(r'A(\d+)@', cid).group(1)
            if '|saved|' in cid:
                bet = ' to win' if m['line'] is None else ' ' + G.fmt_line(m['line'])
                assert card['main'] in (name + bet, m['team'] + bet), (cid, card, m)
                kept.setdefault(rec['key'], set()).add((m['ticker'], m['ask']))
            seen.update(['main ' + m['market']])
        seen.update([rec['sport'], 'no spread' if got['Spread'] == '—' else 'spread', 'even' if got['winner'] is None else 'winner'])
        seen.update(p['market'] + ' on the line' for p in rec['predictions'] if p.get('lean'))
    assert not wrong, (len(wrong), wrong[:3])
    assert all(len(v) == 1 for v in kept.values())    # the first main pick is the only one

    # The final: Python's grade, the finished card's marks, and a grade from the card's own text all agree.
    cards, finals = [], {}
    for key, rec in recs.items():
        i = int(re.search(r'A(\d+)@', key).group(1))
        mk = rec['market']
        margin = rng.choice([0, rng.randint(-20, 20), int(-(mk['spread_home'] or 0))])
        total = max(abs(margin), rng.choice([rng.randint(20, 80), int(mk['total'] or 44)]))
        home = (total + margin) // 2
        finals[key] = (i, (max(0, home - margin), home))
        rec['final'] = dict(away=finals[key][1][0], home=home)
        G.grade(rec)
        swap = rec['sport'] == 'cfb' and i % 5 == 0
        cards.append(dict(id=key, sport=SLATE[rec['sport']], g=slate_game(rec['sport'], i, swap, finals[key][1]), forecast=None, saved=rec))
    after = draw([dict(files=dict(nfl=None, nba=None, cfb=None), cards=cards)])
    kind = dict(winner='Moneyline', spread='Spread', total='Total')
    for key, rec in recs.items():
        i, final = finals[key]
        shown = shown_sides(before[f'{REFRESHES - 1}|saved|{key}'])
        python = {kind[p['market']]: MARK[p['result']] for p in rec['predictions']}
        page = {k: m for k, _, m in after[key]['rows'] if m != '—'}
        assert grade_from_text(shown, i, final) == python == page, (key, shown, final, python, page)
        seen.update(python.values())
    # Make sure the awkward cases really came up.
    for case in ('nfl', 'nba', 'cfb', 'no spread', 'even', 'spread on the line', 'total on the line', 'main winner', 'main spread', 'call best', 'call lean', 'call pass', *MARK.values()):
        assert seen[case] >= 50, (case, seen)


def test_past_games_are_graded_on_the_saved_side():
    """Every finished game in the record: the page's marks are the ones saved, and the text agrees with the score."""
    # The 90 real games graded by Dec 21, 2026, plus any in this copy's own record.
    recs = G.read(ROOT / 'tests' / 'past_games.json')['games']
    assert len(recs) == 90
    recs += [g for g in (G.read(ROOT / 'model' / G.OUTPUT) or {}).get('games', []) if g.get('final')]
    cards = [dict(id=g['key'], sport=SLATE[g['sport']], forecast=None, saved=g, g=dict(
        id=g['key'], state='post', date=g['kickoff'], status='Final',
        away=dict(score=str(int(g['final']['away'])), team=dict(abbreviation=g['away'], displayName=g['away_name'])),
        home=dict(score=str(int(g['final']['home'])), team=dict(abbreviation=g['home'], displayName=g['home_name'])))) for g in recs]
    after = draw([dict(files=dict(nfl=None, nba=None, cfb=None), cards=cards)])
    for g in recs:
        kind = dict(winner='Moneyline', spread='Spread', total='Total')
        page = {k: m for k, _, m in after[g['key']]['rows'] if m != '—'}
        assert page == {kind[p['market']]: MARK[p['result']] for p in g['predictions']}, g['key']
        again = G.grade(json.loads(json.dumps(g)))   # today's rules give the same sides and grades
        assert [(p['label'], p['result']) for p in again['predictions']] == [(p['label'], p['result']) for p in g['predictions']], g['key']
        for p in g['predictions']:
            assert G.grade_one(p, g['final']['away'], g['final']['home']) == p['result'], g['key']
