"""v0.21.4 CDL tests (synthetic data and a wikitext fixture; no network).

Run from the project directory:  .venv/bin/python tests/test_cdl.py
Checks: (1) Liquipedia wikitext parsing, incl. time zones, TBD and unfinished matches,
(2) CSV import, (3) exact series maths against brute-force enumeration, (4) end-to-end
build beats a coin flip on synthetic data with real mode effects, (5) no look-ahead,
(6) browser module (Node) matches Python, (7) refresh_all validation accepts the output
and rejects a regressed cutoff.
"""
import copy
import itertools
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))
import cdl  # noqa: E402
import cdl_data as D  # noqa: E402
import refresh_all  # noqa: E402

TEAMS = ['OpTic Texas', 'Atlanta FaZe', 'Toronto Ultra', 'LA Thieves', 'New York Subliners', 'Boston Breach',
         'Carolina Royal Ravens', 'Miami Heretics', 'Minnesota ROKKR', 'Vegas Falcons', 'Seattle Surge', 'Los Angeles Guerrillas']

REAL = """
|M1={{Match
    |bestof=5
    |date=2023-12-08 - 12:00 {{Abbr/PST}}
    |opponent1={{TeamOpponent|atl}}
    |opponent2={{TeamOpponent|bos}}
    |map1={{Map|map=Karachi|mode=hp |score1=250|score2=238|winner=1}}
    |map2={{Map|map=Karachi|mode=snd|score1=6|score2=5|winner=1}}
    |map3={{Map|map=Invasion|mode=con|score1=1|score2=3|winner=2}}
    |map4={{Map|map=Terminal|mode=hp |score1=209|score2=250|winner=2}}
    |map5={{Map|map=Invasion|mode=snd|score1=6|score2=3|winner=1}}
}}
|R5M1={{Match
    |date=2025-04-27 - 13:00 {{abbr/MDT}}
    |opponent1={{TeamOpponent|lat}}
    |opponent2={{TeamOpponent|van}}
    |map1={{Map|map=Hacienda|mode=hp |score1=219|score2=250|winner=van}}
    |map2={{Map|map=Dealership|mode=snd|score1=1|score2=6|winner=van}}
    |map3={{Map|map=Vault|mode=con|score1=2|score2=3|winner=van}}
    |map4={{Map|map=Protocol|mode=hp|winner=skip}}
    |map5={{Map|map=Protocol|mode=snd|score1=|score2=|finished=skip}}
}}
|M3={{Match
    |date=2025-04-11 - 13:00 {{abbr/ICT}}
    |opponent1={{TeamOpponent|tx}}
    |opponent2={{TeamOpponent|mia}}
    |map1={{Map|map=Vault|mode=hp |score1=250|score2=152|finished=1}}
    |map2={{Map|map=Hacienda|mode=snd|score1=6|score2=4|finished=1}}
    |map3={{Map|map=Hacienda|mode=con|score1=3|score2=2|finished=1}}
    |map4={{Map|map=Vault|mode=hp|winner=skip}}
    |map5={{Map|map=Vault|mode=snd|winner=skip}}
}}
"""

