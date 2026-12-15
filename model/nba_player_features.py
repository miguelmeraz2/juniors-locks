"""Leakage-safe NBA player feature construction (v0.21.1).

Every feature for a player-game row is computed from games played on strictly
earlier dates.  A player appears at most once per date, so per-player
``shift(1)`` windows are prior-date windows.  Team and opponent context uses
team-game totals aggregated from the same player logs, also shifted by one
team game and then joined by date so that same-day games never leak.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Single-stat targets that are modelled directly.  Combos are sums of these.
BASE_STATS = ['pts', 'reb', 'ast', 'fg3m', 'stl', 'blk', 'min']
COMBOS = {'pra': ('pts', 'reb', 'ast'), 'pr': ('pts', 'reb'), 'pa': ('pts', 'ast'), 'ra': ('reb', 'ast')}
TARGETS = BASE_STATS + list(COMBOS)
LABELS = {'pts': 'Points', 'reb': 'Rebounds', 'ast': 'Assists', 'fg3m': '3-pointers made', 'stl': 'Steals',
          'blk': 'Blocks', 'min': 'Minutes', 'pra': 'Pts + Reb + Ast', 'pr': 'Pts + Reb', 'pa': 'Pts + Ast',
          'ra': 'Reb + Ast'}
WINDOWS = (3, 5, 10, 20)
EWM_HALFLIFE = 8          # games, carried across seasons
OPP_WINDOW = 15           # opponent team games
MIN_PRIOR_GAMES = 5       # eligibility for evaluation and forecasting
RAW = ['min', 'pts', 'reb', 'ast', 'stl', 'blk', 'fg3m', 'fga', 'fta', 'oreb', 'tov']


def load_logs(players_result: dict) -> pd.DataFrame:
    """Flatten nba_players_results.json into one row per player-game."""
    rows = []
    for p in players_result['players']:
        for r in p['logs']:
            rows.append({'player_id': str(p['id']), 'name': p['name'], 'season': int(r['season']), 'date': r['date'],
                         'game_id': str(r['game_id']), 'team': r['team'], 'matchup': r['matchup'],
                         **{k: r.get(k) for k in RAW}})
    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError('No player records')
    df['date'] = pd.to_datetime(df['date'], errors='raise')
    for k in RAW:
        df[k] = pd.to_numeric(df[k], errors='coerce')
    df = df.dropna(subset=['min', 'pts', 'reb', 'ast', 'stl', 'blk', 'fg3m'])
    if df.duplicated(['player_id', 'game_id']).any():
        raise ValueError('Duplicate player-game rows')
    if df.duplicated(['player_id', 'date']).any():
        raise ValueError('Player has two records on one date; prior-date windows would be ambiguous')
    m = df['matchup'].str.extract(r'^(?P<own>\S+)\s+(?P<sep>vs\.|@)\s+(?P<opp>\S+)$')
    if m['opp'].isna().any():
        raise ValueError('Unparseable matchup strings')
    df['home'] = (m['sep'] == 'vs.').astype(float)
    df['opp'] = m['opp']
    for name, parts in COMBOS.items():
        df[name] = df[list(parts)].sum(axis=1)
    return df.sort_values(['date', 'game_id', 'player_id']).reset_index(drop=True)


TEAM_STATS = ['pts', 'reb', 'ast', 'fg3m', 'stl', 'blk']


def team_games(df: pd.DataFrame) -> pd.DataFrame:
    """Team-game totals with opponent allowances and estimated pace (real games only)."""
    stats = TEAM_STATS
    if 'is_next' in df:
        df = df[~df['is_next']]
    t = df.groupby(['game_id', 'date', 'team', 'opp'], as_index=False)[stats + ['fga', 'fta', 'oreb', 'tov']].sum()
    t['poss'] = t.fga + .44 * t.fta - t.oreb + t.tov
    opp = t[['game_id', 'team'] + stats + ['poss']].rename(columns={'team': 'opp', **{k: 'allowed_' + k for k in stats}, 'poss': 'opp_poss'})
    t = t.merge(opp, on=['game_id', 'opp'], how='inner')
    t['pace'] = (t.poss + t.opp_poss) / 2
    return t.sort_values(['team', 'date']).reset_index(drop=True)


CONTEXT_COLS = ['allowed_' + k for k in TEAM_STATS] + ['pace']


def team_context(df: pd.DataFrame) -> pd.DataFrame:
    """Prior-game team pace and opponent allowances, keyed by (team, date, game)."""
    t = team_games(df)
    cols = CONTEXT_COLS
    g = t.groupby('team')[cols]
    rolled = g.transform(lambda s: s.shift(1).rolling(OPP_WINDOW, min_periods=5).mean())
    t[[c + '_r' for c in cols]] = rolled.values
    t['team_game_no'] = t.groupby('team').cumcount()
    # League reference uses team-games on strictly earlier dates.
    daily = t.groupby('date')[cols].agg(['sum', 'count'])
    league = {}
    for c in cols:
        s = daily[(c, 'sum')].cumsum().shift(1)
        n = daily[(c, 'count')].cumsum().shift(1)
        league[c] = s / n
    league = pd.DataFrame(league)
    t = t.join(league.add_prefix('league_'), on='date')
    out = t[['team', 'date', 'game_id', 'team_game_no']].copy()
    for c in cols:
        out[c + '_factor'] = t[c + '_r'] / t['league_' + c]
    return out


def current_team_state(df: pd.DataFrame) -> dict:
    """Team factors as of the latest completed date, for upcoming games."""
    t = team_games(df)
    league = t[CONTEXT_COLS].mean()
    out = {}
    for team, g in t.groupby('team'):
        last = g.tail(OPP_WINDOW)
        if len(last) < 5:
            continue
        out[team] = {'games': int(len(g)), 'last_date': g['date'].max().strftime('%Y-%m-%d'),
                     'team_game_no': int(len(g) - 1),
                     **{c + '_factor': float(last[c].mean() / league[c]) for c in CONTEXT_COLS}}
    return out


def build_features(df: pd.DataFrame, team_state: dict | None = None) -> pd.DataFrame:
    """Return df with feature columns.  Rows lacking history have NaN features.

    Rows flagged ``is_next`` are synthetic upcoming appearances: their player
    features come from earlier rows only, their own-team context comes from
    ``team_state`` and game context (opponent, venue, rest) is left missing
    for the caller to supply.
    """
    df = df.sort_values(['player_id', 'date']).reset_index(drop=True)
    g = df.groupby('player_id', sort=False)
    feats = {}
    stats = ['min', 'pts', 'reb', 'ast', 'fg3m', 'stl', 'blk'] + list(COMBOS)
    prev = {k: g[k].shift(1) for k in stats}
    for k in stats:
        p = prev[k]
        pg = p.groupby(df['player_id'], sort=False)
        for w in WINDOWS:
            feats[f'{k}_l{w}'] = pg.transform(lambda s, w=w: s.rolling(w, min_periods=1).mean())
        feats[f'{k}_ewm'] = pg.transform(lambda s: s.ewm(halflife=EWM_HALFLIFE, ignore_na=True).mean())
        feats[f'{k}_sd10'] = pg.transform(lambda s: s.rolling(10, min_periods=3).std())
        season_key = df['player_id'] + '|' + df['season'].astype(str)
        sprev = df.groupby(season_key, sort=False)[k].shift(1)
        feats[f'{k}_season'] = sprev.groupby(season_key, sort=False).transform(lambda s: s.expanding().mean())
    # Per-minute rates from summed counts (robust to short-minute games).
    mprev = prev['min']
    for k in ['pts', 'reb', 'ast', 'fg3m', 'stl', 'blk']:
        for w in (10, 20):
            num = prev[k].groupby(df['player_id'], sort=False).transform(lambda s, w=w: s.rolling(w, min_periods=1).sum())
            den = mprev.groupby(df['player_id'], sort=False).transform(lambda s, w=w: s.rolling(w, min_periods=1).sum())
            feats[f'{k}_rate{w}'] = num / den.where(den > 0)
        num = prev[k].groupby(df['player_id'], sort=False).transform(lambda s: s.ewm(halflife=12, ignore_na=True).mean())
        den = mprev.groupby(df['player_id'], sort=False).transform(lambda s: s.ewm(halflife=12, ignore_na=True).mean())
        feats[f'{k}_rate_ewm'] = num / den.where(den > 0)
    f = pd.DataFrame(feats, index=df.index)
    df = pd.concat([df, f], axis=1)
    df['prior_games'] = g.cumcount()
    df['season_games'] = df.groupby(['player_id', 'season']).cumcount()
    last_date = g['date'].shift(1)
    rest = (df['date'] - last_date).dt.days
    df['rest_days'] = rest.clip(upper=10).fillna(10)
    df['b2b'] = (rest == 1).astype(float)
    df['team_changed'] = (g['team'].shift(1).ne(df['team']) & g['team'].shift(1).notna()).astype(float)
    df['role_trend'] = df['min_l3'] - df['min_l20']
    # Team context and games missed since last appearance (availability signal).
    tc = team_context(df)
    df = df.merge(tc, on=['team', 'date', 'game_id'], how='left')
    opp_tc = tc.rename(columns={'team': 'opp'}).drop(columns=['team_game_no'])
    opp_tc = opp_tc.rename(columns={c: 'opp_' + c for c in opp_tc.columns if c.endswith('_factor')})
    df = df.merge(opp_tc, on=['opp', 'date', 'game_id'], how='left')
    df = df.sort_values(['player_id', 'date']).reset_index(drop=True)
    if 'is_next' in df and df['is_next'].any():
        nxt = df['is_next']
        state = team_state or {}
        df.loc[nxt, 'team_game_no'] = df.loc[nxt, 'team'].map(lambda t: state.get(t, {}).get('team_game_no', np.nan) + 1)
        df.loc[nxt, 'pace_factor'] = df.loc[nxt, 'team'].map(lambda t: state.get(t, {}).get('pace_factor', np.nan))
    prev_team_no = df.groupby('player_id')['team_game_no'].shift(1)
    same_team = df.groupby('player_id')['team'].shift(1).eq(df['team'])
    missed = (df['team_game_no'] - prev_team_no - 1).where(same_team)
    df['games_missed'] = missed.clip(lower=0, upper=20).fillna(0)
    df['returning'] = (df['games_missed'] >= 3).astype(float)
    return df


def feature_columns(target: str) -> list[str]:
    """Features for one base target.  Opponent factors use the target's allowance."""
    cols = [f'{target}_l{w}' for w in WINDOWS] + [f'{target}_ewm', f'{target}_sd10', f'{target}_season']
    if target != 'min':
        cols += [f'{target}_rate10', f'{target}_rate20', f'{target}_rate_ewm', 'structural_' + target]
        cols += [f'opp_allowed_{target}_factor']
    cols += [f'min_l{w}' for w in WINDOWS] + ['min_ewm', 'min_sd10', 'min_season', 'role_trend']
    cols += ['home', 'rest_days', 'b2b', 'team_changed', 'games_missed', 'returning', 'prior_games', 'season_games',
             'pace_factor', 'opp_pace_factor']
    return list(dict.fromkeys(cols))


