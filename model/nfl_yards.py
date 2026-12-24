"""NFL player projections for the coming week, from role, matchup and betting-line data.

Rushing and passing yards are modelled here, receiving yards and receptions in nfl_receiving.py.
Replaces the box-score-only estimate for these stats. Rushing and passing were tested on settled Kalshi markets from
2025 and 2026: more accurate than the old model in both seasons, still less accurate than Kalshi's
own price, so the picks keep the same small weight on it (daily_picks.PROP_WEIGHT).

Every feature uses games before the week being projected, plus what is public before kickoff:
rosters, injury report, depth chart, listed starting quarterback, spread and total.
Game-day inactives are NOT used: the free feed only has them after the game.
"""
import argparse
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
BASE = 'https://github.com/nflverse/nflverse-data/releases/download/'
HISTORY = 4           # seasons of history before the current one
MIN_GAMES = 3         # games on record before a player gets a projection
GAMES_COLS = ['game_id', 'season', 'game_type', 'week', 'gameday', 'home_team', 'away_team', 'home_score', 'spread_line',
              'total_line', 'roof', 'home_qb_id', 'away_qb_id']
STAT_COLS = ['player_id', 'player_display_name', 'position', 'season', 'week', 'season_type', 'team', 'opponent_team', 'attempts',
             'passing_yards', 'passing_air_yards', 'sacks_suffered', 'carries', 'rushing_yards', 'targets', 'completions', 'passing_epa',
             'receptions', 'receiving_yards', 'receiving_air_yards', 'receiving_yards_after_catch', 'receiving_first_downs']
RECEIVING = ('receiving_yards', 'receptions')
LINE = ['spr', 'total_line', 'implied', 'home', 'dome']
TEAMS = ['tc_d', 'try_d', 'ypc_d', 'ta_d', 'tpy_d', 'ypa_d', 'tc_o', 'try_o', 'ta_o', 'tpy_o', 'pr_o']
FEATURES = {
    'rushing_yards': ['rushing_yards_e3', 'rushing_yards_e8', 'carries_e1.5', 'carries_e5', 'ypc_e12', 'sd_ry', 'is_qb', 'n', 'n_season', 'last_c',
                      'offense_pct_e1.5', 'offense_pct_e5', 'last_snap', 'cs_e1.5', 'cs_e5', 'gap', 'newteam', 'targets_e4', 'quest', 'limited',
                      'room', 'share', 'room_max', 'dep', 'exp_c', 'n_act'] + LINE + TEAMS,
    'passing_yards': ['passing_yards_e3', 'passing_yards_e10', 'attempts_e3', 'attempts_e8', 'ypa_e12', 'adot_e8', 'sacks_suffered_e8', 'n', 'n_season',
                      'gap', 'newteam', 'offense_pct_e1.5', 'quest', 'limited'] + LINE + TEAMS,
}


def norm(s):
    return re.sub(r'(jr|sr|ii|iii|iv)$', '', re.sub(r'[^a-z ]', '', str(s).lower()).strip()).replace(' ', '')


# ------------------------------------------------------------------ data
def _stats(df):
    df = df[(df.season_type == 'REG') & df.position.isin(['QB', 'RB', 'FB', 'WR', 'TE'])]
    return df[STAT_COLS]


def _snaps(df):
    return df[(df.game_type == 'REG') & (df.offense_snaps > 0)][['season', 'week', 'team', 'player', 'offense_pct', 'offense_snaps']]


def _injuries(df):
    return df[df.game_type == 'REG'][['season', 'week', 'gsis_id', 'report_status', 'practice_status']]


def _rosters(df):
    df = df[(df.game_type == 'REG') & df.gsis_id.notna() & df.position.isin(['QB', 'RB', 'FB', 'WR', 'TE'])]
    return df[['season', 'week', 'team', 'position', 'status', 'gsis_id', 'full_name']]


