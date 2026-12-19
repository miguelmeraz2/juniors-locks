"""v0.21.16 La Liga model tests (synthetic data; no network)."""
import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))
import laliga as L  # noqa: E402
import refresh_all  # noqa: E402
import cloud  # noqa: E402

TEAMS = ['FC Barcelona', 'Real Madrid CF', 'Club Atlético de Madrid', 'Villarreal CF', 'Real Betis Balompié', 'Athletic Club',
         'Real Sociedad de Fútbol', 'Sevilla FC', 'Valencia CF', 'Getafe CF']
TRUE_ATT = dict(zip(TEAMS, [0.55, 0.45, 0.25, 0.15, 0.05, 0.0, -0.05, -0.15, -0.25, -0.4]))
TRUE_DEF = dict(zip(TEAMS, [-0.4, -0.35, -0.3, -0.1, 0.0, -0.05, 0.05, 0.1, 0.15, 0.2]))


def synth(seasons=('2023-24', '2024-25', '2025-26'), seed=7):
    rng = np.random.default_rng(seed)
    games = []
    for s in seasons:
        start = dt.date(int(s[:4]), 8, 15)
        k = 0
        for h in TEAMS:
            for a in TEAMS:
                if h == a:
                    continue
                d = start + dt.timedelta(days=3 * k)
                k += 1
                lh = math.exp(0.25 + 0.2 + TRUE_ATT[h] + TRUE_DEF[a]); la = math.exp(0.25 + TRUE_ATT[a] + TRUE_DEF[h])
                games.append({'date': d.isoformat(), 'home': h, 'away': a, 'hg': int(rng.poisson(lh)), 'ag': int(rng.poisson(la)),
                              'season': s, 'src': 'openfootball'})
    return sorted(games, key=lambda g: g['date'])


def test_score_grid_is_a_distribution_and_rho_zero_is_poisson():
    P = L.score_grid(1.7, 1.1, 0.0)
    assert abs(P.sum() - 1) < 1e-12
    ind = math.exp(-1.7) * math.exp(-1.1)  # P(0-0) for independent Poisson (tail beyond 10 goals is negligible)
    assert abs(P[0, 0] - ind) < 1e-6
    o = L.outcome(L.score_grid(1.7, 1.1, -0.05))
    assert abs(sum(o.values()) - 1) < 1e-12 and o['home'] > o['away']
    # Dixon-Coles with rho < 0 adds 0-0 and 1-1 mass
    assert L.score_grid(1.2, 1.0, -0.1)[1, 1] > L.score_grid(1.2, 1.0, 0.0)[1, 1]


def test_summary_markets_are_consistent():
    s = L.summarise(L.score_grid(3.7, 1.0, 0.0), 3.7, 1.0)
    assert s['home_by']['1'] == pytest.approx(s['home'], abs=1e-4)
    assert s['over']['0.5'] >= s['over']['2.5'] >= s['over']['4.5']
    assert 0 < s['btts'] < 1 and len(s['scores']) == 6
    assert s['scores'][0][1] >= s['scores'][-1][1]


def test_fit_recovers_team_order():
    games = synth(('2022-23', '2023-24', '2024-25', '2025-26'))
    m = L.fit(games, dt.date(2026, 7, 1), L.PARAMS)
    rating = [m.att[m.ix[t]] - m.dfn[m.ix[t]] for t in TEAMS]
    true = [TRUE_ATT[t] - TRUE_DEF[t] for t in TEAMS]
    rank = lambda xs: np.argsort(np.argsort(xs))
    assert np.corrcoef(rank(rating), rank(true))[0, 1] > 0.8  # Spearman: order mostly recovered from noisy scores
    assert 0.05 < m.home < 0.4  # true home term is 0.2
    p = L.outcome(m.grid('FC Barcelona', 'Getafe CF')[0])
    assert p['home'] > 0.6


