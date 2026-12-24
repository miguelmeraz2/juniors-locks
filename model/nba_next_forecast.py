"""v0.21.50 NBA player projections for each team's next game.

Replaces the v0.21.1 numbers wherever a real game is coming up. It misses by less than the old model on
every stat Kalshi sells (docs/RELEASE_v0.21.42.md and v0.21.50), mostly because it knows who is out. It does NOT beat
Kalshi's prices, so nothing here feeds a pick, a lean or a parlay.

What a run does:
  1. Box scores (ESPN) since 2022-23, kept in cache/; only new finished games are downloaded.
  2. Trains when there is no model yet, or it is a week old (about 10 minutes; other runs take seconds).
  3. Finds each team's next game, its roster, and who is out: the NBA's official injury report for games
     that are on it, otherwise ESPN's injury list.
  4. Writes a mean and a spread (`phi` = variance / mean) for each player and stat. The page turns them
     into ranges and chances with a negative binomial, the same way as chance() here.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import pickle
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import nba_next_features as F  # noqa: E402
from nba_picks import TEAM_NAMES, code  # noqa: E402

VERSION = 'v0.21.50'
OUT = 'nba_next_results.json'
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
REPORT = 'https://ak-static.cms.nba.com/referee/injury/Injury-Report_{}.pdf'
ET = ZoneInfo('America/New_York')
FIRST_SEASON = 2023                      # ending year
BOX, MODEL = 'nba_next_box.json.gz', 'nba_next_model.pkl'
FORMAT = 2                               # raise it when the saved model or the features change shape
RETRAIN = timedelta(days=7)
AHEAD = 4                                # days to look for a team's next game
FINAL_TYPES = (2, 3, 5)                  # regular season, playoffs, play-in
BASE = ('pts', 'reb', 'ast', 'fg3m', 'stl', 'blk')
COMBOS = {'pra': ('pts', 'reb', 'ast'), 'pr': ('pts', 'reb'), 'pa': ('pts', 'ast'), 'ra': ('reb', 'ast')}
TARGETS = BASE + tuple(COMBOS)
SPREAD_COLS = ['pm', 'msd', 'n', 'rank', 'stsh', 'st', 'm1', 'fg3a_r35']
PARAMS = dict(learning_rate=.05, num_leaves=40, min_child_samples=150, feature_fraction=.35, bagging_fraction=.7,
              bagging_freq=1, lambda_l2=20, verbose=-1, seed=1)
FOLDS = 4
THREADS = 4
NOT_FEATURES = {'gid', 'pid', 'team', 'opp', 'day', 'season', 'min', *TARGETS}
COACH = "COACH'S DECISION"


def now_utc():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ downloads
def fetch(url: str, tries: int = 4) -> bytes | None:
    """None when the file does not exist (the NBA's server answers 403 for that)."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=40) as r:
                b = r.read()
                return gzip.decompress(b) if r.headers.get('Content-Encoding') == 'gzip' else b
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            last = e
        except Exception as e:
            last = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f'Download failed: {url}: {last}')


def espn(path: str) -> dict:
    b = fetch(ESPN + path)
    if b is None:
        raise RuntimeError(f'ESPN has no {path}')
    return json.loads(b)


def tip(s: str) -> datetime:
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


def schedule(day: date) -> list[dict]:
    out = []
    for e in espn(f'scoreboard?limit=50&dates={day:%Y%m%d}').get('events', []):
        teams = {t['homeAway']: t['team'] for t in e['competitions'][0]['competitors']}
        t = tip(e['date'])
        out.append(dict(id=e['id'], starts=t.isoformat(), day=t.astimezone(ET).date().isoformat(), season=e['season']['year'],
                        type=e['season']['type'], state=e['status']['type']['state'], status=e['status']['type']['name'],
                        **{s: code(teams[s].get('abbreviation')) for s in ('home', 'away')},
                        **{s + '_id': teams[s].get('id') for s in ('home', 'away')}))
    return out