def _depth(df):
    """RB, WR and TE rank per team. Through 2024 the feed is weekly; from 2025 it is dated snapshots."""
    spots = ['RB', 'WR', 'TE']
    if 'dt' in df:
        d = df[df.pos_abb.isin(spots)].dropna(subset=['gsis_id', 'pos_rank'])
        d = d.assign(day=d.dt.str[:10], dep=d.pos_rank, spot=d.pos_abb)
        # keep the last snapshot of each day, whole, so a player dropped from the chart is not carried along
        d = d[d.dt == d.groupby(['team', 'day', 'spot']).dt.transform('max')]
        return d.groupby(['team', 'day', 'gsis_id', 'spot'], as_index=False).dep.min().assign(season=0, week=0)
    d = df[(df.game_type == 'REG') & df.depth_position.isin(spots)].rename(columns={'club_code': 'team', 'depth_team': 'dep', 'depth_position': 'spot'})
    d = d.assign(dep=pd.to_numeric(d.dep, errors='coerce')).dropna(subset=['dep', 'gsis_id'])
    return d.groupby(['season', 'week', 'team', 'gsis_id', 'spot'], as_index=False).dep.min().assign(day='')


SOURCES = {'stats': ('stats_player/stats_player_week_{}.csv', _stats), 'snaps': ('snap_counts/snap_counts_{}.csv', _snaps),
           'injuries': ('injuries/injuries_{}.csv', _injuries), 'rosters': ('weekly_rosters/roster_weekly_{}.csv', _rosters),
           'depth': ('depth_charts/depth_charts_{}.csv', _depth)}
ID = {'player_id': str, 'gsis_id': str, 'day': str}


def load(season, cache, offline=False):
    """Trimmed copies are cached; finished seasons are downloaded once."""
    out = {}
    for kind, (url, trim) in SOURCES.items():
        frames = []
        for y in range(season - HISTORY, season + 1):
            path = cache / f'nfl_proj_{kind}_{y}.csv'
            if not path.exists() or (y == season and not offline):
                if offline:
                    raise ValueError(f'--offline needs {path.name}')
                print(f'Downloading {kind} {y}', flush=True)
                df = trim(pd.read_csv(BASE + url.format(y), dtype=ID, low_memory=False))
                if df.empty:
                    raise ValueError(f'{kind} {y} is empty')
                tmp = path.with_suffix('.tmp'); df.to_csv(tmp, index=False); tmp.replace(path)
            frames.append(pd.read_csv(path, dtype=ID, keep_default_na=True, low_memory=False))
        out[kind] = pd.concat(frames, ignore_index=True)
    return out


def load_games(cache, offline=False):
    path = cache / 'nfl_yards_games.csv'
    if not offline:
        df = pd.read_csv(BASE + 'schedules/games.csv', low_memory=False)[GAMES_COLS]
        tmp = path.with_suffix('.tmp'); df.to_csv(tmp, index=False); tmp.replace(path)
    return pd.read_csv(path, dtype={'home_qb_id': str, 'away_qb_id': str})


def current_season(games, today):
    return int(games[games.gameday <= today].season.max())


def next_week(games, season, today):
    """First regular-season week with a game still to play, or None once the season is over."""
    g = games[(games.season == season) & (games.game_type == 'REG') & games.home_score.isna() & (games.gameday >= today)]
    return int(g.week.min()) if len(g) else None


def by_team(games):
    g = games[games.game_type == 'REG']
    h = g.assign(team=g.home_team, opp=g.away_team, home=1, spr=g.spread_line, qb=g.home_qb_id)
    a = g.assign(team=g.away_team, opp=g.home_team, home=0, spr=-g.spread_line, qb=g.away_qb_id)
    t = pd.concat([h, a], ignore_index=True)
    t['dome'] = t.roof.isin(['dome', 'closed']).astype(int)
    t['implied'] = (t.total_line + t.spr) / 2
    return t[['season', 'week', 'gameday', 'team', 'opp', 'home', 'spr', 'total_line', 'implied', 'dome', 'qb', 'home_score']]


