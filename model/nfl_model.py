"""NFL game model (v0.21.46): starting quarterback, opponent-adjusted ratings and wind.

The forecast is the average of two ridge models, refitted every week on the last five seasons:
  A  the older model's 33 columns (scoring form, Elo, rest, play efficiency) plus the quarterback
  B  opponent-adjusted offence and defence, in points per play value and in points, plus the quarterback
The quarterback columns are the listed starter's play value per dropback, pulled toward average until he
has a few hundred dropbacks, and how far that is from what his team has been getting.
The total also uses the wind. Each of these was tested on its own first; the ones that did not help
(coaching, head-to-head, injury report, rest and travel and others) are in the project's report.

Every season is downloaded once and kept in model/cache; only the current one is refreshed.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from advanced import BASE, NAMES
from advanced import summarize as team_efficiency
from nfl import features
from walkforward import again, ratings, walk

VERSION = 'v0.6 quarterback, ratings and wind'
FIRST_SEASON = 2009
MOVED = {'OAK': 'LV', 'SD': 'LAC', 'STL': 'LA'}
COLS = ['game_id', 'season_type', 'posteam', 'defteam', 'play_type', 'epa', 'qb_dropback', 'yardline_100', 'id', 'qb_epa', 'weather']
WINDOW, BASE_ALPHA, RATING_ALPHA = 5, 300, 10
QB_AVERAGE, QB_PRIOR, QB_FADE = -.08, 200, 500   # play value per dropback, dropbacks of prior, half-life in dropbacks
WIND_UNKNOWN = 7.                                # mph, outdoors, when there is no reading or forecast
ROOFED = {'ATL', 'ARI', 'DAL', 'DET', 'HOU', 'IND', 'LA', 'LAC', 'LV', 'MIN', 'NO'}  # when the schedule has no roof yet
PLACES = dict(ARI=(33.5, -112.3), ATL=(33.8, -84.4), BAL=(39.3, -76.6), BUF=(42.8, -78.8), CAR=(35.2, -80.9), CHI=(41.9, -87.6),
              CIN=(39.1, -84.5), CLE=(41.5, -81.7), DAL=(32.7, -97.1), DEN=(39.7, -105.0), DET=(42.3, -83.0), GB=(44.5, -88.1),
              HOU=(29.7, -95.4), IND=(39.8, -86.2), JAX=(30.3, -81.6), KC=(39.0, -94.5), LA=(33.95, -118.3), LAC=(33.95, -118.3),
              LV=(36.1, -115.2), MIA=(26.0, -80.2), MIN=(45.0, -93.3), NE=(42.1, -71.3), NO=(30.0, -90.1), NYG=(40.8, -74.1),
              NYJ=(40.8, -74.1), PHI=(39.9, -75.2), PIT=(40.4, -80.0), SEA=(47.6, -122.3), SF=(37.4, -122.0), TB=(28.0, -82.5),
              TEN=(36.2, -86.8), WAS=(38.9, -76.9))


# ------------------------------------------------------------------ data
def summarize(plays: pd.DataFrame):
    """One season of play-by-play -> (team-games, quarterback-games, wind by game)."""
    teams = team_efficiency(plays).reset_index()
    p = plays[(plays.season_type == 'REG') & plays.play_type.isin(['run', 'pass']) & plays.epa.notna()]
    qbs = p[(p.qb_dropback == 1) & p.id.notna()].groupby(['game_id', 'posteam', 'id']).agg(dropbacks=('qb_epa', 'size'), value=('qb_epa', 'sum')).reset_index()
    w = plays.drop_duplicates('game_id')[['game_id', 'weather']].copy()
    w['wind'] = pd.to_numeric(w.weather.astype(str).str.extract(r'Wind:[^,]*?(\d+)')[0], errors='coerce')
    return teams, qbs, w[['game_id', 'wind']]


def history(seasons, cache: Path):
    parts = []
    for year in seasons:
        files = [cache / f'nfl_model_{kind}_{year}.csv' for kind in ('teams', 'qbs', 'wind')]
        if year == max(seasons) or not all(f.exists() for f in files):
            print(f'Downloading NFL play-by-play {year}', flush=True)
            try:
                got = summarize(again(lambda: pd.read_csv(BASE.format(year), usecols=COLS, compression='gzip', low_memory=False)))
                for f, d in zip(files, got):
                    tmp = f.with_suffix('.tmp'); d.to_csv(tmp, index=False); tmp.replace(f)
            except OSError as e:
                if not all(f.exists() for f in files):
                    raise
                print(f'Using the saved {year} plays: {e}', flush=True)
        parts.append([pd.read_csv(f) for f in files])
    return [pd.concat(x, ignore_index=True) for x in zip(*parts)]


def _weather(url: str) -> dict:
    req = urllib.request.Request(url, headers={'User-Agent': 'nfl-model/1.0', 'Accept': 'application/geo+json'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)['properties']
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def wind_forecasts(games: pd.DataFrame, now: datetime, get=_weather) -> dict:
    """National Weather Service wind in mph at kickoff for outdoor games in the next 6 days. No forecast, no entry."""
    out = {}
    for r in games.itertuples():
        kick = pd.Timestamp(f'{r.gameday:%Y-%m-%d} {r.gametime if isinstance(r.gametime, str) else "13:00"}', tz='America/New_York')
        if roofed(r) or getattr(r, 'location', 'Home') == 'Neutral' or not timedelta(0) < kick - now < timedelta(days=6):
            continue
        lat, lon = PLACES[r.home_team]
        try:
            for hour in get(get(f'https://api.weather.gov/points/{lat},{lon}')['forecastHourly'])['periods']:
                if pd.Timestamp(hour['startTime']) <= kick < pd.Timestamp(hour['endTime']):
                    out[r.game_id] = float(re.findall(r'\d+', hour['windSpeed'])[-1])
        except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
            print(f'No wind forecast for {r.game_id}: {type(e).__name__}', file=sys.stderr)
    return out


def roofed(r) -> bool:
    if isinstance(r.roof, str):
        return r.roof in ('dome', 'closed')
    return pd.isna(r.home_score) and r.home_team in ROOFED


# -------------------------------------------------------------- features
def quarterbacks(df: pd.DataFrame, qbs: pd.DataFrame) -> np.ndarray:
    """[home value, home change, away value, away change] before each game, from earlier dates only."""
    games = defaultdict(list)
    for r in qbs.itertuples():
        games[r.game_id, MOVED.get(r.posteam, r.posteam)].append((r.id, r.dropbacks, r.value))
    seen, recent, out = {}, defaultdict(lambda: deque(maxlen=8)), np.zeros((len(df), 4))
    value = lambda q: (seen[q][0] + QB_AVERAGE * QB_PRIOR) / (seen[q][1] + QB_PRIOR) if q in seen else QB_AVERAGE
    for _, day in df.groupby('gameday', sort=True):
        for r in day.itertuples():
            for k, team, q in ((0, r.home_team, r.home_qb_id), (2, r.away_team, r.away_qb_id)):
                mix = [(value(i), n) for g in recent[team] for i, n in g]
                usual = sum(v * n for v, n in mix) / sum(n for _, n in mix) if mix else (value(q) if isinstance(q, str) else QB_AVERAGE)
                out[r.Index, k:k + 2] = (value(q), value(q) - usual) if isinstance(q, str) else (usual, 0)
        for r in day[day.home_score.notna()].itertuples():
            for team in (r.home_team, r.away_team):
                played = games.get((r.game_id, team), [])
                recent[team].append([(i, n) for i, n, _ in played])
                for i, n, v in played:
                    s = seen.setdefault(i, [0., 0.]); fade = .5 ** (n / QB_FADE)
                    s[0], s[1] = s[0] * fade + v, s[1] * fade + n
    return out


def team_ratings(df: pd.DataFrame, value) -> np.ndarray:
    """[home offence, home defence, away offence, away defence] going into each game's week."""
    code = {t: i for i, t in enumerate(sorted(set(df.home_team)))}
    rows = []
    for r in df[df.home_score.notna()].itertuples():
        v = value(r)
        if v is not None and np.isfinite(v).all():
            h, a, home = code[r.home_team], code[r.away_team], 0 if r.location == 'Neutral' else 1
            rows += [(r.week_id, h, a, home, v[0]), (r.week_id, a, h, -home, v[1])]
    rows, out = np.array(rows, float), np.zeros((len(df), 4))
    for w, g in df.groupby('week_id'):
        fit = ratings(rows, len(code), w, half_life=12, span=44, shrink=4)
        if fit:
            h, a = g.home_team.map(code), g.away_team.map(code)
            out[g.index] = np.c_[fit[0][h], fit[1][h], fit[0][a], fit[1][a]]
    return out


