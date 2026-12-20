"""v0.21.16 soccer goals model (La Liga, v0.21.17 also the Premier League).

Data (all free, no key):
  * openfootball/football.json on GitHub: full results for past seasons and the current
    season's fixture list (its current-season scores are often weeks behind).
  * Kalshi: settled "Correct Score" markets give the final score of every match Kalshi listed
    this season; open game, spread, total and BTTS markets give prices.
football-data.co.uk is the usual source but the cloud runner can't reach it, so it isn't used.

Model: each team has an attack and a defence rating (log goals), plus a home-field term.
Goals are Poisson (a Dixon-Coles low-score correction is available; the sweep found it
didn't help, so rho is 0). Older matches count less
(exponential decay with a half-life in days), and ratings are shrunk toward a prior
(league average, or a weaker prior for promoted teams). The settings are chosen by a
walk-forward test that refits every week and only uses matches played before that week.

Writes model/<league>_results.json. Run: python model/laliga.py or python model/epl.py
(both call this file with --league; --offline reuses caches)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import pathlib
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent
OPENFOOTBALL = 'https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{code}.json'
# v0.21.17: one engine, one entry per league. Kalshi series share a prefix: <prefix>GAME, SCORE, SPREAD, TOTAL, BTTS.
LEAGUES = {
    'laliga': {'name': 'La Liga', 'code': 'es.1', 'kalshi': 'KXLALIGA',
               'base_rates': {'home': 0.45, 'draw': 0.26, 'away': 0.29}},
    'epl': {'name': 'Premier League', 'code': 'en.1', 'kalshi': 'KXEPL',
            'base_rates': {'home': 0.45, 'draw': 0.24, 'away': 0.31}},
}
LEAGUE = OUT = CACHE = CODE = SERIES = NAME = None
BASE_RATES = {}


def configure(league: str):
    """Point the module at one league (output file, cache folder, sources)."""
    global LEAGUE, OUT, CACHE, CODE, SERIES, NAME, BASE_RATES
    c = LEAGUES[league]
    LEAGUE, NAME, CODE, SERIES = league, c['name'], c['code'], c['kalshi']
    OUT = ROOT / f'{league}_results.json'
    CACHE = ROOT / 'cache' / league
    BASE_RATES = dict(c['base_rates'])


configure('laliga')
KALSHI = 'https://api.elections.kalshi.com/trade-api/v2'
UA = 'JuniorsLocks/0.21 (personal research site)'
PAST_SEASONS = 3
# Chosen by the walk-forward sweep (see evaluation.sweep in the output). Kept fixed so a
# refresh can't quietly change the model. Every run re-scores the candidates and shows them on the page.
PARAMS = {'half_life': 365, 'ridge': 4.0, 'rho': 0.0, 'promoted_att': -0.15, 'promoted_def': 0.15}
SWEEP = [
    {'half_life': 180, 'ridge': 4.0, 'rho': -0.05, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 270, 'ridge': 4.0, 'rho': -0.05, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 365, 'ridge': 4.0, 'rho': -0.05, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 540, 'ridge': 4.0, 'rho': -0.05, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 365, 'ridge': 4.0, 'rho': -0.05, 'promoted_att': 0.0, 'promoted_def': 0.0},
    {'half_life': 365, 'ridge': 4.0, 'rho': 0.0, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 365, 'ridge': 4.0, 'rho': -0.10, 'promoted_att': -0.15, 'promoted_def': 0.15},
    {'half_life': 365, 'ridge': 8.0, 'rho': -0.05, 'promoted_att': -0.15, 'promoted_def': 0.15},
]
TAKER_RATE = 0.07
MAX_GOALS = 10

# Kalshi spells clubs differently from openfootball. Unknown names fall back to a fuzzy match.
ALIASES = {
    'Athletic Bilbao': 'Athletic Club', 'Bilbao': 'Athletic Club',
    'Atletico Madrid': 'Club Atlético de Madrid', 'Atletico': 'Club Atlético de Madrid',
    'Deportivo Alaves': 'Deportivo Alavés', 'Alaves': 'Deportivo Alavés',
    'Espanyol Barcelona': 'RCD Espanyol de Barcelona', 'Espanyol': 'RCD Espanyol de Barcelona',
    'Barcelona': 'FC Barcelona', 'Malaga CF': 'Málaga CF', 'Malaga': 'Málaga CF',
    'RC Deportivo De La Coruna': 'RC Deportivo La Coruña', 'Deportivo De La Coruna': 'RC Deportivo La Coruña',
    'Racing Santander': 'Real Racing Club de Santander', 'Rayo Vallecano': 'Rayo Vallecano de Madrid',
    'Vallecano': 'Rayo Vallecano de Madrid', 'Real Betis Seville': 'Real Betis Balompié', 'Real Betis': 'Real Betis Balompié',
    'Real Madrid': 'Real Madrid CF', 'Real Sociedad San Sebastian': 'Real Sociedad de Fútbol',
    'Real Sociedad': 'Real Sociedad de Fútbol', 'Celta Vigo': 'RC Celta de Vigo', 'Levante UD': 'Levante UD',
    'Osasuna': 'CA Osasuna', 'Getafe': 'Getafe CF', 'Elche': 'Elche CF', 'Sevilla': 'Sevilla FC',
    'Valencia': 'Valencia CF', 'Villarreal': 'Villarreal CF', 'Girona': 'Girona FC', 'Mallorca': 'RCD Mallorca',
    'Real Valladolid': 'Real Valladolid CF', 'Las Palmas': 'UD Las Palmas', 'Leganes': 'CD Leganés',
    'Real Oviedo': 'Real Oviedo', 'Cadiz': 'Cádiz CF', 'Almeria': 'UD Almería', 'Granada': 'Granada CF',
    # Premier League (v0.21.17)
    'Wolves': 'Wolverhampton Wanderers FC', 'Spurs': 'Tottenham Hotspur FC', 'Man City': 'Manchester City FC',
    'Man United': 'Manchester United FC', 'Man Utd': 'Manchester United FC', "Nott'm Forest": 'Nottingham Forest FC',
    'Brighton': 'Brighton & Hove Albion FC', 'West Ham': 'West Ham United FC', 'Sheffield United': 'Sheffield United FC',
}
SHORT = {
    'Athletic Club': 'Athletic', 'Club Atlético de Madrid': 'Atlético', 'Deportivo Alavés': 'Alavés',
    'RCD Espanyol de Barcelona': 'Espanyol', 'FC Barcelona': 'Barcelona', 'Málaga CF': 'Málaga',
    'RC Deportivo La Coruña': 'Deportivo', 'Real Racing Club de Santander': 'Racing', 'Rayo Vallecano de Madrid': 'Rayo',
    'Real Betis Balompié': 'Betis', 'Real Madrid CF': 'Real Madrid', 'Real Sociedad de Fútbol': 'Real Sociedad',
    'RC Celta de Vigo': 'Celta', 'Levante UD': 'Levante', 'CA Osasuna': 'Osasuna', 'Getafe CF': 'Getafe',
    'Elche CF': 'Elche', 'Sevilla FC': 'Sevilla', 'Valencia CF': 'Valencia', 'Villarreal CF': 'Villarreal',
    'Girona FC': 'Girona', 'RCD Mallorca': 'Mallorca', 'Real Valladolid CF': 'Valladolid', 'UD Las Palmas': 'Las Palmas',
    'CD Leganés': 'Leganés', 'Real Oviedo': 'Oviedo', 'Cádiz CF': 'Cádiz', 'UD Almería': 'Almería', 'Granada CF': 'Granada',
    'Brighton & Hove Albion FC': 'Brighton', 'Manchester City FC': 'Man City', 'Manchester United FC': 'Man United',
    'Nottingham Forest FC': 'Forest', 'Tottenham Hotspur FC': 'Tottenham', 'Wolverhampton Wanderers FC': 'Wolves',
    'West Ham United FC': 'West Ham', 'Newcastle United FC': 'Newcastle', 'Leeds United FC': 'Leeds',
    'Aston Villa FC': 'Aston Villa', 'AFC Bournemouth': 'Bournemouth', 'Crystal Palace FC': 'Crystal Palace',
    'Ipswich Town FC': 'Ipswich', 'Hull City AFC': 'Hull City', 'Coventry City FC': 'Coventry', 'Sunderland AFC': 'Sunderland',
    'Leicester City FC': 'Leicester', 'Sheffield United FC': 'Sheffield Utd', 'Luton Town FC': 'Luton',
}
MONTHS = {m: i for i, m in enumerate(['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'], 1)}
STOP = {'fc', 'afc', 'cf', 'cd', 'ud', 'rc', 'rcd', 'ca', 'sd', 'club', 'de', 'del', 'la', 'balompie', 'futbol', 'sad', 'and'}


# ---------------------------------------------------------------- helpers
def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def season_of(day: dt.date) -> str:
    y = day.year if day.month >= 7 else day.year - 1
    return f'{y}-{(y + 1) % 100:02d}'


def season_start(season: str) -> dt.date:
    return dt.date(int(season[:4]), 7, 1)


def fold(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c)).lower()


def tokens(s: str) -> set[str]:
    return {t for t in re.split(r'[^a-z0-9]+', fold(s)) if t and t not in STOP}


def canon(name: str, known: set[str]) -> str:
    """Map a Kalshi team name onto an openfootball name."""
    name = name.strip()
    if name in known:
        return name
    if name in ALIASES:
        return ALIASES[name]
    t = tokens(name)
    scored = []
    for k in known:
        kt = tokens(k)
        if not t or not kt:
            continue
        # How much of the Kalshi name is in the openfootball name ("Brighton" in "Brighton & Hove Albion FC"),
        # then overall overlap to break ties ("Manchester United" beats "Manchester City").
        scored.append((len(t & kt) / len(t), len(t & kt) / len(t | kt), k))
    scored.sort(reverse=True)
    if not scored or scored[0][0] < 0.5:
        return name
    if len(scored) > 1 and scored[1][:2] == scored[0][:2]:
        return name  # ambiguous ("Manchester" alone)
    return scored[0][2]


def short(name: str) -> str:
    return SHORT.get(name, re.sub(r'^(FC|AFC|CF|RC|RCD|CD|UD|CA|SD)\s+|\s+(FC|AFC|CF|CD|UD)$', '', name))


def http_json(url: str, tries: int = 5, pause: float = 2.0):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                raise
            if e.code == 429:  # Kalshi says how long until its rate-limit window resets
                try:
                    wait = float(e.headers.get('x-ratelimit-reset') or 3)
                except (TypeError, ValueError):
                    wait = 3.0
                time.sleep(min(max(wait, 1.0), 30) + 2 * (i + 1))  # ~50 s over 6 tries covers a full window
            else:
                time.sleep(pause * (i + 1))
        except Exception as e:  # network hiccup
            last = e
            time.sleep(pause * (i + 1))
    raise RuntimeError(f'{url}: {last}')


def kalshi(path: str, **params):
    time.sleep(1.0)  # Kalshi's public API rate-limits bursts (about one request a second is safe)
    return http_json(f'{KALSHI}{path}?{urllib.parse.urlencode(params)}', tries=6)


def fee(price: float) -> float:
    """Kalshi taker fee per contract (100-contract order), as in kalshi.fee_per_contract."""
    if not 0 < price < 1:
        return 0.0
    return math.ceil(round(TAKER_RATE * 100 * price * (1 - price) * 100, 6)) / 100 / 100


# ---------------------------------------------------------------- data
def load_openfootball(season: str, offline: bool, refresh: bool) -> list[dict]:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f'openfootball_{season}.json'
    if not offline and (refresh or not p.exists()):
        try:
            d = http_json(OPENFOOTBALL.format(season=season, code=CODE), tries=3)
            p.write_text(json.dumps(d, ensure_ascii=False))
        except Exception as e:
            if not p.exists():
                raise RuntimeError(f'openfootball {season} unavailable: {e}')
    if not p.exists():
        raise RuntimeError(f'openfootball {season} not cached; run without --offline')
    return json.loads(p.read_text())['matches']


def kalshi_date(ticker: str) -> str:
    code = ticker.split('-')[1]
    return f'20{code[:2]}-{MONTHS[code[2:5]]:02d}-{code[5:7]}'


def kalshi_scores(offline: bool, errors: list, covered_through: str = '', max_lookups: int = 120) -> dict:
    """Final scores from settled Kalshi correct-score events, cached by event ticker.

    Older events come back without their markets, so each is looked up once more on the
    markets and historical-markets endpoints; scores found are cached for good."""
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / 'kalshi_scores.json'
    cache = json.loads(p.read_text()) if p.exists() else {}
    pm = CACHE / 'kalshi_score_misses.json'  # events looked up with no score: retried once a day
    misses = json.loads(pm.read_text()) if pm.exists() else {}
    today = dt.date.today().isoformat()
    if offline:
        return cache
    events, cursor = [], ''
    try:
        while True:
            q = {'series_ticker': SERIES + 'SCORE', 'status': 'settled', 'with_nested_markets': 'true', 'limit': 100}
            if cursor:
                q['cursor'] = cursor
            d = kalshi('/events', **q)
            events += d.get('events', [])
            cursor = d.get('cursor')
            if not cursor or not d.get('events'):
                break
    except Exception as e:
        errors.append(f'Kalshi settled scores: {e}')
    lookups = 0
    for e in events:
        tk = e['event_ticker']
        if tk in cache:
            continue
        title = re.sub(r':\s*Correct Score\s*$', '', e.get('title', ''))
        if ' vs ' not in title:
            continue
        home, away = title.split(' vs ', 1)
        markets = e.get('markets') or []
        if kalshi_date(tk) <= covered_through:
            continue  # openfootball already has this score
        if not any(m.get('result') == 'yes' for m in markets) and lookups < max_lookups and misses.get(tk) != today:
            for path in ('/markets', '/historical/markets'):
                lookups += 1
                try:
                    markets = kalshi(path, event_ticker=tk, limit=100).get('markets') or []
                except Exception:
                    markets = []
                if any(m.get('result') == 'yes' for m in markets):
                    break
        yes = [m for m in markets if m.get('result') == 'yes']
        cs = (yes[0].get('custom_strike') or {}) if yes else {}
        if cs.get('home_score') is None or cs.get('away_score') is None:
            misses[tk] = today
            continue
        cache[tk] = {'date': kalshi_date(tk), 'home': home.strip(), 'away': away.strip(),
                     'hg': int(cs['home_score']), 'ag': int(cs['away_score']),
                     'code': tk.split('-')[1][7:], 'result_text': yes[0].get('expiration_value')}
    p.write_text(json.dumps(cache, indent=0, ensure_ascii=False))
    pm.write_text(json.dumps({k: v for k, v in misses.items() if k not in cache}))
    missing = sum(1 for e in events if e['event_ticker'] not in cache and kalshi_date(e['event_ticker']) > covered_through)
    if missing:
        errors.append(f'{missing} settled Kalshi matches have no final score on Kalshi yet (rate limit, postponement or an unusual result); each is retried once a day')
    return cache


def build_games(today: dt.date, offline: bool, errors: list):
    current = season_of(today)
    y = int(current[:4])
    seasons = [f'{y - k}-{(y - k + 1) % 100:02d}' for k in range(PAST_SEASONS, -1, -1)]
    games, fixtures = {}, []
    for s in seasons:
        try:
            ms = load_openfootball(s, offline, refresh=(s == current))
        except Exception as e:
            errors.append(str(e))
            continue
        for m in ms:
            sc = m.get('score')
            if isinstance(sc, dict) and sc.get('ft'):
                games[(m['date'], m['team1'], m['team2'])] = {
                    'date': m['date'], 'home': m['team1'], 'away': m['team2'],
                    'hg': int(sc['ft'][0]), 'ag': int(sc['ft'][1]), 'season': s, 'src': 'openfootball'}
            elif s == current:
                fixtures.append({'date': m['date'], 'home': m['team1'], 'away': m['team2'], 'round': m.get('round')})
    known = {g['home'] for g in games.values()} | {f['home'] for f in fixtures}
    covered = max((g['date'] for g in games.values() if g['season'] == current), default='')
    ks = kalshi_scores(offline, errors, covered)
    codes = {}
    for tk, r in ks.items():
        h, a = canon(r['home'], known), canon(r['away'], known)
        code = r.get('code') or ''
        if len(code) == 6:
            codes.setdefault(code[:3], h)
            codes.setdefault(code[3:], a)
        if r['date'] < season_start(current).isoformat():
            continue
        # Same match already in openfootball (dates can differ by a day across time zones)?
        dup = None
        for off in (0, -1, 1):
            d2 = (dt.date.fromisoformat(r['date']) + dt.timedelta(days=off)).isoformat()
            if (d2, h, a) in games:
                dup = (d2, h, a)
                break
        if dup:
            g = games[dup]
            if (g['hg'], g['ag']) != (r['hg'], r['ag']):
                errors.append(f"Score mismatch {short(h)}-{short(a)} {r['date']}: openfootball {g['hg']}-{g['ag']}, Kalshi {r['hg']}-{r['ag']}")
            continue
        games[(r['date'], h, a)] = {'date': r['date'], 'home': h, 'away': a, 'hg': r['hg'], 'ag': r['ag'],
                                    'season': current, 'src': 'kalshi'}
    out = sorted((g for g in games.values() if g['date'] <= today.isoformat()), key=lambda g: (g['date'], g['home']))
    played = {(g['home'], g['away']) for g in out if g['season'] == current}
    fixtures = [f for f in fixtures if (f['home'], f['away']) not in played]
    return out, fixtures, codes, known, current


# ---------------------------------------------------------------- model
class Model:
    def __init__(self, teams, att, dfn, mu, home, rho):
        self.teams, self.att, self.dfn, self.mu, self.home, self.rho = teams, att, dfn, mu, home, rho
        self.ix = {t: i for i, t in enumerate(teams)}
        self.prior = {}

    def rates(self, home: str, away: str):
        pa, pd = self.prior.get('promoted', (-0.15, 0.15))
        ah = self.att[self.ix[home]] if home in self.ix else pa
        dh = self.dfn[self.ix[home]] if home in self.ix else pd
        aa = self.att[self.ix[away]] if away in self.ix else pa
        da = self.dfn[self.ix[away]] if away in self.ix else pd
        return math.exp(self.mu + self.home + ah + da), math.exp(self.mu + aa + dh)

    def grid(self, home: str, away: str):
        lh, la = self.rates(home, away)
        return score_grid(lh, la, self.rho), lh, la


def score_grid(lh: float, la: float, rho: float) -> np.ndarray:
    k = np.arange(MAX_GOALS + 1)
    fact = np.array([math.factorial(int(i)) for i in k], dtype=float)
    ph = np.exp(-lh) * lh ** k / fact
    pa = np.exp(-la) * la ** k / fact
    P = np.outer(ph, pa)
    P[0, 0] *= 1 - lh * la * rho
    P[0, 1] *= 1 + lh * rho
    P[1, 0] *= 1 + la * rho
    P[1, 1] *= 1 - rho
    P = np.clip(P, 0, None)
    return P / P.sum()


def outcome(P: np.ndarray) -> dict:
    return {'home': float(np.tril(P, -1).sum()), 'draw': float(np.trace(P)), 'away': float(np.triu(P, 1).sum())}


def fit(games: list[dict], asof: dt.date, p: dict, start=None, iters: int = 40) -> Model:
    teams = sorted({g['home'] for g in games} | {g['away'] for g in games})
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    hi = np.array([ix[g['home']] for g in games])
    ai = np.array([ix[g['away']] for g in games])
    hg = np.array([g['hg'] for g in games], dtype=float)
    ag = np.array([g['ag'] for g in games], dtype=float)
    age = np.array([(asof - dt.date.fromisoformat(g['date'])).days for g in games], dtype=float)
    w = 0.5 ** (age / p['half_life'])
    # Promoted prior: teams whose first match in the data comes well after the data starts.
    first = {}
    for g in games:
        for t in (g['home'], g['away']):
            first.setdefault(t, g['date'])
    data_start = dt.date.fromisoformat(games[0]['date'])
    pa = np.zeros(n)
    pd = np.zeros(n)
    for t, d0 in first.items():
        if (dt.date.fromisoformat(d0) - data_start).days > 60:
            pa[ix[t]], pd[ix[t]] = p['promoted_att'], p['promoted_def']
    if start is not None:
        att = np.array([start.att[start.ix[t]] if t in start.ix else pa[ix[t]] for t in teams])
        dfn = np.array([start.dfn[start.ix[t]] if t in start.ix else pd[ix[t]] for t in teams])
        mu, h = start.mu, start.home
    else:
        att, dfn, mu, h = pa.copy(), pd.copy(), math.log(1.3), 0.25
    r = p['ridge']
    for _ in range(iters):
        lh = np.exp(mu + h + att[hi] + dfn[ai]); la = np.exp(mu + att[ai] + dfn[hi])
        mu += (w * (hg - lh + ag - la)).sum() / (w * (lh + la)).sum()
        lh = np.exp(mu + h + att[hi] + dfn[ai])
        h += (w * (hg - lh)).sum() / (w * lh).sum()
        lh = np.exp(mu + h + att[hi] + dfn[ai]); la = np.exp(mu + att[ai] + dfn[hi])
        G = np.bincount(hi, w * (hg - lh), n) + np.bincount(ai, w * (ag - la), n) - r * (att - pa)
        H = np.bincount(hi, w * lh, n) + np.bincount(ai, w * la, n) + r
        att = att + G / H
        lh = np.exp(mu + h + att[hi] + dfn[ai]); la = np.exp(mu + att[ai] + dfn[hi])
        G = np.bincount(ai, w * (hg - lh), n) + np.bincount(hi, w * (ag - la), n) - r * (dfn - pd)
        H = np.bincount(ai, w * lh, n) + np.bincount(hi, w * la, n) + r
        dfn = dfn + G / H
    m = Model(teams, att, dfn, float(mu), float(h), p['rho'])
    m.prior['promoted'] = (p['promoted_att'], p['promoted_def'])
    return m


def monday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def walk_forward(games: list[dict], p: dict, test_from: dt.date):
    """Refit every Monday on matches before it; forecast that week's matches. No look-ahead."""
    preds = []
    weeks = sorted({monday(dt.date.fromisoformat(g['date'])) for g in games if g['date'] >= test_from.isoformat()})
    prev = None
    for wk in weeks:
        train = [g for g in games if g['date'] < wk.isoformat()]
        if len(train) < 200:
            continue
        m = fit(train, wk, p, start=prev, iters=40 if prev is None else 12)
        prev = m
        end = (wk + dt.timedelta(days=7)).isoformat()
        for g in games:
            if wk.isoformat() <= g['date'] < end:
                P, lh, la = m.grid(g['home'], g['away'])
                preds.append((g, outcome(P), lh, la))
    return preds