FIXTURE = """
==Results==
{{Matchlist|id=abc|title=Week 1
|M1={{Match
    |date=January 24, 2025 - 15:00 {{Abbr/EST}}|finished=true|bestof=5
    |opponent1={{TeamOpponent|optic texas|score=3}}
    |opponent2={{TeamOpponent|atlanta faze|score=2}}
    |map1={{Map|map=Skyline|mode=Hardpoint|score1=250|score2=231|finished=true}}
    |map2={{Map|map=Protocol|mode=Search & Destroy|score1=4|score2=6|finished=true}}
    |map3={{Map|map=Vault|mode=Control|score1=3|score2=1|finished=true}}
    |map4={{Map|map=Hacienda|mode=Hardpoint|score1=201|score2=250|finished=true}}
    |map5={{Map|map=Rewind|mode=snd|score1=6|score2=5|winner=1|finished=true}}
}}
|M2={{Match
    |date=January 25, 2025 - 13:30 {{Abbr/PST}}|finished=true
    |opponent1={{TeamOpponent|toronto ultra}}
    |opponent2={{TeamOpponent|la thieves}}
    |map1={{Map|map=Skyline|mode=hp|score1=180|score2=250}}
    |map2={{Map|map=Protocol|mode=SnD|score1=2|score2=6}}
    |map3={{Map|map=Vault|mode=Control|score1=0|score2=3}}
    |map4={{Map|map=|mode=Hardpoint}}
}}
|M3={{Match|date=February 1, 2025 - 12:00 {{Abbr/CST}}
    |opponent1={{TeamOpponent|optic texas}}|opponent2={{TeamOpponent|toronto ultra}}}}
|M4={{Match|date=February 2, 2025 - 12:00 {{Abbr/CST}}
    |opponent1={{TeamOpponent|tbd}}|opponent2={{TeamOpponent|optic texas}}}}
<!-- |M5={{Match|date=February 3, 2025 - 12:00|opponent1={{TeamOpponent|a}}|opponent2={{TeamOpponent|b}}}} -->
}}
"""


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print('ok  ', msg)


