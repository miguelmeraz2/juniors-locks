"""NBA game model (v0.21.46): who is out, opponent-adjusted ratings, form and pace.

The forecast is the average of two ridge models, refitted every week on this season and the five before it:
  A  the older model's 60 columns (5, 10 and 20-game form, Elo, rest) plus who is missing, the ratings and pace
  B  who is missing, the ratings, 15-day ratings, pace, the lineup's plus-minus and rest
Who is missing: a player's value is his average game score and minutes in recent games. Past games count
the rotation players who sat out the team's last game; coming games use the injury report instead
(out 100% missing, doubtful 90%, questionable or day-to-day 45%, probable 8%).
Each part was tested on its own first; the ones that did not help (travel, head-to-head, schedule
strength, free throw and three-point rates) are in the project's report.

Used by nba_picks.py, which runs every 30 minutes, so a new injury reaches the forecast the same day.
Its own downloads are kept in model/cache as nba_model_*.csv; only the current season is refreshed.
"""
from __future__ import annotations

import re
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import nba_picks as N
from nba import MIRROR, normalize
from nba_players import URL as PLAYER_URL
from walkforward import again, logistic, ratings, walk, win_chance

VERSION = 'NBA v0.3 injuries and ratings'
SEASONS_BACK, WINDOW = 5, 5
ALPHA_A, ALPHA_B = 100, 30
MISSING = {'out': 1., 'doubtful': .9, 'questionable': .45, 'day-to-day': .45, 'probable': .08}
REFRESH_HOURS = 3        # the current season's logs are not downloaded more often than this
INJURY_HOURS = 24        # an older injury file is not used
DAY0 = pd.Timestamp('2011-10-03')
PLAYER_COLS = ['player_id', 'player_name', 'team_abbreviation', 'game_id', 'season_type', 'min', 'pts', 'fgm', 'fga', 'ftm', 'fta', 'oreb',
               'dreb', 'stl', 'ast', 'blk', 'pf', 'tov', 'plus_minus']


# ------------------------------------------------------------------ data
def _season(path: Path, url: str, tidy, current: bool, offline: bool) -> pd.DataFrame:
    fresh = path.exists() and (not current or offline or time.time() - path.stat().st_mtime < REFRESH_HOURS * 3600)
    if not fresh:
        try:
            print(f'Downloading {path.name}', flush=True)
            d = tidy(again(lambda: pd.read_csv(url, dtype=str)))
            tmp = path.with_suffix('.tmp'); d.to_csv(tmp, index=False); tmp.replace(path)
        except (OSError, ValueError) as e:
            if not path.exists():
                raise
            print(f'Using the saved {path.name}: {e}', flush=True)
    return pd.read_csv(path, dtype=str)


def tidy_players(d: pd.DataFrame) -> pd.DataFrame:
    d = d.rename(columns=lambda c: c.strip().lower())[PLAYER_COLS]
    d = d[d.season_type.str.lower().str.contains('regular')].drop(columns='season_type')
    if d.empty:
        raise ValueError('No regular-season player rows')
    return d.assign(game_id=d.game_id.str.zfill(10))


def load(cache: Path, season: int, offline=False):
    """(team-games, player-games) for this season (its ending year) and the five before it."""
    years = range(season - SEASONS_BACK, season + 1)
    teams = [_season(cache / f'nba_model_teams_{y}.csv', MIRROR.format(year=y), lambda d, y=y: normalize(d, y - 1), y == season, offline) for y in years]
    players = [_season(cache / f'nba_model_players_{y}.csv', PLAYER_URL.format(y), tidy_players, y == season, offline) for y in years]
    return N.pairs(pd.concat(teams, ignore_index=True)), pd.concat(players, ignore_index=True)


def name_key(s) -> str:
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower().replace('-', ' ')
    return re.sub(r'\b(jr|sr|ii|iii|iv)\b', '', re.sub(r'[^a-z ]', '', s)).replace(' ', '')


def injury_report(raw: dict | None, now: datetime) -> dict | None:
    """team code -> {player: (status, return date)} from nba_injuries_results.json, or None when missing or old."""
    try:
        if now - datetime.fromisoformat(raw['generated_at']) > timedelta(hours=INJURY_HOURS) or not raw['teams']:
            return None
    except (TypeError, KeyError, ValueError):
        return None
    code = {name_key(v): k for k, v in N.TEAM_NAMES.items()}
    out = {}
    for t in raw['teams']:
        c = code.get(name_key(t.get('team'))) or N.code(t.get('abbreviation'))
        out[c] = {name_key(x['player']): (str(x['status']).lower(), x.get('return_date')) for x in t['players']}
    return out