def score_preds(preds) -> dict:
    n = len(preds)
    if not n:
        return {'n': 0}
    ll = br = base = acc = 0.0
    calib = [[0, 0.0, 0] for _ in range(10)]
    draws_pred = 0.0
    for g, p, _, _ in preds:
        o = 'home' if g['hg'] > g['ag'] else 'draw' if g['hg'] == g['ag'] else 'away'
        ll -= math.log(max(p[o], 1e-9))
        base -= math.log(BASE_RATES[o])
        br += sum((p[k] - (k == o)) ** 2 for k in p)
        acc += max(p, key=p.get) == o
        draws_pred += p['draw']
        for k in p:
            b = min(int(p[k] * 10), 9)
            calib[b][0] += 1; calib[b][1] += p[k]; calib[b][2] += (k == o)
    draws = sum(g['hg'] == g['ag'] for g, *_ in preds)
    return {'n': n, 'logloss': round(ll / n, 4), 'brier': round(br / n, 4), 'accuracy': round(acc / n, 4),
            'base_logloss': round(base / n, 4), 'draw_rate': round(draws / n, 4), 'draw_pred': round(draws_pred / n, 4),
            'calibration': [{'bin': f'{i * 10}-{i * 10 + 10}%', 'n': c[0], 'predicted': round(c[1] / c[0], 4), 'actual': round(c[2] / c[0], 4)}
                            for i, c in enumerate(calib) if c[0]]}