# -------------------------------------------------------------- features
def _ew(s, key, halflife):
    """Recency-weighted average of the games before each row."""
    return s.groupby(key).transform(lambda v: v.shift().ewm(halflife=halflife, ignore_na=True).mean())


def upcoming_rows(data, teams, season, week, today):
    """One empty row per back on the roster and per listed starting quarterback, for games still to play."""
    return roster_rows(data, teams, season, week, today, lambda r: r.position.isin(['RB', 'FB']) | (r.gsis_id == r.qb))


def roster_rows(data, teams, season, week, today, wanted):
    t = teams[(teams.season == season) & (teams.week == week) & teams.home_score.isna() & (teams.gameday >= today)]
    r = data['rosters']; r = r[r.season == season]
    r = r[r.week == r[r.week <= week].week.max()].drop_duplicates('gsis_id')
    inj = data['injuries']
    out = set(inj[(inj.season == season) & (inj.week == week) & inj.report_status.isin(['Out', 'Doubtful'])].gsis_id)
    r = r[r.status.isin(['ACT', 'INA']) & ~r.gsis_id.isin(out)].merge(t[['team', 'opp', 'qb']], on='team')
    r = r[wanted(r)]
    done = data['stats']; done = set(done[(done.season == season) & (done.week == week)].player_id)
    r = r[~r.gsis_id.isin(done)]
    return pd.DataFrame(dict(player_id=r.gsis_id, player_display_name=r.full_name, position=r.position, season=season, week=week,
                             season_type='REG', team=r.team, opponent_team=r.opp, upcoming=True))


def features(data, games, upcoming=None):
    teams = by_team(games)
    p = data['stats'].assign(upcoming=False)
    if upcoming is not None and len(upcoming):
        p = pd.concat([p, upcoming], ignore_index=True)
    p = p.rename(columns={'opponent_team': 'opp'})
    p['k'] = p.player_display_name.map(norm)
    sn = data['snaps'].assign(k=data['snaps'].player.map(norm)).drop_duplicates(['season', 'week', 'team', 'k'])
    p = p.merge(sn[['season', 'week', 'team', 'k', 'offense_pct']], on=['season', 'week', 'team', 'k'], how='left')

    # team and opponent tendencies
    t = p.groupby(['season', 'week', 'team'], as_index=False).agg(tc=('carries', 'sum'), tr=('rushing_yards', 'sum'), ta=('attempts', 'sum'), tpy=('passing_yards', 'sum'))
    t = t.merge(teams[['season', 'week', 'team', 'opp']], on=['season', 'week', 'team']).rename(columns={'tr': 'try'})
    t['ypc'] = t['try'] / t.tc.where(t.tc > 0); t['ypa'] = t.tpy / t.ta.where(t.ta > 0); t['pr'] = t.ta / (t.ta + t.tc).where(t.ta + t.tc > 0)
    t = t.sort_values(['season', 'week']).reset_index(drop=True)
    off, dfn = t[['season', 'week', 'team']].copy(), t[['season', 'week', 'opp']].rename(columns={'opp': 'team'})
    for c in ('tc', 'try', 'ta', 'tpy', 'pr'):
        off[c + '_o'] = _ew(t[c], t.team, 5)
    for c in ('tc', 'try', 'ta', 'tpy', 'ypc', 'ypa'):
        dfn[c + '_d'] = _ew(t[c], t.opp, 6)
    dfn = dfn.rename(columns={'team': 'opp'})

    # the player's own recent games
    p = p.merge(t[['season', 'week', 'team', 'tc']], on=['season', 'week', 'team'], how='left').merge(
        teams.drop(columns=['opp', 'gameday', 'home_score']), on=['season', 'week', 'team'], how='left')
    p['cs'] = p.carries / p.tc.where(p.tc > 0)
    p['ypc'] = p.rushing_yards / p.carries.where(p.carries > 0)
    p['ypa'] = p.passing_yards / p.attempts.where(p.attempts > 9)
    p['adot'] = p.passing_air_yards / p.attempts.where(p.attempts > 9)
    p = p.sort_values(['player_id', 'season', 'week']).reset_index(drop=True)
    p['starter'] = (p.qb == p.player_id).astype(int)
    own = (p.position != 'QB') | (p.starter == 1)   # quarterback averages use starts only
    for c, halves in {'carries': (1.5, 5), 'cs': (1.5, 5), 'rushing_yards': (3, 8), 'ypc': (12,), 'offense_pct': (1.5, 5), 'targets': (4,),
                      'passing_yards': (3, 10), 'attempts': (3, 8), 'ypa': (12,), 'adot': (8,), 'sacks_suffered': (8,)}.items():
        s = p[c].where(own).astype(float)
        for h in halves:
            p[f'{c}_e{h}'] = _ew(s, p.player_id, h)
    g = p.groupby('player_id')
    p['last_c'] = g.carries.shift(); p['last_snap'] = g.offense_pct.shift(); p['n'] = g.cumcount()
    p['n_season'] = p.groupby(['player_id', 'season']).cumcount()
    p['sd_ry'] = g.rushing_yards.transform(lambda s: s.shift().rolling(8, min_periods=3).std())
    p['newteam'] = (g.team.shift() != p.team).astype(int)
    p['t'] = p.season * 18 + p.week
    p['gap'] = (p.t - p.groupby('player_id').t.shift()).clip(upper=20)
    inj = data['injuries'].drop_duplicates(['season', 'week', 'gsis_id'], keep='last').rename(columns={'gsis_id': 'player_id'})
    p = p.merge(inj, on=['season', 'week', 'player_id'], how='left')
    p['quest'] = (p.report_status == 'Questionable').astype(int)
    p['limited'] = p.practice_status.fillna('').str.contains('Limited|Did Not').astype(int)
    p['is_qb'] = (p.position == 'QB').astype(int)
    p = p.merge(off, on=['season', 'week', 'team'], how='left').merge(dfn, on=['season', 'week', 'opp'], how='left')
    p = p.merge(backfield(data, p, teams, inj), on=['season', 'week', 'player_id'], how='left')
    rb = p[p.position == 'RB'].groupby(['season', 'week', 'team'], as_index=False).carries.sum().sort_values(['season', 'week']).reset_index(drop=True)
    rb['rbc'] = _ew(rb.carries, rb.team, 6)
    p = p.merge(rb.drop(columns='carries'), on=['season', 'week', 'team'], how='left')
    p['exp_c'] = p.share * p.rbc
    return p.sort_values(['t', 'player_id']).reset_index(drop=True)