def synthetic(seed=3, seasons=(2022, 2023, 2024, 2025, 2026, 2027), per_season=180, partial=40, upcoming=8):
    rng = random.Random(seed)
    strength = {t: rng.gauss(0, 120) for t in TEAMS}
    mode_skill = {t: {m: rng.gauss(0, 90) for m in ('Hardpoint', 'Search & Destroy', 'Control', 'Overload')} for t in TEAMS}
    out, mid = [], 0
    for s in seasons:
        third = 'Overload' if s >= 2026 else 'Control'
        fmt = ['Hardpoint', 'Search & Destroy', third, 'Hardpoint', 'Search & Destroy']
        for t in TEAMS:  # off-season roster churn
            strength[t] = .6 * strength[t] + rng.gauss(0, 80)
        n = partial if s == seasons[-1] else per_season
        start = f'{s - 1}-12-05' if s != seasons[-1] else f'{s - 1}-12-01'
        day0 = D.dt.date.fromisoformat(start)
        for i in range(n + (upcoming if s == seasons[-1] else 0)):
            a, b = rng.sample(TEAMS, 2)
            date = (D.dt.datetime.combine(day0 + D.dt.timedelta(days=i // 3), D.dt.time(17 + i % 3))).isoformat() + 'Z'
            m = dict(match_id=f'syn{mid}', date=date, season=s, event=f'Synthetic {s}', team1=a, team2=b,
                     best_of=5, finished=i < n, series1=0, series2=0, maps=[])
            mid += 1
            if i < n:
                w1 = w2 = 0
                for k, mode in enumerate(fmt):
                    d = strength[a] - strength[b] + mode_skill[a][mode] - mode_skill[b][mode]
                    p = 1 / (1 + 10 ** (-d / 400))
                    win = 1 if rng.random() < p else 2
                    top = {'Hardpoint': 250, 'Search & Destroy': 6, 'Control': 3, 'Overload': 8}[mode]
                    lose = rng.randrange(0, top)
                    m['maps'].append(dict(map_no=k + 1, map=f'Map{k}', mode=mode, score1=top if win == 1 else lose,
                                          score2=lose if win == 1 else top, winner=win))
                    w1 += win == 1; w2 += win == 2
                    if 3 in (w1, w2):
                        break
                m['series1'], m['series2'] = w1, w2
            out.append(m)
    return out


def brute(probs, bo):
    need = (bo + 1) // 2
    # Enumerate all full-length outcome strings; a series that ends early is shared by 2^(unused) strings.
    res2 = {}
    for outcome in itertools.product((1, 2), repeat=bo):
        pr, i, j, used = 1.0, 0, 0, 0
        for k, o in enumerate(outcome):
            if i == need or j == need:
                break
            pr *= probs[k] if o == 1 else 1 - probs[k]; used += 1
            i += o == 1; j += o == 2
        res2[f'{i}-{j}'] = res2.get(f'{i}-{j}', 0) + pr / 2 ** (bo - used)
    return res2


def main():
    # (1) wikitext
    BEFORE = D.dt.datetime(2025, 1, 31, tzinfo=D.dt.timezone.utc)  # fixture's M3 is still in the future
    ms = D.parse_page('Call of Duty League/2025/Major 1/Qualifiers', FIXTURE, now=BEFORE)
    check(len(ms) == 3, f'fixture: 2 finished + 1 upcoming parsed, TBD and commented match skipped (got {len(ms)})')
    a, b, c = ms
    check(a['team1'] == 'OpTic Texas' and a['team2'] == 'Atlanta FaZe' and a['event'] == 'CDL 2025 · Major 1 · Qualifiers', 'team template names are title-cased')
    check(a['date'] == '2025-01-24T20:00:00Z', f'EST converted to UTC ({a["date"]})')
    check(b['date'] == '2025-01-25T21:30:00Z', f'PST converted to UTC ({b["date"]})')
    check([x['mode'] for x in a['maps']] == ['Hardpoint', 'Search & Destroy', 'Control', 'Hardpoint', 'Search & Destroy'], 'mode aliases normalised')
    check((a['series1'], a['series2'], a['best_of']) == (3, 2, 5) and a['maps'][4]['winner'] == 1, 'series score from maps')
    check(len(b['maps']) == 3 and b['series2'] == 3 and b['best_of'] == 5, 'unplayed map 4 ignored; best-of inferred')
    check(not c['finished'] and c['season'] == 2025 and not c['maps'], 'scheduled match kept as upcoming')
    check(D.season_of('2024-12-06') == 2025 and D.season_of('2025-07-01') == 2025 and D.season_of('2025-10-01') == 2026, 'season derived from date')
    aliases = {D.key('atlanta faze'): 'Atlanta FaZe Esports'}
    check(D.parse_page('X', FIXTURE, aliases, now=BEFORE)[0]['team2'] == 'Atlanta FaZe Esports', 'alias file applied')

    # (1b) real Liquipedia layout from 2024-25 pages (excerpt, CC-BY-SA 3.0): no finished flag, team codes,
    # mode=con, winner=skip, winner=<team code>, map finished=1 typo, lower-case {{abbr/..}}, ICT, inherited bestof
    st = {}
    rm = D.parse_page('Call of Duty League/Season 6/Stage 3', REAL, stats=st)
    check(len(rm) == 3 and all(m['finished'] for m in rm), f'real layout: matches without a finished flag count as played once past ({len(rm)})')
    x, y, z = rm
    check((x['team1'], x['team2']) == ('Atlanta FaZe', 'Boston Breach') and (y['team1'], y['team2']) == ('Los Angeles Thieves', 'Vancouver Surge')
          and z['team1'] == 'OpTic Texas', 'Liquipedia team codes mapped to full names')
    check([m['mode'] for m in x['maps']] == ['Hardpoint', 'Search & Destroy', 'Control', 'Hardpoint', 'Search & Destroy'], "mode 'con' read as Control")
    check((y['series1'], y['series2']) == (0, 3) and len(y['maps']) == 3, 'map winner given as a team code')
    check((z['series1'], z['series2']) == (3, 0) and z['best_of'] == 5, 'map finished=1 typo scored from map scores; bestof carried forward')
    check(st['counts'].get('maps not played (skip)') == 4 and 'map dropped: no winner/scores' not in st['counts'], 'skipped maps counted, not reported as errors')
    check(x['date'] == '2023-12-08T20:00:00Z' and y['date'] == '2025-04-27T19:00:00Z' and z['date'] == '2025-04-11T06:00:00Z',
          f'PST, lower-case MDT and ICT converted ({x["date"]}, {y["date"]}, {z["date"]})')
    junk = REAL.replace('2025-04-27', '2099-04-27').replace('map=Vault|mode=hp |score1=250', 'map=|mode=hp |score1=250')
    st2 = {}; jm = D.parse_page('X', junk, stats=st2)
    fut = [m for m in jm if m['date'].startswith('2099')][0]
    check(not fut['finished'] and not fut['maps'] and st2['counts'].get('future match: entered results ignored') == 1,
          'results typed into a future match are ignored')
    check(len(jm[2]['maps']) == 2 and st2['counts'].get('map dropped: no map name (Liquipedia ignores these too)') == 1,
          'maps without a map name are ignored, as on Liquipedia')
    kick = '{{Infobox league\n|name=Call of Duty League 2027: Kickoff Classic\n}}\n' + REAL.replace('2023-12-08 - 12:00 {{Abbr/PST}}', '2026-12-13 13:00 {{abbr/ABT}}')
    k0 = D.parse_page('Call of Duty League/Season 8/Stage 1/Minor 1', kick, now=D.dt.datetime(2026, 12, 13, tzinfo=D.dt.timezone.utc))[0]
    check(k0['event'] == 'CDL 2027: Kickoff Classic' and k0['date'] == '2026-12-13T19:00:00Z' and not k0['finished'] and not k0['maps'],
          f'Kickoff page: infobox name used, Alberta time (ABT, UTC-6) converted, future match upcoming ({k0["event"]}, {k0["date"]})')
    check('<-- no completed matches' not in D.summary({2025: dict(st, pages=1, by_date_season={2025: 3})}), 'parse summary renders')

    # (2) CSV
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / 'maps.csv'
        p.write_text('match_id,date,event,team1,team2,best_of,map_no,map,mode,score1,score2\n'
                     'a,2025-02-01T18:00:00Z,E,Toronto Ultra,LA Thieves,5,1,Skyline,Hardpoint,250,200\n'
                     'a,2025-02-01T18:00:00Z,E,Toronto Ultra,LA Thieves,5,2,Protocol,SnD,6,3\n'
                     'a,2025-02-01T18:00:00Z,E,Toronto Ultra,LA Thieves,5,3,Vault,Control,3,2\n'
                     'b,2025-02-08T18:00:00Z,E,Toronto Ultra,OpTic Texas,5,,,,,\n')
        cm = D.read_csv(p, {})
        check(len(cm) == 2 and cm[0]['series1'] == 3 and cm[0]['finished'] and not cm[1]['finished'], 'CSV import: finished + upcoming rows')

    # (3) series maths
    rng = random.Random(1)
    for bo in (3, 5, 7):
        probs = [rng.random() for _ in range(bo)]
        d = cdl.series_dist(probs, bo); bf = brute(probs, bo)
        check(all(abs(d['scores'][k] - bf[k]) < 1e-12 for k in bf) and abs(sum(d['scores'].values()) - 1) < 1e-12,
              f'Bo{bo} exact distribution matches brute force')
    check(abs(cdl.series_dist([.5] * 5, 5)['p_win'] - .5) < 1e-12, 'even maps give an even series')

    # (4) end-to-end
    data = synthetic()
    res = cdl.build(copy.deepcopy(data), log=lambda *_: None)
    e = res['evaluation']; pooled = e['pooled']
    json.dumps(res, allow_nan=False)
    check(e['test_seasons'] == [2024, 2025, 2026, 2027], f'test seasons {e["test_seasons"]} (2022 burn-in, 2023 first tuning season)')
    check(pooled[e['chosen']]['map_log_loss'] < pooled['Coin flip']['map_log_loss'] - .02, 'production model beats coin flip on map log loss')
    check(pooled['Mode Elo']['map_log_loss'] < pooled['Team Elo']['map_log_loss'], 'mode ratings help when modes truly differ')
    check(e['chosen'] in ('Mode Elo', 'Mode Elo + margin'), f'chosen model: {e["chosen"]}')
    check(len(res['upcoming']) == 8 and all(u['date'] > res['data_through'] for u in res['upcoming']), 'upcoming matches exported after the cutoff')
    check(res['formats']['2027']['5'][2] == 'Overload' and res['formats']['2025']['5'][2] == 'Control', 'per-season mode order learned')
    check(sum(c['n'] for c in e['calibration']) == pooled[e['chosen']]['series'], 'calibration covers every test series')
    for f in e['folds']:
        check(f['season'] not in f[e['chosen']]['tuned_on'] and all(s < f['season'] for s in f[e['chosen']]['tuned_on']),
              f'season {f["season"]} tuned only on earlier seasons {f[e["chosen"]]["tuned_on"]}')

    # (5) no look-ahead: flip every result after a cutoff; earlier predictions must not change.
    params = res['params']; formats = cdl.season_formats(data)
    cut = '2025-03-01'
    altered = copy.deepcopy(data)
    for m in altered:
        if m['date'] >= cut and m['finished']:
            for x in m['maps']:
                x['winner'] = 3 - x['winner']; x['score1'], x['score2'] = x['score2'], x['score1']
            m['series1'], m['series2'] = m['series2'], m['series1']
    _, p1 = cdl.run(data, params, formats); _, p2 = cdl.run(altered, params, formats)
    before = [(x['probs'], x['series']['p_win']) for x in p1 if x['m']['date'] < cut]
    before2 = [(x['probs'], x['series']['p_win']) for x in p2 if x['m']['date'] < cut]
    check(before == before2 and len(before) > 100, f'no look-ahead: {len(before)} earlier forecasts unchanged when later results flip')
    first_after = [x for x in p1 if x['m']['date'] >= cut][0]
    first_after2 = [x for x in p2 if x['m']['date'] >= cut][0]
    check(first_after['probs'] == first_after2['probs'], 'first match after the cutoff is also unchanged (uses only earlier results)')

    # (6) browser parity
    node = shutil.which('node')
    if not node:
        print('skip  Node not found; browser parity not checked')
    else:
        with tempfile.TemporaryDirectory() as td:
            rf = Path(td) / 'r.json'; rf.write_text(json.dumps(res))
            cases = [(u['team1'], u['team2'], u['season'], u['best_of']) for u in res['upcoming']]
            r2 = random.Random(5)
            for _ in range(200):
                t1, t2 = r2.sample(TEAMS + ['Brand New Team'], 2)
                cases.append((t1, t2, r2.choice([2026, 2027, 2028]), r2.choice([3, 5, 7])))
            cf = Path(td) / 'c.json'; cf.write_text(json.dumps(cases))
            js = ("const M=require(process.argv[1]),fs=require('fs');const r=JSON.parse(fs.readFileSync(process.argv[2]));"
                  "const c=JSON.parse(fs.readFileSync(process.argv[3]));"
                  "console.log(JSON.stringify(c.map(([a,b,s,bo])=>M.forecast(r,a,b,s,bo))))")
            out = json.loads(subprocess.check_output([node, '-e', js, str(ROOT / 'cdl_model.js'), str(rf), str(cf)]))
            st = {t: dict(r, modes=dict(r['modes'])) for t, r in res['ratings'].items()}
            fm = {int(s): {int(b): v for b, v in f.items()} for s, f in res['formats'].items()}
            worst = 0.0
            for (t1, t2, s, bo), j in zip(cases, out):
                py = cdl.forecast(st, params, fm, t1, t2, s, bo)
                worst = max([worst, abs(py['p_win'] - j['p_win']), abs(py['p_full'] - j['p_full'])] +
                            [abs(x - y) for x, y in zip(py['map_probs'], j['map_probs'])] +
                            [abs(py['scores'][k] - j['scores'][k]) for k in py['scores']])
                if py['modes'] != j['modes']:
                    raise AssertionError(f'mode order differs for {t1} v {t2} {s} Bo{bo}')
            check(worst < 1e-12, f'Python vs Node parity on {len(cases)} cases (max diff {worst:.1e})')
            for u, j in zip(res['upcoming'], out):
                assert abs(u['python_forecast']['p_win'] - j['p_win']) < 1e-4
            check(True, 'exported upcoming forecasts equal browser recomputation')

    # (7) refresh validation
    info = refresh_all.validate(res, 'cdl-team')
    check(info['data_through'] == res['data_through'], 'refresh_all accepts the CDL result')
    newer = dict(res, data_through='2099-01-01T00:00:00Z')
    try:
        refresh_all.validate(res, 'cdl-team', newer); raise AssertionError('regression not caught')
    except ValueError:
        check(True, 'refresh_all rejects a regressed data cutoff')
    # (8) fetcher against a local mock of the MediaWiki API (pagination, batching, caching, offline)
    import http.server, threading, urllib.parse as up
    # Real Liquipedia layout: 2025 = 'Season 6' (root + subpages); a 'Season 60' decoy must be ignored;
    # the legacy '<year>/' layout is still read.
    titles = (['Call of Duty League/Season 6'] + [f'Call of Duty League/Season 6/Page {i}' for i in range(100)]
              + ['Call of Duty League/Season 60/Decoy'] + [f'Call of Duty League/2025/Page {i}' for i in range(20)])
    calls = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            q = dict(up.parse_qsl(up.urlparse(self.path).query)); calls.append(q)
            assert 'JuniorsLocks/' in self.headers['User-Agent'] and 'cdl-test@mock.invalid' in self.headers['User-Agent']
            if q.get('list') == 'allpages':
                hits = [t for t in titles if t.startswith(q['apprefix'])]
                start = int(q.get('apcontinue', 0)); chunk = hits[start:start + 50]
                body = {'query': {'allpages': [{'title': t} for t in chunk]}}
                if start + 50 < len(hits): body['continue'] = {'apcontinue': str(start + 50), 'continue': '-||'}
            else:
                ts = q['titles'].split('|'); assert len(ts) <= 50
                body = {'query': {'pages': [{'title': t, 'revisions': [{'slots': {'main': {'content': FIXTURE if t.endswith(' 0') else 'no matches'}}}]} for t in ts]}}
            raw = json.dumps(body).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(raw)

    srv = http.server.HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = (D.API, D.MIN_INTERVAL, D.CACHE); D.API = f'http://127.0.0.1:{srv.server_address[1]}/{{wiki}}/api.php'; D.MIN_INTERVAL = 0
    with tempfile.TemporaryDirectory() as td:
        D.CACHE = Path(td)
        import os; os.environ['CDL_CONTACT'] = 'cdl-test@mock.invalid'
        pages = D.fetch([2025], log=lambda *_: None)
        check(len(pages[2025]) == 121 and len(calls) == 3 + 1 + 3, f'fetcher pages through allpages and batches wikitext by 50 ({len(calls)} requests)')
        check(not any('Season 60' in t for t in pages[2025]), "season root 'Season 6' does not pull in 'Season 60'")
        check(D.season_bases(D.sources(), 2022)[0] == 'Call of Duty League/Season 3'
              and D.season_bases(D.sources(), 2027)[0] == 'Call of Duty League/Season 8', 'season year maps to Liquipedia season number')
        warn = []
        mixed = D.fetch([2023, 2025], log=warn.append)
        check(list(mixed) == [2025] and any('WARNING Season 2023' in w for w in warn), 'a past season with no pages warns and is skipped')
        try:
            D.fetch([2021], log=lambda *_: None); raise AssertionError('empty download not caught')
        except ValueError as e:
            check('any season' in str(e), 'no pages for every season is still an error')
        n = len(calls); again = D.fetch([2025], log=lambda *_: None)
        check(len(calls) == n and again == pages, 'past season reuses its cache without requests')
        off = D.fetch([2025, 2026], offline=True, log=lambda *_: None)
        check(list(off) == [2025] and len(calls) == n, 'offline mode makes no requests and skips uncached seasons')
        check(len(D.matches_from_pages(pages, now=BEFORE)) == 3, 'fetched pages parse into matches (duplicates across pages kept once)')
        check(D.parse_page('Call of Duty League/Season 3/Stage 1', FIXTURE)[0]['event'].startswith('CDL 2022 · Stage 1'), 'event label shows the season year')
        for bad in ('you@example.com', 'me@mail.example.org', 'https://example.com/x', 'bash refresh_cdl.command', '', 'a(b)'):
            os.environ['CDL_CONTACT'] = bad
            try:
                if bad: D.contact(); raise AssertionError(f'placeholder contact accepted: {bad}')
            except ValueError:
                pass
        check(D.valid_contact('real.person@gmail.com') and D.valid_contact('https://github.com/someone'), 'placeholder contacts rejected, real ones accepted')
        os.environ['CDL_CONTACT'] = 'cdl-test@mock.invalid'
    D.API, D.MIN_INTERVAL, D.CACHE = old; srv.shutdown()
    print('All CDL tests passed.')


if __name__ == '__main__':
    main()