def summarise(P: np.ndarray, lh: float, la: float) -> dict:
    o = outcome(P)
    idx = np.dstack(np.unravel_index(np.argsort(-P, axis=None)[:6], P.shape))[0]
    tot = np.add.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1))
    diff = np.subtract.outer(np.arange(MAX_GOALS + 1), np.arange(MAX_GOALS + 1))
    return {**{k: round(v, 4) for k, v in o.items()},
            'xg_home': round(lh, 2), 'xg_away': round(la, 2),
            'scores': [[f'{i}-{j}', round(float(P[i, j]), 4)] for i, j in idx],
            'over': {str(k + 0.5): round(float(P[tot > k].sum()), 4) for k in range(0, 7)},
            'home_by': {str(k): round(float(P[diff >= k].sum()), 4) for k in range(1, 6)},
            'away_by': {str(k): round(float(P[-diff >= k].sum()), 4) for k in range(1, 6)},
            'btts': round(float(P[1:, 1:].sum()), 4)}


# ---------------------------------------------------------------- Kalshi prices
def _price(m: dict, key: str):
    v = m.get(key + '_dollars')
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if 0 < v < 1 else None


def market_row(label: str, m: dict, model_p: float) -> dict:
    ask, bid = _price(m, 'yes_ask'), _price(m, 'yes_bid')
    row = {'label': label, 'ticker': m['ticker'], 'model': round(model_p, 4), 'ask': ask, 'bid': bid,
           'url': f"https://kalshi.com/markets/{m['ticker'].split('-')[0].lower()}"}
    if ask:
        row['fee'] = round(fee(ask), 4)
        row['edge'] = round(model_p - ask - row['fee'], 4)
    return row