# -------------------------------------------------------------- features
class Rotations:
    """What each player has been giving his team, updated game by game."""

    def __init__(self, players: pd.DataFrame):
        num = lambda c: pd.to_numeric(players[c], errors='coerce').fillna(0)
        score = (num('pts') + .4 * num('fgm') - .7 * num('fga') - .4 * (num('fta') - num('ftm')) + .7 * num('oreb') + .3 * num('dreb')
                 + num('stl') + .7 * num('ast') + .7 * num('blk') - .4 * num('pf') - num('tov'))
        self.box, self.value, self.games = defaultdict(list), {}, defaultdict(list)
        self.names = dict(zip(players.player_id, players.player_name.map(name_key)))
        for g, t, i, s, m, pm in zip(players.game_id, players.team_abbreviation, players.player_id, score, num('min'), num('plus_minus')):
            if m > 0:
                self.box[g, N.code(t)].append((i, s, m, pm))

    def worth(self, i):
        score, minutes, plus, n = self.value.get(i, (0., 0., 0., 0.))
        return (score / (n + 3), minutes / n, plus / (n + 15)) if n else (0., 0., 0.)

    def lineup(self, team, day, report=None):
        """[value missing, minutes missing, value available, plus-minus of the lineup]"""
        last = self.games[team][-10:]
        seen = defaultdict(int)
        for g in last:
            for i, *_ in self.box.get((g, team), []):
                seen[i] += 1
        rotation = {i: self.worth(i) for i, n in seen.items() if n >= 2 and self.worth(i)[1] >= 10}
        played = {i for i, *_ in self.box.get((last[-1], team), [])} if last else set()
        if report is None:
            out = {i: float(i not in played) for i in rotation}
        else:
            out = {i: self.chance_out(report.get(team, {}).get(self.names[i]), day) for i in rotation}
        have = sorted(((1 - q) * rotation[i][0] for i, q in out.items()), reverse=True)[:9]
        plus = sorted((rotation[i][2] for i in rotation if i in played), reverse=True)[:8]
        return [sum(q * rotation[i][0] for i, q in out.items()), sum(q * rotation[i][1] for i, q in out.items()) / 48, sum(have), sum(plus)]

    @staticmethod
    def chance_out(entry, day):
        if not entry:
            return 0.
        status, back = entry
        if status == 'out' and back and str(back)[:10] <= f'{day:%Y-%m-%d}':
            return MISSING['day-to-day']   # listed out today, but expected back by this game
        return MISSING.get(status, 0.)

    def add(self, game, team):
        self.games[team].append(game)
        for i, s, m, pm in self.box.get((game, team), []):
            old = self.value.get(i, (0., 0., 0., 0.))
            self.value[i] = tuple(.94 * a + b for a, b in zip(old, (s, m, pm, 1.)))


def pace(rows, teams, when):
    """Possessions a game: (each team's effect, average)."""
    r = rows[(rows[:, 0] < when) & (rows[:, 0] >= when - 330)]
    w = .5 ** ((when - r[:, 0]) / 45)
    n = np.arange(len(r)); Z = np.zeros((len(r), teams))
    Z[n, r[:, 1].astype(int)] = 1; Z[n, r[:, 2].astype(int)] += 1
    average = w @ r[:, 3] / w.sum()
    return np.linalg.solve((Z * w[:, None]).T @ Z + 4 * np.eye(teams), (Z * w[:, None]).T @ (r[:, 3] - average)), average