def test_walk_forward_has_no_lookahead():
    games = synth()
    test_from = dt.date(2025, 8, 1)
    before = {(g['date'], g['home']): p for g, p, *_ in L.walk_forward(games, L.PARAMS, test_from)}
    changed = [dict(g) for g in games]
    cut = '2026-01-01'
    for g in changed:
        if g['date'] >= cut:
            g['hg'], g['ag'] = 9, 0  # rewrite the future
    after = {(g['date'], g['home']): p for g, p, *_ in L.walk_forward(changed, L.PARAMS, test_from)}
    early = [k for k in before if k[0] < L.monday(dt.date.fromisoformat(cut)).isoformat()]
    assert early
    for k in early:
        for o in ('home', 'draw', 'away'):
            assert before[k][o] == pytest.approx(after[k][o], abs=1e-12)


def test_model_beats_base_rates_on_synthetic_data():
    games = synth(('2022-23', '2023-24', '2024-25', '2025-26'))
    sc = L.score_preds(L.walk_forward(games, L.PARAMS, dt.date(2025, 8, 1)))
    assert sc['n'] > 50 and sc['logloss'] < sc['base_logloss']


def test_kalshi_names_map_to_openfootball():
    known = set(TEAMS) | {'RC Deportivo La Coruña', 'Real Racing Club de Santander', 'RCD Espanyol de Barcelona'}
    assert L.canon('Real Sociedad San Sebastian', known) == 'Real Sociedad de Fútbol'
    assert L.canon('Atletico Madrid', known) == 'Club Atlético de Madrid'
    assert L.canon('RC Deportivo De La Coruna', known) == 'RC Deportivo La Coruña'
    assert L.canon('Espanyol Barcelona', known) == 'RCD Espanyol de Barcelona'
    assert L.canon('Barcelona', known) == 'FC Barcelona'
    assert L.short('Real Sociedad de Fútbol') == 'Real Sociedad'
    assert L.kalshi_date('KXLALIGAGAME-26DEC19BARRSO') == '2026-12-19'


def test_market_edge_includes_fee():
    r = L.market_row('Barcelona wins', {'ticker': 'KXLALIGAGAME-26DEC19BARRSO-BAR', 'yes_ask_dollars': '0.8700', 'yes_bid_dollars': '0.8600'}, 0.853)
    assert r['ask'] == 0.87 and r['fee'] == pytest.approx(0.0079, abs=1e-4)
    assert r['edge'] == pytest.approx(0.853 - 0.87 - r['fee'], abs=1e-4)
    assert L.market_row('x', {'ticker': 'T-A-B', 'yes_ask_dollars': '0.0000'}, 0.5).get('edge') is None


def _event(tk, occurrence, asks):
    return {'event_ticker': tk, 'title': 'Barcelona vs Real Sociedad',
            'markets': [{'ticker': f'{tk}-{side}', 'yes_ask_dollars': str(a), 'yes_bid_dollars': str(a - 0.01),
                         'occurrence_datetime': occurrence} for side, a in asks.items()]}


def test_upcoming_prices_and_hides_edges_once_started(monkeypatch):
    games = synth()
    m = L.fit(games, dt.date(2026, 7, 1), L.PARAMS)
    ev = _event('KXLALIGAGAME-26DEC19BARRSO', '2026-12-19T23:00:00Z', {'BAR': 0.50, 'RSO': 0.30, 'TIE': 0.25})
    monkeypatch.setattr(L, 'kalshi', lambda path, **q: {'events': [ev]} if path == '/events' else {'markets': []})
    codes = {'BAR': 'FC Barcelona', 'RSO': 'Real Sociedad de Fútbol'}
    monkeypatch.setattr(L, 'NOW', dt.datetime(2026, 12, 19, 12, tzinfo=dt.timezone.utc))
    up = L.upcoming(m, [], codes, set(TEAMS), dt.date(2026, 12, 19), offline=False, errors=[])
    assert len(up) == 1 and up[0]['kickoff'] == '2026-12-19T20:00:00Z' and not up[0]['started']
    labels = {r['label']: r for r in up[0]['markets']}
    assert set(labels) == {'Barcelona wins', 'Real Sociedad wins', 'Draw'}
    assert labels['Barcelona wins']['model'] == pytest.approx(up[0]['model']['home'], abs=1e-4)
    assert up[0]['best'] and up[0]['best']['label'] == 'Barcelona wins'  # strong favourite priced at 50¢
    monkeypatch.setattr(L, 'NOW', dt.datetime(2026, 12, 19, 21, tzinfo=dt.timezone.utc))
    up = L.upcoming(m, [], codes, set(TEAMS), dt.date(2026, 12, 19), offline=False, errors=[])
    assert up[0]['started'] and up[0]['best'] is None and all('edge' not in r for r in up[0]['markets'])