def market_order(r: dict):
    """Win/draw first, then margins, totals and both-teams-score, each by line."""
    lab = r['label']
    num = float((re.findall(r'(\d+(?:\.\d+)?)', lab) or ['0'])[0])
    if 'rank' in r:
        return (0, r['rank'], 0)
    if ' wins by ' in lab:
        return (1, 0, num)
    if lab.startswith('Over '):
        return (2, 0, num)
    return (3, 0, num)


def match_markets(event_code: str, date_code: str, s: dict, home_code: str, away_code: str, hname: str, aname: str, game_ev: dict | None, deep: bool, errors: list):
    rows = []
    if game_ev:
        for m in game_ev.get('markets') or []:
            side = m['ticker'].rsplit('-', 1)[1]
            if side == home_code:
                rows.append({**market_row(f'{hname} wins', m, s['home']), 'rank': 0})
            elif side == away_code:
                rows.append({**market_row(f'{aname} wins', m, s['away']), 'rank': 2})
            elif side == 'TIE':
                rows.append({**market_row('Draw', m, s['draw']), 'rank': 1})
    if not deep:
        return rows
    for series in (SERIES + 'SPREAD', SERIES + 'TOTAL', SERIES + 'BTTS'):
        try:
            ms = kalshi('/markets', event_ticker=f'{series}-{date_code}{event_code}', limit=50).get('markets') or []
        except Exception as e:
            errors.append(f'{series} {event_code}: {e}')
            continue
        for m in ms:
            if m.get('status') not in (None, 'active', 'open'):
                continue
            side = m['ticker'].rsplit('-', 1)[1]
            if series.endswith('SPREAD'):
                mm = re.match(r'([A-Z]+)(\d+)$', side)
                if not mm:
                    continue
                k = mm.group(2)  # "wins by more than k-0.5" = wins by k or more
                if mm.group(1) == home_code and k in s['home_by']:
                    rows.append(market_row(f'{hname} wins by {k}+', m, s['home_by'][k]))
                elif mm.group(1) == away_code and k in s['away_by']:
                    rows.append(market_row(f'{aname} wins by {k}+', m, s['away_by'][k]))
            elif series.endswith('TOTAL'):
                if side.isdigit() and str(int(side) - 0.5) in s['over']:
                    line = str(int(side) - 0.5)
                    rows.append(market_row(f'Over {line} goals', m, s['over'][line]))
            else:
                rows.append(market_row('Both teams score', m, s['btts']))
    return rows