def rosters_by_week(data, teams):
    """Weekly rosters; a week whose roster is not posted yet uses the latest one."""
    r = data['rosters'].drop_duplicates(['season', 'week', 'gsis_id'])
    want = teams[teams.season.isin(r.season.unique())][['season', 'week', 'team']]
    last = r.groupby('season').week.max()
    ahead = want[want.week > want.season.map(last)]
    ahead = ahead[ahead.week == ahead.groupby('season').week.transform('min')]
    if len(ahead):
        prev = r[r.week == r.season.map(last)].drop(columns='week').merge(ahead, on=['season', 'team'])
        r = pd.concat([r, prev], ignore_index=True)
    return r


def depth_rank(data, teams, spots):
    """Depth-chart rank as published before game day."""
    d = data['depth']; d = d[d.spot.isin(spots)]; weekly = d[d.season > 0]; dated = d[d.season == 0]
    parts = [weekly[['season', 'week', 'gsis_id', 'dep']]]
    if len(dated):
        days = dated[['team', 'day']].drop_duplicates().assign(d=lambda z: pd.to_datetime(z.day)).sort_values('d')
        w = teams[teams.season.isin(data['rosters'].season.unique()) & ~teams.season.isin(weekly.season.unique())]
        w = w[['season', 'week', 'team', 'gameday']].assign(g=lambda z: pd.to_datetime(z.gameday)).sort_values('g')
        m = pd.merge_asof(w, days, left_on='g', right_on='d', by='team', allow_exact_matches=False)
        parts.append(m[['season', 'week', 'team', 'day']].merge(dated[['team', 'day', 'gsis_id', 'dep']], on=['team', 'day'])[['season', 'week', 'gsis_id', 'dep']])
    return pd.concat(parts).groupby(['season', 'week', 'gsis_id'], as_index=False).dep.min().rename(columns={'gsis_id': 'player_id'})