def _fake_openfootball(tmp, season, games, fixtures=()):
    ms = [{'round': 'Matchday 1', 'date': g['date'], 'team1': g['home'], 'team2': g['away'], 'score': {'ft': [g['hg'], g['ag']]}} for g in games]
    ms += [{'round': 'Matchday 30', 'date': f['date'], 'team1': f['home'], 'team2': f['away']} for f in fixtures]
    (tmp / f'openfootball_{season}.json').write_text(json.dumps({'matches': ms}))


def test_build_offline_and_refresh_validation(tmp_path, monkeypatch):
    games = synth(('2023-24', '2024-25', '2025-26', '2026-27'))
    monkeypatch.setattr(L, 'CACHE', tmp_path)
    today = dt.date(2027, 3, 1)
    for s in ('2023-24', '2024-25', '2025-26', '2026-27'):
        gs = [g for g in games if g['season'] == s and g['date'] <= today.isoformat()]
        fx = [{'date': '2027-03-05', 'home': 'Getafe CF', 'away': 'FC Barcelona'}] if s == '2026-27' else []
        _fake_openfootball(tmp_path, s, gs, fx)
    # One Kalshi-only score this season, already cached
    (tmp_path / 'kalshi_scores.json').write_text(json.dumps({'KXLALIGASCORE-27FEB28VCFBAR': {
        'date': '2027-02-28', 'home': 'Valencia CF', 'away': 'FC Barcelona', 'hg': 0, 'ag': 3, 'code': 'VCFBAR'}}))
    d = L.build(today, offline=True)
    assert d['src_counts']['kalshi'] == 1 and '2027-02-28' <= d['latest_completed_game'] <= today.isoformat()
    assert any(r['src'] == 'kalshi' and r['away'] == 'FC Barcelona' for r in d['results'])
    assert [u['home'] for u in d['upcoming']] == ['Getafe CF'] and d['upcoming'][0]['markets'] == []
    assert len(d['teams']) == len(TEAMS) and d['teams'][0]['rank'] == 1
    assert all(r['pre'] for r in d['results'][:20])
    json.dumps(d, allow_nan=False)  # the page and refresh_all both refuse NaN
    info = refresh_all.validate(d, 'laliga-team')
    assert info['games'] == d['games']
    old = dict(d, latest_completed_game='2027-03-15')
    with pytest.raises(ValueError):
        refresh_all.validate(d, 'laliga-team', old)


def test_refresh_job_is_registered_and_runs_in_quick_mode():
    assert refresh_all.JOBS['laliga-team'] == ('laliga.py', 'laliga_results.json')
    assert 'laliga-team' in cloud.jobs()
    assert 'laliga-team' in cloud.plan('quick')
    assert (ROOT / 'refresh_laliga.command').exists()


def test_page_reads_the_results_file():
    js = (ROOT / 'laliga.js').read_text(encoding='utf-8')
    assert 'model/laliga_results.json' in js
    html = (ROOT / 'laliga.html').read_text(encoding='utf-8')
    for view in ('matches', 'ratings', 'results', 'validation'):
        assert f'id="{view}"' in html and f'data-view="{view}"' in html