def side_codes(code: str, event: dict):
    """Home and away team codes. Codes are usually 3+3 letters ("BARRSO"), but not always
    ("HULLFC" = HUL + LFC), so read them off the game market tickers when possible."""
    sides = [m['ticker'].rsplit('-', 1)[1] for m in event.get('markets') or []]
    sides = [x for x in sides if x != 'TIE']
    home = next((x for x in sorted(sides, key=len, reverse=True) if code.startswith(x)), None)
    away = next((x for x in sorted(sides, key=len, reverse=True) if code.endswith(x) and x != home), None)
    if home and away and len(home) + len(away) == len(code):
        return home, away
    return (code[:3], code[3:]) if len(code) == 6 else (None, None)


def kickoff_of(event: dict):
    """Kalshi's occurrence time for these soccer games is the scheduled kickoff plus 3 hours."""
    for m in event.get('markets') or []:
        t = m.get('occurrence_datetime')
        if t:
            try:
                return dt.datetime.fromisoformat(t.replace('Z', '+00:00')) - dt.timedelta(hours=3)
            except ValueError:
                return None
    return None


NOW = None  # tests can pin the clock


def upcoming(model: Model, fixtures: list[dict], codes: dict, known: set[str], today: dt.date, offline: bool, errors: list, days: int = 14):
    now = dt.datetime.now(dt.timezone.utc) if NOW is None else NOW
    events = []
    if not offline:
        try:
            events = kalshi('/events', series_ticker=SERIES + 'GAME', status='open', with_nested_markets='true', limit=100).get('events') or []
        except Exception as e:
            errors.append(f'Kalshi open games: {e}')
    out, seen = [], set()
    horizon = (today + dt.timedelta(days=days)).isoformat()
    for e in sorted(events, key=lambda e: e['event_ticker']):
        tk = e['event_ticker']
        try:
            date = kalshi_date(tk)
        except Exception:
            continue
        if date > horizon or date < today.isoformat():
            continue
        code = tk.split('-')[1][7:]
        hc, ac = side_codes(code, e)
        if not hc or not ac:
            continue
        title = e.get('title', '')
        th, ta = (title.split(' vs ', 1) + [''])[:2] if ' vs ' in title else ('', '')
        h = canon(th, known) if canon(th, known) in known else codes.get(hc) or canon(th, known)
        a = canon(ta, known) if canon(ta, known) in known else codes.get(ac) or canon(ta, known)
        P, lh, la = model.grid(h, a)
        s = summarise(P, lh, la)
        kickoff = kickoff_of(e)
        started = bool(kickoff and now >= kickoff)
        deep = date <= (today + dt.timedelta(days=3)).isoformat() and not offline and not started
        rows = match_markets(code, tk.split('-')[1][:7], s, hc, ac, short(h), short(a), e, deep, errors)
        rows.sort(key=market_order)
        if started:  # in-play prices move with the score; comparing them with a pregame model is meaningless
            for r in rows:
                r.pop('edge', None)
        priced = [r for r in rows if r.get('edge') is not None]
        best = max(priced, key=lambda r: r['edge']) if priced else None
        out.append({'date': date, 'home': h, 'away': a, 'home_short': short(h), 'away_short': short(a),
                    'event_ticker': tk, 'url': f"https://kalshi.com/markets/{SERIES.lower()}game", 'model': s, 'markets': rows,
                    'best': best, 'known': {'home': h in model.ix, 'away': a in model.ix},
                    'kickoff': kickoff.isoformat().replace('+00:00', 'Z') if kickoff else None, 'started': started})
        seen.add((h, a))
    for f in fixtures:
        if today.isoformat() <= f['date'] <= horizon and (f['home'], f['away']) not in seen:
            P, lh, la = model.grid(f['home'], f['away'])
            out.append({'date': f['date'], 'home': f['home'], 'away': f['away'], 'home_short': short(f['home']),
                        'away_short': short(f['away']), 'event_ticker': None, 'model': summarise(P, lh, la),
                        'markets': [], 'best': None, 'round': f.get('round'),
                        'known': {'home': f['home'] in model.ix, 'away': f['away'] in model.ix}})
    out.sort(key=lambda u: (u['date'], u['home']))
    return out