def prepare(schedule: pd.DataFrame) -> pd.DataFrame:
    df = schedule[(schedule.game_type == 'REG') & (schedule.season >= FIRST_SEASON)].drop_duplicates('game_id').copy()
    for c in ('home_team', 'away_team'):
        df[c] = df[c].replace(MOVED)
    df['gameday'] = pd.to_datetime(df.gameday)
    df = df.sort_values(['gameday', 'game_id']).reset_index(drop=True)
    df['week_id'] = (df.season - FIRST_SEASON) * 22 + df.week
    return df


# ------------------------------------------------------------------ model
def forecast(schedule: pd.DataFrame, cache: Path, now: datetime, first=2021, data=None, winds=None) -> pd.DataFrame:
    """One row per game from season `first` on: margin, total, home_win, low, high (80% range of the margin).

    Finished games are forecast as they would have been that week, so they can be scored honestly."""
    df = prepare(schedule)
    done = sorted(df.loc[df.home_score.notna(), 'season'].unique().astype(int).tolist())
    teams, qbs, wind = data or history(done, cache)
    teams = teams.assign(team=teams.team.replace(MOVED)).drop_duplicates(['game_id', 'team'])
    eff = {(r.game_id, r.team): np.array([getattr(r, n) for n in NAMES], float) for r in teams.itertuples()}
    base = {r['game_id']: r['x'] for r in features(df, eff)}
    base = np.nan_to_num(np.array([base[g] for g in df.game_id], float))
    qb = quarterbacks(df, qbs)
    pair = lambda r: (eff[r.game_id, r.home_team][0], eff[r.game_id, r.away_team][0]) if (r.game_id, r.home_team) in eff and (r.game_id, r.away_team) in eff else None
    rated = np.c_[team_ratings(df, pair), team_ratings(df, lambda r: (r.home_score, r.away_score)), base[:, 18]]
    # Wind: the reading from the play-by-play, else the schedule's, else a forecast, else a usual day.
    read = dict(zip(wind.game_id, wind.wind))
    ahead = winds if winds is not None else wind_forecasts(df[df.home_score.isna()], now)
    mph = np.array([0. if roofed(r) else next((float(v) for v in (read.get(r.game_id), r.wind, ahead.get(r.game_id)) if v is not None and v == v), WIND_UNKNOWN)
                    for r in df.itertuples()])
    gust = np.c_[mph, np.maximum(0, mph - 12)]
    Y = np.c_[df.home_score - df.away_score, df.home_score + df.away_score].astype(float)
    day, season, block = df.gameday.to_numpy('datetime64[D]').astype(int), df.season.to_numpy(), df.week_id.to_numpy()
    run = lambda X, alpha: walk(X, Y, day, season, block, alpha, WINDOW, first)
    margin = (run(np.c_[base, qb], BASE_ALPHA) + run(np.c_[rated, qb], RATING_ALPHA))[:, 0] / 2
    total = (run(np.c_[base, qb, gust], BASE_ALPHA) + run(np.c_[rated, qb, gust], RATING_ALPHA))[:, 1] / 2
    out = df[['game_id', 'season', 'week', 'gameday', 'home_team', 'away_team', 'home_score', 'away_score']].assign(
        margin=margin, total=total, home_win=np.nan, low=np.nan, high=np.nan, wind=mph,
        home_qb_value=qb[:, 0], home_qb_change=qb[:, 1], away_qb_value=qb[:, 2], away_qb_change=qb[:, 3])
    # Win chance: how often last season's misses would still leave the home team ahead.
    for y in range(first + 1, int(season.max()) + 1):
        miss = (Y[:, 0] - margin)[season == y - 1]
        miss = miss[np.isfinite(miss)]
        rows = np.flatnonzero((season == y) & np.isfinite(margin))
        if len(miss) < 50 or not len(rows):
            continue
        ends = margin[rows][:, None] + miss
        out.loc[rows, 'home_win'] = ((ends > 0).sum(1) + .5 * (ends == 0).sum(1) + 1) / (len(miss) + 2)
        lo, hi = np.quantile(miss, [.1, .9])
        out.loc[rows, 'low'], out.loc[rows, 'high'] = margin[rows] + lo, margin[rows] + hi
    return out[out.season >= first].reset_index(drop=True)


