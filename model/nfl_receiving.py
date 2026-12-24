"""NFL receiving yards and receptions for the coming week, by position.

Replaces the box-score-only estimate, which pooled every offensive position. Chosen on 2023-2025 and
scored once on 2026 weeks 1-15: a smaller average miss than the old model and than a last-five average.
Tight end receptions did not clearly beat the old model, so they keep it (see FITS).

Same rule as nfl_yards.py, which runs this file: earlier games only, plus what is public before kickoff.
"""
import numpy as np
import pandas as pd

import nfl_yards as base

POSITIONS = ('WR', 'TE', 'RB')     # fullbacks count as RB
FORM = ['targets_e1.5', 'targets_e4', 'targets_e10', 'receptions_e3', 'receptions_e8', 'receiving_yards_e3', 'receiving_yards_e8', 'ypt_e14', 'cr_e14',
        'adot_e8', 'yac_e12', 'last_tg', 'n', 'n_season', 'sd_y', 'receiving_first_downs_e8']
ROLE = ['ts_e1.5', 'ts_e4', 'ts_e10', 'ays_e5', 'offense_pct_e1.5', 'offense_pct_e5', 'last_snap', 'tps_e6', 'gap', 'newteam', 'carries_e3',
        'room', 'share', 'room_pos', 'rk', 'rk_pos', 'n_act', 'dep', 'exp_t', 'exp_y', 'exp_r', 'quest', 'limited']
GAME = ['q_ypa', 'q_epa', 'q_cmp', 'q_n', 'qbchg', 'targets_dp', 'receptions_dp', 'receiving_yards_dp', 'ta_d', 'tpy_d', 'ypa_d',
        'ta_o', 'tpy_o', 'ypa_o', 'pr_o'] + base.LINE
COLUMNS = FORM + ROLE + GAME
# One fit per entry: (positions projected, positions it learns from). Receivers get their own yards model;
# elsewhere a shared fit that knows the position was just as accurate, so it stays shared.
FITS = {'receiving_yards': [(('WR',), ('WR',)), (('TE', 'RB'), POSITIONS)],
        'receptions': [(('WR', 'RB'), POSITIONS)]}


def upcoming_rows(data, teams, season, week, today):
    """One empty row per receiver, tight end and back on the roster, for games still to play."""
    return base.roster_rows(data, teams, season, week, today, lambda r: r.position.isin(['WR', 'TE', 'RB', 'FB']))