def backfield(data, p, teams, inj):
    """How recent carries split among the backs who are available this week, and the depth-chart rank."""
    h = p[(p.position == 'RB') & ~p.upcoming][['player_id', 't', 'cs']].sort_values('t')
    h = h.assign(recent=h.groupby('player_id').cs.transform(lambda s: s.ewm(halflife=2).mean())).rename(columns={'t': 't0'})
    r = rosters_by_week(data, teams); r = r[(r.position == 'RB') & r.status.isin(['ACT', 'INA'])]
    a = r.rename(columns={'gsis_id': 'player_id'})[['season', 'week', 'team', 'player_id']]
    a = a.merge(inj[['season', 'week', 'player_id', 'report_status']], on=['season', 'week', 'player_id'], how='left')
    a = a[~a.report_status.isin(['Out', 'Doubtful'])].assign(t=lambda z: z.season * 18 + z.week).sort_values('t')
    a = pd.merge_asof(a, h[['player_id', 't0', 'recent']], left_on='t', right_on='t0', by='player_id', allow_exact_matches=False)
    a['recent'] = a.recent.where(a.t - a.t0 <= 18).fillna(0.05)
    a = a.merge(depth_rank(data, teams, ['RB']), on=['season', 'week', 'player_id'], how='left')
    a['dep'] = a.dep.clip(upper=4)
    k = a.groupby(['season', 'week', 'team'])
    total = k.recent.transform('sum'); a['n_act'] = k.recent.transform('size')
    a['room'] = total - a.recent; a['share'] = a.recent / total.clip(lower=0.05)
    top = k.recent.transform('max'); second = k.recent.transform(lambda s: s.nlargest(2).iloc[-1] if len(s) > 1 else 0.0)
    a['room_max'] = np.where(a.recent == top, second, top)
    return a.drop_duplicates(['season', 'week', 'player_id'])[['season', 'week', 'player_id', 'room', 'share', 'room_max', 'dep', 'n_act']]


# ----------------------------------------------------------------- model
def eligible(p, stat):
    pos = p.position.isin(['QB', 'RB', 'FB']) if stat == 'rushing_yards' else p.position == 'QB'
    return p[pos & ((p.position != 'QB') | (p.starter == 1)) & (p.n >= MIN_GAMES)]


def fit_columns(rows, stat, columns):
    m = make_pipeline(SimpleImputer(keep_empty_features=True), StandardScaler(), RidgeCV(np.logspace(0, 4, 9)))
    return m.fit(rows[columns].astype(float), rows[stat].astype(float))


def predict(train, rows, stat):
    return fit_columns(train, stat, FEATURES[stat]).predict(rows[FEATURES[stat]].astype(float))


def past_predictions(d, stat, season, weekly_from, predict=predict):
    """Out-of-sample predictions: each one comes from a fit on earlier games only."""
    first, out = int(d.season.min()), []
    for s in range(first + 1, season + 1):
        for w in ([None] if s < weekly_from else sorted(d[d.season == s].week.unique())):
            te = d[(d.season == s) & ((d.week == w) if w is not None else True)]
            tr = d[d.season < s] if w is None else d[d.t < s * 18 + w]
            if len(te) and len(tr) > 60:
                out.append(te.assign(pred=predict(tr, te, stat)))
    return pd.concat(out).dropna(subset=['pred'])