def metrics(f: pd.DataFrame) -> dict:
    """The numbers the performance page shows, for finished games."""
    m, t = f.home_score - f.away_score, f.home_score + f.away_score
    e, played = (f.margin - m).abs(), m != 0
    home, away = (f.total + f.margin) / 2, (f.total - f.margin) / 2
    return dict(score_mae=float(((home - f.home_score).abs().mean() + (away - f.away_score).abs().mean()) / 2), margin_mae=float(e.mean()),
                total_mae=float((f.total - t).abs().mean()), winner_accuracy=float(((f.margin > 0) == (m > 0))[played].mean()),
                brier=float(((f.home_win - (m > 0)) ** 2)[played].mean()))


def apply(result: dict, f: pd.DataFrame) -> dict:
    """Put these forecasts into nfl_results.json in place of the older model's."""
    test = f[(f.season == result['test_season']) & f.home_score.notna() & f.home_win.notna()]
    result['previous_model'], result['model'] = result['model'], metrics(test)
    won, played = test.home_score > test.away_score, test.home_score != test.away_score
    result['calibration'] = []
    for lo in np.arange(0, 1, .2):
        at = (test.home_win >= lo) & (test.home_win < lo + .2) & played
        if at.any():
            result['calibration'].append(dict(range=f'{lo:.0%}–{lo + .2:.0%}', count=int(at.sum()), predicted=float(test.home_win[at].mean()), observed=float(won[at].mean())))
    by = {r.game_id: r for r in f.itertuples()}
    for g in result['forecasts']:
        r = by.get(g['game_id'])
        if r is None or not np.isfinite([r.margin, r.total, r.home_win]).all():
            raise ValueError(f'No forecast for {g["game_id"]}')
        g.update(home_score=round((r.total + r.margin) / 2, 2), away_score=round((r.total - r.margin) / 2, 2), home_win_probability=round(r.home_win, 4),
                 margin_interval_80=[round(r.low, 1), round(r.high, 1)], wind=round(r.wind, 1),
                 quarterback=dict(home_value=round(r.home_qb_value, 4), home_change=round(r.home_qb_change, 4),
                                  away_value=round(r.away_qb_value, 4), away_change=round(r.away_qb_change, 4)))
    past = f[(f.season >= 2022) & f.home_score.notna() & f.margin.notna()]
    result['walk_forward'] = [dict(game_id=r.game_id, margin=round(r.margin, 3), total=round(r.total, 3)) for r in past.itertuples()]
    result.update(model_version=VERSION, limitations=(
        'Refitted every week on the last five seasons. Knows the listed starting quarterback and the wind, but no other injuries. '
        'Past games used the quarterback who actually started and the wind measured at the stadium, so real forecasts can be a little worse when either changes late. '
        'The win chance comes from last season’s misses. The sportsbook line and Kalshi’s price are still more accurate than this model on its own.'))
    return result