def parse_box(summary: dict, g: dict) -> dict | None:
    """One finished game: {team: [[id, name, position, starter, out, stats...]]}. None without a box score."""
    box = {}
    for t in summary.get('boxscore', {}).get('players', []):
        rows = []
        for block in t['statistics']:
            names = block['names']
            for a in block['athletes']:
                who, stats, vals = a['athlete'], a.get('stats') or [], None
                if stats and not a.get('didNotPlay'):
                    v = dict(zip(names, stats))
                    try:
                        (fgm, fga), (m3, a3), (ftm, fta) = ([int(x) for x in v[k].split('-')] for k in ('FG', '3PT', 'FT'))
                        vals = [int(v['MIN']), int(v['PTS']), int(v['REB']), int(v['OREB']), int(v['AST']), int(v['TO']), fga, a3, m3,
                                fta, ftm, int(v['STL']), int(v['BLK']), int(v['PF'])]
                        pm = (v.get('+/-') or '').lstrip('+')
                        vals.append(int(pm) if pm.lstrip('-').isdigit() else None)
                    except (KeyError, ValueError):
                        vals = None
                rows.append([str(who['id']), who['displayName'], F.pos_group((who.get('position') or {}).get('abbreviation')),
                             int(bool(a.get('starter'))), int(vals is None and a.get('reason') != COACH), vals])
        box[code(t['team']['abbreviation'])] = rows
    if set(box) != {g['home'], g['away']} or not any(r[5] for rows in box.values() for r in rows):
        return None
    return dict(id=g['id'], starts=g['starts'], day=g['day'], season=g['season'], type=g['type'], home=g['home'], away=g['away'], box=box)


def update_box(path: Path, today: date) -> dict:
    """{'through': last day fully checked, 'games': {id: game}}; downloads what is missing."""
    d = json.loads(gzip.decompress(path.read_bytes())) if path.exists() else {}
    if d.get('format') != FORMAT:
        d = dict(format=FORMAT, through=None, games={})
    start = date.fromisoformat(d['through']) - timedelta(days=2) if d['through'] else date(FIRST_SEASON - 1, 10, 15)
    days = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    days = [x for x in days if not 7 <= x.month <= 9]
    with ThreadPoolExecutor(10) as ex:
        found = [g for l in ex.map(schedule, days) for g in l]
        todo = {g['id']: g for g in found if g['status'] == 'STATUS_FINAL' and g['type'] in FINAL_TYPES
                and g['id'] not in d['games'] and g['home'] in TEAM_NAMES and g['away'] in TEAM_NAMES}
        got = list(ex.map(lambda g: parse_box(espn(f"summary?event={g['id']}"), g), todo.values()))
    d['games'].update({g['id']: g for g in got if g})
    missing = sum(g is None for g in got)
    if missing > max(5, .02 * len(got)):
        raise RuntimeError(f'{missing} of {len(got)} box scores could not be read')
    d['through'] = today.isoformat()
    if todo:
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(gzip.compress(json.dumps(d, separators=(',', ':')).encode(), 6))
        tmp.replace(path)
    print(f"Box scores: {len(d['games'])} games, {len(todo)} new", flush=True)
    return d


def game_of(g: dict) -> dict:
    return dict(id=g['id'], home=g['home'], away=g['away'], day=pd.Timestamp(g['day']), season=g['season'], playoff=g['type'] != 2)


def rows_of(g: dict) -> dict:
    keys = [s for s in F.STATS if s != 'starter'] + ['pm']
    return {t: [dict(id=r[0], name=r[1], pos=r[2], starter=r[3], out=bool(r[4]), played=r[5] is not None, **dict(zip(keys, r[5] or [0] * len(keys))))
                for r in rows] for t, rows in g['box'].items()}


# ------------------------------------------------------------------ training
def position_rates(games: list[dict]) -> np.ndarray:
    """Per-minute rates by position in the first season on file."""
    first = min(g['season'] for g in games)
    tot = np.zeros((3, F.NS))
    for g in games:
        if g['season'] == first:
            for rows in rows_of(g).values():
                for x in rows:
                    if x['played']:
                        tot[x['pos']] += [x[s] for s in F.STATS]
    return tot / np.maximum(tot[:, :1], 1)


def replay(games: list[dict], each=None):
    """Play every finished game through a State. Returns (state, training rows)."""
    games = sorted(games, key=lambda g: (g['starts'], g['id']))
    state, out = F.State(position_rates(games)), []
    for g in games:
        info, box = game_of(g), rows_of(g)
        sides = {t: state.played_side(t, info['day'], g['season'], box[t]) for t in box}
        played = {t: {x['id']: x for x in rows if x['played']} for t, rows in box.items()}
        new = state.rows(info, sides, who=played)
        for r in new:
            x = played[r['team']][r['pid']]
            r.update(gid=g['id'], day=info['day'], season=g['season'], **{s: x[s] for s in ('min',) + BASE},
                     **{c: sum(x[p] for p in parts) for c, parts in COMBOS.items()})
        out += new
        if each:
            each(state, g, box)
        state.add(info, box)
    return state, pd.DataFrame(out)