def features(data, games, upcoming=None):
    teams = base.by_team(games)
    p = data['stats'].assign(upcoming=False)
    if upcoming is not None and len(upcoming):
        p = pd.concat([p, upcoming], ignore_index=True)
    p = p.rename(columns={'opponent_team': 'opp'})
    p['pos'] = p.position.replace({'FB': 'RB'}); p['t'] = p.season * 18 + p.week
    p['k'] = p.player_display_name.map(base.norm)
    sn = data['snaps'].assign(k=data['snaps'].player.map(base.norm)).drop_duplicates(['season', 'week', 'team', 'k'])
    p = p.merge(sn[['season', 'week', 'team', 'k', 'offense_pct', 'offense_snaps']], on=['season', 'week', 'team', 'k'], how='left')
    played = p[~p.upcoming]
    ew = base._ew

    # team passing volume, and what each defence allows overall and to each position
    t = played.groupby(['season', 'week', 'team'], as_index=False).agg(ta=('attempts', 'sum'), tg=('targets', 'sum'), tpy=('passing_yards', 'sum'),
                                                                     tay=('receiving_air_yards', 'sum'), tsk=('sacks_suffered', 'sum'), tc=('carries', 'sum'))
    sched = teams[['season', 'week', 'team', 'opp']]
    t = sched.merge(t, on=['season', 'week', 'team'], how='left').sort_values(['season', 'week', 'team']).reset_index(drop=True)
    t['ypa'] = t.tpy / t.ta.where(t.ta > 0); plays = t.ta + t.tsk + t.tc; t['pr'] = (t.ta + t.tsk) / plays.where(plays > 0)
    for c in ('ta', 'tpy', 'ypa', 'pr'):
        t[c + '_o'] = ew(t[c], t.team, 5)
    for c in ('ta', 'tpy', 'ypa'):
        t[c + '_d'] = ew(t[c], t.opp, 7)
    allowed = played[played.pos.isin(POSITIONS)].groupby(['season', 'week', 'opp', 'pos'], as_index=False)[['targets', 'receptions', 'receiving_yards']].sum()
    every = sched[['season', 'week', 'opp']].merge(pd.DataFrame({'pos': POSITIONS}), how='cross')
    allowed = every.merge(allowed, on=['season', 'week', 'opp', 'pos'], how='left').sort_values(['season', 'week', 'opp', 'pos']).reset_index(drop=True)
    for c in ('targets', 'receptions', 'receiving_yards'):
        allowed[c + '_dp'] = ew(allowed[c], [allowed.opp, allowed.pos], 8)

    p = p.merge(t[['season', 'week', 'team', 'tg', 'tay', 'ta_o', 'tpy_o', 'ypa_o', 'pr_o']], on=['season', 'week', 'team'], how='left')
    p = p.merge(t[['season', 'week', 'opp', 'ta_d', 'tpy_d', 'ypa_d']], on=['season', 'week', 'opp'], how='left')
    p = p.merge(allowed[['season', 'week', 'opp', 'pos', 'targets_dp', 'receptions_dp', 'receiving_yards_dp']], on=['season', 'week', 'opp', 'pos'], how='left')
    p = p.merge(teams.drop(columns=['opp', 'gameday', 'home_score', 'qb']), on=['season', 'week', 'team'], how='left')
    p = p.merge(quarterbacks(played, teams), on=['season', 'week', 'team'], how='left')

    # the player's own recent games
    p['ts'] = p.targets / p.tg.where(p.tg > 0); p['ays'] = p.receiving_air_yards / p.tay.where(p.tay > 50)
    tg = p.targets.where(p.targets > 0)
    p['ypt'] = p.receiving_yards / tg; p['cr'] = p.receptions / tg; p['adot'] = p.receiving_air_yards / tg
    p['yac'] = p.receiving_yards_after_catch / p.receptions.where(p.receptions > 0)
    p['tps'] = p.targets / p.offense_snaps.where(p.offense_snaps > 5)
    p = p.sort_values(['player_id', 't']).reset_index(drop=True)
    for c, halves in {'targets': (1.5, 4, 10), 'receptions': (3, 8), 'receiving_yards': (3, 8), 'ts': (1.5, 4, 10), 'ays': (5,), 'offense_pct': (1.5, 5),
                      'ypt': (14,), 'cr': (14,), 'adot': (8,), 'yac': (12,), 'tps': (6,), 'carries': (3,), 'receiving_first_downs': (8,)}.items():
        for h in halves:
            p[f'{c}_e{h}'] = ew(p[c].astype(float), p.player_id, h)
    g = p.groupby('player_id')
    p['last_tg'] = g.targets.shift(); p['last_snap'] = g.offense_pct.shift(); p['n'] = g.cumcount()
    p['n_season'] = p.groupby(['player_id', 'season']).cumcount()
    p['newteam'] = (g.team.shift() != p.team).astype(int); p['gap'] = (p.t - g.t.shift()).clip(upper=20)
    p['sd_y'] = g.receiving_yards.transform(lambda s: s.shift().rolling(8, min_periods=3).std())
    inj = data['injuries'].drop_duplicates(['season', 'week', 'gsis_id'], keep='last').rename(columns={'gsis_id': 'player_id'})
    p = p.merge(inj, on=['season', 'week', 'player_id'], how='left')
    p['quest'] = (p.report_status == 'Questionable').astype(int)
    p['limited'] = p.practice_status.fillna('').str.contains('Limited|Did Not').astype(int)
    p = p.merge(target_split(data, p, teams, inj), on=['season', 'week', 'player_id'], how='left')
    p['exp_t'] = p.share * p.ta_o; p['exp_y'] = p.exp_t * p['ypt_e14']; p['exp_r'] = p.exp_t * p['cr_e14']
    for q in POSITIONS:
        p['is_' + q] = (p.pos == q).astype(int)
    return p.sort_values(['t', 'player_id']).reset_index(drop=True)