def build(data, games, season, week, today):
    import nfl_receiving as rec   # here, not at the top: that module uses this one
    models, evaluation, tables = {}, [], {}
    for stat in (*FEATURES, *RECEIVING):
        m = rec if stat in RECEIVING else None
        rows, feats, elig, pred = (m.upcoming_rows, m.features, m.eligible, m.predict) if m else (upcoming_rows, features, eligible, predict)
        if m not in tables:
            tables[m] = feats(data, games, rows(data, by_team(games), season, week, today) if week else None)
        d = elig(tables[m], stat)
        past = d[~d.upcoming & d[stat].notna()]
        if week:
            past = past[past.t < season * 18 + week]
        oos = past_predictions(past, stat, season, season, pred)
        l5 = past.sort_values('t').groupby('player_id')[stat].transform(lambda s: s.shift().rolling(5, min_periods=1).mean())
        ev = oos.assign(l5=l5.reindex(oos.index)).dropna(subset=['l5']); ev = ev[ev.season >= season - 1]
        for group, e in (ev.groupby('pos') if m else [(None, ev)]):
            evaluation.append(dict(metric=stat, **({'group': group} if group else {}), n=len(e), mae=float((e.pred - e[stat]).abs().mean()), baseline_mae=float((e.l5 - e[stat]).abs().mean())))
        order = oos.sort_values('pred')
        players = []
        nxt = d[d.upcoming & (rec.covered(d, stat) if m else True)]
        if len(nxt):
            est = pred(past, nxt, stat)
            played = past.sort_values('t').groupby('player_id')
            for r, e in zip(nxt.itertuples(), est):
                if r.player_id not in played.groups:
                    continue
                h = played.get_group(r.player_id)
                players.append(dict(id=r.player_id, name=r.player_display_name, position=r.position, team=r.team, opponent=r.opp, estimate=round(max(float(e), 0.0), 2),
                                    last5=round(float(h[stat].tail(5).mean()), 2), last_season=int(h.season.iloc[-1]), last_week=int(h.week.iloc[-1])))
        models[stat] = dict(pred=[round(float(v), 2) for v in order.pred], resid=[round(float(v), 2) for v in (order[stat] - order.pred)],
                            players=sorted(players, key=lambda x: -x['estimate']))
    done = data['stats']; done = done[done.season == done.season.max()]
    return dict(schema_version=1, data_through=f'{int(done.season.max())} week {int(done.week.max())}', generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), season=season, week=week, evaluation=evaluation, models=models,
                note='Assumes the player plays. Built from recent games, active roster, depth chart, injury report, opponent, spread and total. '
                     'Game-day inactives are not included.')


def validate(d):
    if d.get('schema_version') != 1 or not d.get('season'):
        raise ValueError('Missing NFL yards metadata')
    stats = (*FEATURES, *RECEIVING)
    for k in stats:
        m = d['models'][k]
        if len(m['pred']) < 300 or len(m['pred']) != len(m['resid']):
            raise ValueError(f'Too little history for {k}')
        if d['week'] and not m['players']:
            raise ValueError(f'No {k} projections for week {d["week"]}')
        if any(not math.isfinite(x['estimate']) or not 0 <= x['estimate'] < 500 for x in m['players']):
            raise ValueError(f'{k} projection out of range')
    return {'season': d['season'], 'week': d['week'], 'data_through': d['data_through'], 'projects': f"{d['season']} week {d['week']}" if d['week'] else None,
            'projections': {k: len(d['models'][k]['players']) for k in stats}}


def overrides(d, season, week):
    """{stat: {player id: projection}} for one week; empty when the file is missing or for another week."""
    if not d or d.get('schema_version') != 1 or d.get('season') != season or not week or d.get('week') != week:
        return {}
    return {k: {x['id']: x for x in m['players']} for k, m in d['models'].items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--output', type=Path, default=ROOT / 'nfl_yards_results.json')
    a = ap.parse_args()
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    today = (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()
    games = load_games(cache, a.offline)
    season = current_season(games, today)
    out = build(load(season, cache, a.offline), games, season, next_week(games, season, today), today)
    validate(out)
    tmp = a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(out, allow_nan=False)); tmp.replace(a.output)
    print(f"Saved {a.output}: {out['season']} week {out['week']}", json.dumps(out['evaluation']))


if __name__ == '__main__':
    main()