# ---------------------------------------------------------------- output
def table(games: list[dict], season: str) -> dict:
    t = {}
    for g in games:
        if g['season'] != season:
            continue
        for team, gf, ga in ((g['home'], g['hg'], g['ag']), (g['away'], g['ag'], g['hg'])):
            r = t.setdefault(team, {'played': 0, 'w': 0, 'd': 0, 'l': 0, 'gf': 0, 'ga': 0, 'pts': 0})
            r['played'] += 1; r['gf'] += gf; r['ga'] += ga
            if gf > ga: r['w'] += 1; r['pts'] += 3
            elif gf == ga: r['d'] += 1; r['pts'] += 1
            else: r['l'] += 1
    return t


def build(today: dt.date, offline: bool = False, sweep: bool = False) -> dict:
    errors: list[str] = []
    games, fixtures, codes, known, season = build_games(today, offline, errors)
    if len(games) < 300:
        raise SystemExit(f'Only {len(games)} {NAME} results available; not enough to fit the model. Errors: {errors}')
    test_from = season_start(season) - dt.timedelta(days=365)
    sweep_rows = []
    if sweep:
        for p in SWEEP:
            sc = score_preds(walk_forward(games, p, test_from))
            sweep_rows.append({**p, **{k: sc[k] for k in ('n', 'logloss', 'brier', 'accuracy')}})
    preds = walk_forward(games, PARAMS, test_from)
    ev = score_preds(preds)
    ev_season = score_preds([x for x in preds if x[0]['season'] == season])
    model = fit(games, today, PARAMS)
    tab = table(games, season)
    avg_h, avg_a = math.exp(model.mu + model.home), math.exp(model.mu)
    teams = []
    for t in model.teams:
        if t not in tab and t not in {f['home'] for f in fixtures}:
            continue  # relegated teams stay in the fit but not in this season's ratings table
        i = model.ix[t]
        a_, d_ = float(model.att[i]), float(model.dfn[i])
        xgf = (avg_h + avg_a) / 2 * math.exp(a_)
        xga = (avg_h + avg_a) / 2 * math.exp(d_)
        # Chance to beat a league-average side on a neutral field (home term split evenly).
        P = score_grid(math.exp(model.mu + model.home / 2 + a_), math.exp(model.mu + model.home / 2 + d_), model.rho)
        o = outcome(P)
        teams.append({'team': t, 'short': short(t), 'attack': round(a_, 3), 'defence': round(d_, 3),
                      'rating': round(a_ - d_, 3), 'xgf': round(xgf, 2), 'xga': round(xga, 2),
                      'vs_avg': {k: round(v, 3) for k, v in o.items()}, **tab.get(t, {'played': 0, 'w': 0, 'd': 0, 'l': 0, 'gf': 0, 'ga': 0, 'pts': 0})})
    teams.sort(key=lambda r: -r['rating'])
    for k, r in enumerate(teams, 1):
        r['rank'] = k
    pre = {(g['date'], g['home'], g['away']): (p, lh, la) for g, p, lh, la in preds}
    results = []
    for g in reversed([g for g in games if g['season'] == season]):
        p = pre.get((g['date'], g['home'], g['away']))
        results.append({'date': g['date'], 'home': g['home'], 'away': g['away'], 'home_short': short(g['home']),
                        'away_short': short(g['away']), 'hg': g['hg'], 'ag': g['ag'], 'src': g['src'],
                        'pre': {k: round(v, 3) for k, v in p[0].items()} if p else None,
                        'xg': [round(p[1], 2), round(p[2], 2)] if p else None})
    ups = upcoming(model, fixtures, codes, known, today, offline, errors)
    n_season = sum(1 for g in games if g['season'] == season)
    n_teams = len({g['home'] for g in games if g['season'] == season}) or 20
    rounds = max([int(re.sub(r'\D', '', f.get('round') or '0') or 0) for f in fixtures] + [0])
    return {
        'schema_version': 1, 'generated_at': now_iso(), 'season': season, 'league': LEAGUE, 'league_name': NAME,
        'latest_completed_game': games[-1]['date'], 'data_through': games[-1]['date'],
        'games': len(games), 'season_games': n_season, 'teams_in_season': n_teams,
        'params': {**PARAMS, 'mu': round(model.mu, 4), 'home': round(model.home, 4),
                   'avg_home_goals': round(avg_h, 3), 'avg_away_goals': round(avg_a, 3)},
        'teams': teams, 'upcoming': ups, 'results': results,
        'evaluation': {'from': test_from.isoformat(), 'all': ev, 'season': ev_season, 'sweep': sweep_rows,
                       'method': 'Walk-forward: refit every Monday on matches before it, forecast that week.'},
        'sources': [
            {'name': 'openfootball/football.json', 'url': 'https://github.com/openfootball/football.json', 'use': f'Results {PAST_SEASONS} past seasons + this season\'s fixtures', 'license': 'Public domain (CC0)'},
            {'name': 'Kalshi', 'url': 'https://kalshi.com', 'use': 'This season\'s scores (settled correct-score markets) and live prices'},
        ],
        'src_counts': {s: sum(1 for g in games if g['season'] == season and g['src'] == s) for s in ('openfootball', 'kalshi')},
        'errors': errors[:40],
    }