def add_baseline(d: pd.DataFrame) -> pd.DataFrame:
    new = {'b_' + s: d.pm * (.25 * d[s + '_r10'] + .75 * d[s + '_r35']) for s in BASE}
    return pd.concat([d, pd.DataFrame(new, index=d.index)], axis=1)


def fit(rows: pd.DataFrame, season: int) -> dict:
    """Minutes first, then each stat given the expected minutes, then how widely results scatter.
    Each stage learns from predictions made without the game in question (4 folds of games)."""
    import lightgbm as lgb

    def train(x, y, objective, n, w, **k):
        return lgb.train({**PARAMS, 'num_threads': THREADS, 'objective': objective, **k}, lgb.Dataset(x, y, weight=w), n)
    d, w = rows.reset_index(drop=True), .5 ** ((season - rows.season.to_numpy()) / 2.5)
    cols = [c for c in d.columns if c not in NOT_FEATURES]
    fold = pd.factorize(d.gid)[0] % FOLDS
    pm = np.zeros(len(d))
    for k in range(FOLDS):
        a = fold != k
        pm[~a] = train(d.loc[a, cols], d['min'][a], 'l2', 400, w[a]).predict(d.loc[~a, cols])
    minutes = train(d[cols], d['min'], 'l2', 400, w)
    d = add_baseline(pd.concat([d, pd.Series(pm, name='pm')], axis=1))
    m = dict(cols=cols, minutes=minutes, mean={}, spread={})
    oof = {}
    for s in BASE:
        c = cols + ['pm', 'b_' + s]
        oof[s], m['mean'][s] = np.zeros(len(d)), []
        for k in range(FOLDS):
            a = fold != k
            b = train(d.loc[a, c], d[s][a], 'poisson', 450, w[a])
            oof[s][~a] = b.predict(d.loc[~a, c])
            m['mean'][s].append(b)
        print('Trained', s, flush=True)
    for s in TARGETS:
        mu = oof[s] if s in oof else sum(oof[p] for p in COMBOS[s])
        x = d[SPREAD_COLS].assign(mu=mu)
        m['spread'][s] = train(x, (d[s] - mu) ** 2 / np.maximum(mu, .05) + .01, 'gamma', 150, w, num_leaves=10, learning_rate=.03,
                               feature_fraction=.8, min_child_samples=600)
    return m


def predict(m: dict, rows: pd.DataFrame) -> pd.DataFrame:
    """mu_<stat>, phi_<stat> and expected minutes (pm) for each row."""
    d = rows.reset_index(drop=True)
    d = add_baseline(pd.concat([d, pd.Series(np.clip(m['minutes'].predict(d[m['cols']]), 0, 48), name='pm')], axis=1))
    out = d[['pid', 'team', 'opp', 'pm']].copy()
    for s in BASE:
        out['mu_' + s] = np.mean([b.predict(d[m['cols'] + ['pm', 'b_' + s]]) for b in m['mean'][s]], axis=0)
    for c, parts in COMBOS.items():
        out['mu_' + c] = sum(out['mu_' + p] for p in parts)
    for s in TARGETS:
        out['phi_' + s] = np.maximum(m['spread'][s].predict(d[SPREAD_COLS].assign(mu=out['mu_' + s])), 1.03)
    return out


def chance(mu: float, phi: float, line: float) -> float:
    """Chance of finishing over the line (negative binomial with this mean and variance mu * phi)."""
    r, q = mu / (phi - 1), 1 - 1 / phi
    p = total = math.exp(-r * math.log(phi))
    for k in range(1, math.floor(line) + 1):
        p *= (r + k - 1) / k * q
        total += p
    return min(.995, max(.005, 1 - total)) if line >= 0 else 1.0


# ------------------------------------------------------------------ who is out
REPORT_TEAM = {**{n: c for c, n in TEAM_NAMES.items()}, 'Los Angeles Clippers': 'LAC'}
TEAM_RE = re.compile('(' + '|'.join(map(re.escape, REPORT_TEAM)) + ')')
PLAYER_RE = re.compile(r"(?:^|\s{2,}|\d\s|s\s)\s*([^\s,][^,]{0,28}, [^\s].{0,26}?)\s{2,}(Out|Questionable|Doubtful|Probable|Available)\b")