def add_structural(df: pd.DataFrame) -> pd.DataFrame:
    """Minutes x rate x opponent prior baseline; also used as a model input."""
    exp_min = df['min_ewm']
    for k in ['pts', 'reb', 'ast', 'fg3m', 'stl', 'blk']:
        # Opponent allowance already reflects opponent pace, so pace is not applied twice.
        opp = df[f'opp_allowed_{k}_factor'].fillna(1.0).clip(.8, 1.25)
        df['structural_' + k] = exp_min * df[f'{k}_rate_ewm'] * opp
    return df


def append_next_rows(df: pd.DataFrame, players: list[str]) -> pd.DataFrame:
    """Append one synthetic upcoming row per player (last recorded team)."""
    last = df[df['player_id'].isin(players)].sort_values('date').groupby('player_id').tail(1)
    nxt = last[['player_id', 'name', 'season', 'team']].copy()
    nxt['date'] = df['date'].max() + pd.Timedelta(days=1)
    nxt['game_id'] = 'NEXT'
    nxt['matchup'] = ''
    nxt['opp'] = ''
    nxt['home'] = np.nan
    nxt['is_next'] = True
    out = pd.concat([df.assign(is_next=False), nxt], ignore_index=True)
    return out.sort_values(['date', 'game_id', 'player_id']).reset_index(drop=True)