def validate(d: dict, old: dict | None = None) -> dict:
    if d.get('schema_version') != 1 or not d.get('latest_completed_game'):
        raise ValueError('Missing soccer data cutoff')
    if not d.get('teams') or d.get('games', 0) < 300:
        raise ValueError('Empty soccer team data')
    ev = (d.get('evaluation') or {}).get('all') or {}
    if not ev.get('n') or not ev.get('logloss'):
        raise ValueError('Missing soccer walk-forward evaluation')
    for u in d.get('upcoming', []):
        m = u['model']
        if abs(m['home'] + m['draw'] + m['away'] - 1) > 1e-3:
            raise ValueError('Match probabilities do not add up')
    if old:
        if d['latest_completed_game'] < old.get('latest_completed_game', ''):
            raise ValueError('Data cutoff regressed')
        if d['games'] < old.get('games', 0) - 5:
            raise ValueError('Game count decreased; review source corrections manually')
    return {'data_through': d['latest_completed_game'], 'games': d['games'], 'upcoming': len(d.get('upcoming', [])),
            'logloss': ev['logloss'], 'errors': len(d.get('errors', []))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--offline', action='store_true', help='reuse cached downloads; no Kalshi prices')
    ap.add_argument('--no-sweep', action='store_true', help='skip comparing the candidate settings (it takes about a second)')
    ap.add_argument('--date', help='pretend today is YYYY-MM-DD (testing)')
    ap.add_argument('--league', choices=list(LEAGUES), default='laliga')
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    configure(a.league)
    today = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(dt.timezone.utc).date()
    d = build(today, offline=a.offline, sweep=not a.no_sweep)
    validate(d)
    pathlib.Path(a.out or OUT).write_text(json.dumps(d, indent=1, ensure_ascii=False))
    ev = d['evaluation']['all']
    print(f"{NAME}: {d['games']} matches through {d['latest_completed_game']}; walk-forward {ev['n']} matches, "
          f"log loss {ev['logloss']} (no-model {ev['base_logloss']}); {len(d['upcoming'])} upcoming; {len(d['errors'])} notes")
    for e in d['errors']:
        print('  note:', e)


if __name__ == '__main__':
    sys.exit(main())