def parse_report(text: str) -> dict:
    """{(date, team): {name key: status}} from `pdftotext -layout`. A team that has not filed yet is left out."""
    day = team = None
    out, late = {}, set()
    for line in text.splitlines():
        m = re.search(r'(\d\d)/(\d\d)/(\d{4})', line)
        if m:
            day = f'{m[3]}-{m[1]}-{m[2]}'
        m = TEAM_RE.search(line)
        if m:
            team, line = REPORT_TEAM[m[1]], line[m.end():]
            out.setdefault((day, team), {})
        if 'NOT YET SUBMITTED' in line:
            late.add((day, team))
        m = PLAYER_RE.search(line)
        if m and day and team:
            last, first = m[1].split(', ', 1)
            out.setdefault((day, team), {})[F.name_key(first + last)] = m[2]
    return {k: v for k, v in out.items() if k not in late}


def official_report(at: datetime) -> tuple[dict, str | None]:
    """The newest official report published by `at` (they come every 15 minutes). ({}, None) if there is none."""
    if not shutil.which('pdftotext'):
        print('pdftotext is not installed; using ESPN injuries', flush=True)
        return {}, None
    t = at.astimezone(ET)
    t = t.replace(minute=t.minute // 15 * 15, second=0, microsecond=0)
    for _ in range(24):
        b = fetch(REPORT.format(t.strftime('%Y-%m-%d_%I_%M%p')))
        if b:
            text = subprocess.run(['pdftotext', '-layout', '-', '-'], input=b, capture_output=True, check=True).stdout.decode()
            return parse_report(text), t.isoformat()
        t -= timedelta(minutes=15)
    return {}, None


def espn_injuries() -> dict:
    """{team: {name key: status}} from ESPN's league-wide list."""
    names, out = {n: c for c, n in TEAM_NAMES.items()}, {}
    for t in espn('injuries').get('injuries', []):
        c = names.get(t.get('displayName')) or REPORT_TEAM.get(t.get('displayName'))
        if c:
            out[c] = {F.name_key(x['athlete']['displayName']): x['status'] for x in t.get('injuries', []) if x.get('status') in F.SIT_CHANCE}
    return out


def roster(team_id: str) -> dict[str, dict]:
    out = {}
    for x in espn(f'teams/{team_id}/roster').get('athletes', []):
        for a in x.get('items', [x]):
            out[str(a['id'])] = dict(name=a['displayName'], pos=F.pos_group((a.get('position') or {}).get('abbreviation')))
    return out


# ------------------------------------------------------------------ the next games
def next_games(sched: list[dict], done: set[str]) -> list[dict]:
    """Each team's first game that is not finished, with the date each side last played before it."""
    games = sorted((g for g in sched if g['type'] in FINAL_TYPES and g['status'] not in ('STATUS_POSTPONED', 'STATUS_CANCELED')
                    and g['home'] in TEAM_NAMES and g['away'] in TEAM_NAMES), key=lambda g: g['starts'])
    seen, out, last = set(), [], {}
    for g in games:
        if g['id'] not in done and g['status'] != 'STATUS_FINAL':
            first = [t for t in (g['home'], g['away']) if t not in seen]
            if first:
                out.append(dict(g, first_for=first, last_day={t: last[t] for t in (g['home'], g['away']) if t in last}))
            seen |= {g['home'], g['away']}
        last.update({g['home']: g['day'], g['away']: g['day']})
    return out


def describe(state: F.State, model: dict, games: list[dict], rosters: dict, official: dict, backup: dict) -> tuple[list, list]:
    """(games, players) for the published file."""
    rows, info, meta = [], [], {}
    for g in games:
        day = pd.Timestamp(g['day'])
        sides, sources = {}, {}
        for t in (g['home'], g['away']):
            filed = official.get((g['day'], t))
            status = filed if filed is not None else backup.get(t, {})
            sources[t] = 'NBA' if filed is not None else 'ESPN'
            listed = {q: x['pos'] for q, x in rosters[t].items()}
            sit = {q: F.SIT_CHANCE[status[k]] for q, x in rosters[t].items() if (k := F.name_key(x['name'])) in status}
            sides[t] = state.side(t, day, g['season'], listed, sit)
            for q, x in rosters[t].items():
                meta[q] = dict(name=x['name'], status=status.get(F.name_key(x['name'])), out=sit.get(q, 0) >= F.BENCHED)
        who = {t: list(rosters[t]) for t in g['first_for']}
        new = state.rows(dict(home=g['home'], away=g['away'], day=day, season=g['season'], playoff=g['type'] != 2,
                              last_day={t: pd.Timestamp(d) for t, d in g['last_day'].items()}), sides, who)
        rows += [dict(r, gid=g['id']) for r in new]
        info.append(dict(id=g['id'], home=g['home'], away=g['away'], starts=g['starts'], date=g['day'], state=g['state'],
                         injuries=sources, first_for=g['first_for']))
    if not rows:
        return info, []
    frame = pd.DataFrame(rows)
    p = predict(model, frame)
    players = []
    for r, f in zip(p.to_dict('records'), rows):
        m = meta[r['pid']]
        avg = state.players[r['pid']].avg()[1]
        players.append(dict(id=r['pid'], name=m['name'], team=r['team'], opp=r['opp'], home=bool(f['home']), game=f['gid'], status=m['status'], out=m['out'],
                            starter=bool(f['st']), min=round(r['pm'], 1),
                            stats={s: [round(r['mu_' + s], 3), round(r['phi_' + s], 3)] for s in TARGETS},
                            recent={s: round(float(sum(avg[F.IX[x]] for x in COMBOS.get(s, (s,)))), 2) for s in TARGETS}))
    return info, sorted(players, key=lambda x: (x['name'].casefold(), x['id']))


# ------------------------------------------------------------------ job
def load_model(path: Path) -> dict | None:
    """The saved state and model, or None if missing, unreadable or from an older layout."""
    try:
        d = pickle.loads(path.read_bytes())
        return d if d.get('format') == FORMAT else None
    except Exception as e:
        print('No saved model:', type(e).__name__, flush=True)
        return None


def ready_model(cache: Path, box: dict, at: datetime) -> dict:
    path, games = cache / MODEL, box['games']
    d = load_model(path)
    age = at - d['trained_at'] if d else None
    # Training takes minutes, so it waits for the early-morning refresh unless one was missed for two days.
    if d is None or age > RETRAIN and (at.astimezone(ET).hour < 10 or age > RETRAIN + timedelta(days=2)):
        state, rows = replay(list(games.values()))
        d = dict(format=FORMAT, trained_at=at, games=len(games), state=state, model=fit(rows, int(rows.season.max())))
    else:
        new = sorted((g for i, g in games.items() if i not in d['state'].done), key=lambda g: (g['starts'], g['id']))
        for g in new:
            d['state'].add(game_of(g), rows_of(g))
        if not new:
            return d
    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(pickle.dumps(d))
    tmp.replace(path)
    return d


def validate(d: dict, old: dict | None = None) -> dict:
    if d.get('schema_version') != 1 or not d.get('generated_at') or not isinstance(d.get('games'), list):
        raise ValueError('Bad NBA next-game file')
    if d['games'] and len(d['players']) < 8 * sum(len(g['first_for']) for g in d['games']):
        raise ValueError('Too few players projected; keeping the last good file')
    for p in d['players']:
        if not all(math.isfinite(m) and m >= 0 and v > 1 for m, v in p['stats'].values()):
            raise ValueError(f"Bad projection for {p['name']}")
    if old and d['data_through'] < old.get('data_through', ''):
        raise ValueError('Data cutoff regressed')
    return dict(data_through=d['data_through'], games=len(d['games']), players=len(d['players']), injury_report=d['injury_report'], trained_at=d['trained_at'])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='not available: rosters, injuries and the schedule are live data')
    if ap.parse_args().offline:
        raise SystemExit('Next-game projections need live data')
    at, cache = now_utc(), ROOT / 'cache'
    cache.mkdir(exist_ok=True)
    today = at.astimezone(ET).date()
    box = update_box(cache / BOX, today)
    d = ready_model(cache, box, at)
    sched = [g for i in range(-1, AHEAD) for g in schedule(today + timedelta(days=i))]
    games = next_games(sched, set(box['games']))
    ids = {g[s]: g[s + '_id'] for g in games for s in ('home', 'away')}
    with ThreadPoolExecutor(8) as ex:
        rosters = dict(zip(ids, ex.map(roster, ids.values())))
    official, filed_at = official_report(at)
    info, players = describe(d['state'], d['model'], games, rosters, official, espn_injuries())
    out = dict(schema_version=1, model_version=VERSION, generated_at=at.isoformat(timespec='seconds'), trained_at=d['trained_at'].isoformat(timespec='seconds'),
               data_through=max(g['day'] for g in box['games'].values()), games_used=len(box['games']), injury_report=filed_at, games=info, players=players)
    validate(out)
    tmp = ROOT / (OUT + '.tmp')
    tmp.write_text(json.dumps(out, separators=(',', ':'), allow_nan=False))
    tmp.replace(ROOT / OUT)
    print(f"Projected {len(players)} players in {len(info)} games. Injury report: {filed_at or 'ESPN only'}.")


if __name__ == '__main__':
    main()