def table(p: pd.DataFrame, players: pd.DataFrame, coming: list[dict], report: dict | None) -> pd.DataFrame:
    """One row per game: columns 'a' and 'b' hold the two models' inputs. coming: date, home, away, rest={home, away}."""
    base, state = N.features(p)
    code = {c: i for i, c in enumerate(sorted(set(p.code)))}
    games = {}
    for gid, g in p.groupby('game_id'):
        a, b = list(g.sort_values('team_id').itertuples(index=False))
        if b.home == True:  # noqa: E712
            a, b = b, a
        games[gid] = (a, b)
    days = lambda d: (d - DAY0).days
    scored, poss = [], []
    for a, b in games.values():
        d, h, w, known = days(a.date), code[a.code], code[b.code], 1 if a.home == True else 0  # noqa: E712
        scored += [(d, h, w, known, a.off_rating), (d, w, h, -known, b.off_rating)]
        poss.append((d, h, w, a.possessions))
    scored, poss = np.array(scored, float), np.array(poss, float)
    form = {(r['date'], r['home'], r['away']): r for r in base}
    rot, rows, fits = Rotations(players), [], {}

    def add(day, home, away, x, y, game, report=None):
        if day not in fits:
            k = days(day)
            fits[day] = [ratings(scored, len(code), k, h, 330, 4) for h in (45, 15)] + [pace(poss, len(code), k)]
        slow, fast, (tempo, average) = fits[day]
        if slow is None:
            return
        h, a = code[home], code[away]
        strength = [slow[0][h], slow[1][h], slow[0][a], slow[1][a]]
        recent = [fast[0][h], fast[1][h], fast[0][a], fast[1][a]]
        n = tempo[h] + tempo[a] + average
        speed = [n, n * (2 * slow[2] + sum(strength)) / 100]
        hl, al = rot.lineup(home, day, report), rot.lineup(away, day, report)
        who = hl[:3] + al[:3]
        rest = [x[29], x[59], x[28], x[58]]
        rows.append(dict(game_id=game, date=day, home=home, away=away, a=[*x, *who, *strength, *speed],
                         b=[*who, *strength, *recent, *speed, hl[3], al[3], *rest], margin=y[0] - y[1], total=y[0] + y[1]))

    for day, g in p.groupby('date', sort=True):
        ids = sorted(set(g.game_id))
        for gid in ids:
            a, b = games[gid]
            r = form.get((day, a.code, b.code))
            if r and a.home == True:  # noqa: E712
                add(day, a.code, b.code, r['x'], r['y'], gid)
        for gid in ids:
            for t in games[gid]:
                rot.add(gid, t.code)
    for c in coming:
        day = pd.Timestamp(c['date'])
        if c['home'] in state and c['away'] in state:
            x = N.team_vector(state[c['home']], day, c['rest']['home']) + N.team_vector(state[c['away']], day, c['rest']['away'])
            add(day, c['home'], c['away'], x, (np.nan, np.nan), None, report)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- model
def forecast(p: pd.DataFrame, players: pd.DataFrame, coming: list[dict], report: dict | None = None):
    """(past, coming, info). Past games are forecast week by week from earlier games only."""
    t = table(p, players, coming, report)
    day = t.date.to_numpy('datetime64[D]').astype(int)
    season = np.where(t.date.dt.month >= 10, t.date.dt.year + 1, t.date.dt.year)
    block = ((t.date - DAY0).dt.days // 7).to_numpy()
    Y = t[['margin', 'total']].to_numpy(float)
    first = int(season.min()) + 2
    run = lambda c, alpha: walk(np.array(t[c].tolist(), float), Y, day, season, block, alpha, WINDOW, first)
    out = (run('a', ALPHA_A) + run('b', ALPHA_B)) / 2
    f = t[['game_id', 'date', 'home', 'away']].assign(season=season, margin=out[:, 0], total=out[:, 1], home_win=np.nan, act_margin=Y[:, 0], act_total=Y[:, 1])
    scored = np.isfinite(out[:, 0]) & np.isfinite(Y[:, 0])
    for b in np.unique(block[season > first]):
        test = block == b
        train = scored & (day < day[test].min())
        f.loc[test, 'home_win'] = win_chance(logistic(out[train, 0], (Y[train, 0] > 0).astype(float)), out[test, 0])
    recent = f[scored & (season >= season.max() - 1)]
    info = dict(sd_margin=float((recent.act_margin - recent.margin).std()), sd_total=float((recent.act_total - recent.total).std()),
                train_games=int(np.isfinite(Y[:, 0]).sum()), calibration_games=int(scored.sum()), calibration_start=f'{f.date[scored].min():%Y-%m-%d}',
                injuries='injury report' if report is not None else 'who missed the last game')
    return f[scored].reset_index(drop=True), f[t.game_id.isna()].reset_index(drop=True), info


def season_of(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    return now.year + 1 if now.month >= 10 else now.year