def quarterbacks(played, teams):
    """Recent form of each team's listed starter, and whether the starter changed."""
    q = played[(played.position == 'QB') & (played.attempts > 9)].sort_values('t')
    form = pd.DataFrame(dict(player_id=q.player_id, t=q.t, q_ypa=q.passing_yards / q.attempts, q_epa=q.passing_epa / (q.attempts + q.sacks_suffered), q_cmp=q.completions / q.attempts))
    for c in ('q_ypa', 'q_epa', 'q_cmp'):
        form[c] = form.groupby('player_id')[c].transform(lambda v: v.ewm(halflife=8).mean())
    form['q_n'] = form.groupby('player_id').cumcount() + 1
    s = teams[['season', 'week', 'team', 'qb']].dropna().assign(t=lambda z: z.season * 18 + z.week).sort_values('t')
    s = pd.merge_asof(s, form, on='t', left_by='qb', right_by='player_id', allow_exact_matches=False) if len(form) else s.assign(q_ypa=np.nan, q_epa=np.nan, q_cmp=np.nan, q_n=np.nan)
    s = s.sort_values('t', kind='stable'); s['qbchg'] = (s.groupby('team').qb.shift() != s.qb).astype(int)
    s['q_n'] = s.q_n.fillna(0).clip(upper=30)
    return s[['season', 'week', 'team', 'q_ypa', 'q_epa', 'q_cmp', 'q_n', 'qbchg']]


def target_split(data, p, teams, inj):
    """How recent targets split among the players available this week, and the depth-chart rank."""
    h = p[p.pos.isin(POSITIONS) & ~p.upcoming][['player_id', 't', 'ts']].sort_values('t')
    h = h.assign(recent=h.groupby('player_id').ts.transform(lambda s: s.ewm(halflife=3).mean())).rename(columns={'t': 't0'}).drop(columns='ts')
    r = base.rosters_by_week(data, teams); r = r[r.position.isin(['WR', 'TE', 'RB', 'FB']) & r.status.isin(['ACT', 'INA'])]
    a = r.assign(pos=r.position.replace({'FB': 'RB'})).rename(columns={'gsis_id': 'player_id'})[['season', 'week', 'team', 'pos', 'player_id']]
    a = a.merge(inj[['season', 'week', 'player_id', 'report_status']], on=['season', 'week', 'player_id'], how='left')
    a = a[~a.report_status.isin(['Out', 'Doubtful'])].assign(t=lambda z: z.season * 18 + z.week).sort_values(['t', 'player_id'])
    a = pd.merge_asof(a, h, left_on='t', right_on='t0', by='player_id', allow_exact_matches=False)
    a['recent'] = a.recent.where(a.t - a.t0 <= 18).fillna(0.02)
    a = a.merge(base.depth_rank(data, teams, POSITIONS), on=['season', 'week', 'player_id'], how='left'); a['dep'] = a.dep.clip(upper=5)
    k, kp = a.groupby(['season', 'week', 'team']), a.groupby(['season', 'week', 'team', 'pos'])
    total = k.recent.transform('sum')
    a['room'] = total - a.recent; a['share'] = a.recent / total.clip(lower=0.1); a['room_pos'] = kp.recent.transform('sum') - a.recent
    a['rk'] = k.recent.rank(ascending=False, method='first'); a['rk_pos'] = kp.recent.rank(ascending=False, method='first'); a['n_act'] = kp.recent.transform('size')
    return a.drop_duplicates(['season', 'week', 'player_id'])[['season', 'week', 'player_id', 'room', 'share', 'room_pos', 'rk', 'rk_pos', 'n_act', 'dep']]


# ----------------------------------------------------------------- model
def eligible(p, stat):
    """Rows this stat's fits may learn from; covered() says which of them are projected."""
    return p[p.pos.isin(POSITIONS) & (p.n >= base.MIN_GAMES)]


def covered(d, stat):
    return d.pos.isin([q for who, _ in FITS[stat] for q in who])


def predict(train, rows, stat):
    out = pd.Series(np.nan, index=rows.index)
    for who, learn in FITS[stat]:
        te = rows.pos.isin(who)
        if te.any():
            cols = COLUMNS + (['is_' + q for q in learn] if len(learn) > 1 else [])
            out[te] = base.fit_columns(train[train.pos.isin(learn)], stat, cols).predict(rows.loc[te, cols].astype(float))
    return out.clip(lower=0)
