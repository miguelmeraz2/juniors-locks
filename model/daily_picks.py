"""Daily picks and Parlay of the day, priced on Kalshi.

What it does, in order:
 1. Downloads Kalshi's open markets (model/kalshi.py) and keeps those for the
    target date that the site has a model for.
 2. NFL sides and totals: reads the NFL game model (nfl_model.py), which forecasts
    each week since 2022 only from the games before it, then
    fits how much of the gap between model and closing line is worth keeping
    (w). The published probability is the line moved w of the way towards the
    model, with that walk-forward error distribution around it. w is fitted,
    not chosen, and it is small because the closing line has been more
    accurate than the model every season.
 3. NFL player props: the site's player forecast (Ridge on recent games), with
    season-forward residuals around it. No historical prop prices exist in the
    data, so the model is blended with Kalshi's own price at a fixed weight
    PROP_WEIGHT. That weight is an assumption and is reported as such.
 4. CDL: Kalshi's price is shown next to the CDL model for comparison only.
    A backtest over 277 matches found Kalshi more accurate, so CDL never
    enters the picks or the parlay.
 5. Edge = model probability - (Kalshi ask + taker fee). Picks are ranked by
    edge. The parlay picks the highest-probability legs that clear the edge
    floor, at most one leg per game (same-game correlation is not modelled).

Nothing here is guaranteed. A 5-leg parlay at 70% per leg hits about 17% of
the time; the combined probability shown is the product of the legs.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import kalshi  # noqa: E402
import nfl_yards  # noqa: E402

GAMES_URL = 'https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv'
INJURY_URL = 'https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{}.csv'
# v0.21.10: weights on our model vs Kalshi's price, fitted walk-forward on settled 2026 Kalshi markets
# (weeks 6-14: 11,471 prop markets, 4,489 side/total/moneyline markets). Kalshi's pre-kickoff price was
# more accurate than the model on both, and betting the old "edges" lost money after fees (props -4%,
# sides/totals -9% to -24%). The fitted weights were 0-0.15, so the model only nudges Kalshi's price.
PROP_WEIGHT = 0.10      # player props: weight on the player model
TEAM_WEIGHT = 0.10      # sides, totals, moneylines: weight on the line-based model
EDGE_FLOOR = -0.02      # parlay legs: model probability at least ask + fee - 2c
MAX_LEG_PRICE = 0.92    # legs above this add almost no payout
MIN_LEG_PRICE = 0.05
MIN_OPEN_INTEREST = 50  # contracts; thinner books are skipped
PARLAY_LEGS = 5         # most legs in a parlay
PARLAY_TARGET = (1.85, 2.30)   # v0.21.11: payout multiple (1 / product of asks), about 2x
ALT_TARGET = (2.70, 3.60)      # bigger-payout version, about 3x
PARLAY_PER_GAME = 3     # candidate legs kept per game when searching combinations
PICK_PRICE = (0.40, 0.60)  # v0.21.19: single picks priced 40-60c (+150 to -150; junior's rule, was 35-60c)
PICK_MIN_OI = 300         # single picks: contracts open
MIN_SIMILAR = 300     # past games with a similar line needed to price a side or total
KALSHI_LINE_GAP = 0.07  # Kalshi win price vs the sportsbook line's history
DISAGREE = 0.20      # model vs Kalshi gap beyond which a prop is treated as missing news
METRICS = ('passing_yards', 'rushing_yards', 'receiving_yards', 'receptions')
KEY_POS = {'QB', 'RB', 'WR', 'TE', 'T', 'G', 'C', 'CB', 'S', 'DE', 'DT', 'LB', 'OLB', 'ILB', 'K'}


# ----------------------------------------------------------------- helpers
def now_utc():
    return datetime.now(timezone.utc)


def norm_name(s: str) -> str:
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b\.?', '', s)
    return re.sub(r'[^a-z]', '', s)


def r4(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), 4)


def similar(frame: pd.DataFrame, line: float, windows) -> pd.DataFrame:
    """Past games whose closing line is near `line`, widening until there are enough."""
    near = frame.iloc[:0]
    for w in windows:
        near = frame[(frame.line - line).abs() <= w]
        if len(near) >= 300:
            break
    return near


def prob_above(center: float, resid: np.ndarray, strike: float) -> float:
    """P(center + resid > strike) with a +1/+2 smoothing so 0 and 1 never appear."""
    k = int(np.sum(center + resid > strike))
    return (k + 1) / (len(resid) + 2)


# ----------------------------------------------------------- NFL team model
def nfl_frame(csv: str | Path) -> pd.DataFrame:
    df = pd.read_csv(csv)
    df['gameday'] = pd.to_datetime(df.gameday, errors='raise')
    return df[(df.game_type == 'REG') & (df.season >= 2006)].drop_duplicates('game_id').copy()


def nfl_team_backtest(df: pd.DataFrame, results: Path = ROOT / 'nfl_results.json') -> dict:
    """The NFL game model's week-by-week forecasts of past games (nfl_model.py) next to the closing line,
    and its forecasts of coming games. Both are read from nfl_results.json, so every page shows one model."""
    model = json.loads(Path(results).read_text())
    if not model.get('walk_forward'):
        raise SystemExit('nfl_results.json was made by an older model. Refresh nfl-team first.')
    lines = df[df.home_score.notna() & df.spread_line.notna() & df.total_line.notna()].set_index('game_id')
    past = pd.DataFrame(model['walk_forward']).set_index('game_id').join(lines, how='inner', rsuffix='_model')
    bt = pd.DataFrame(dict(season=past.season.astype(int), pm=past.margin, pt=past.total, ref_m=past.spread_line, ref_t=past.total_line,
                           m=past.home_score - past.away_score, t=past.home_score + past.away_score)).reset_index(drop=True)

    def fit_w(target, pred, ref):
        x = (bt[pred] - bt[ref]).to_numpy(); y = (bt[target] - bt[ref]).to_numpy()
        w = float(np.dot(x, y) / np.dot(x, x))
        return min(max(w, 0.0), 1.0)

    # Out-of-sample check of the weight: fit w on earlier seasons only.
    folds = []
    for year in sorted(bt.season.unique())[1:]:
        past, cur = bt[bt.season < year], bt[bt.season == year]
        for target, pred, ref in (('m', 'pm', 'ref_m'), ('t', 'pt', 'ref_t')):
            x = (past[pred] - past[ref]).to_numpy(); y = (past[target] - past[ref]).to_numpy()
            w = min(max(float(np.dot(x, y) / np.dot(x, x)), 0), 1)
            blend = cur[ref] + w * (cur[pred] - cur[ref])
            folds.append(dict(season=int(year), target='margin' if target == 'm' else 'total', games=len(cur), w=r4(w),
                              mae_line=r4(np.mean(np.abs(cur[target] - cur[ref]))),
                              mae_model=r4(np.mean(np.abs(cur[target] - cur[pred]))),
                              mae_blend=r4(np.mean(np.abs(cur[target] - blend)))))
    wm, wt = fit_w('m', 'pm', 'ref_m'), fit_w('t', 'pt', 'ref_t')
    bm = bt.ref_m + wm * (bt.pm - bt.ref_m); btt = bt.ref_t + wt * (bt.pt - bt.ref_t)
    res_m = (bt.m - bm).to_numpy(); res_t = (bt.t - btt).to_numpy()
    # How often the side the model leans to covered the closing line (ties excluded).
    lean = []
    for th in (0, 2, 3, 4):
        sel = bt[np.abs(bt.pm - bt.ref_m) >= th]
        cov = np.sign(sel.m - sel.ref_m) == np.sign(sel.pm - sel.ref_m)
        push = sel.m == sel.ref_m
        n = int((~push).sum())
        lean.append(dict(min_gap=th, bets=n, wins=int((cov & ~push).sum()), hit_rate=r4((cov & ~push).sum() / n) if n else None))
    lean_t = []
    for th in (0, 2, 3, 4):
        sel = bt[np.abs(bt.pt - bt.ref_t) >= th]
        cov = np.sign(sel.t - sel.ref_t) == np.sign(sel.pt - sel.ref_t)
        push = sel.t == sel.ref_t
        n = int((~push).sum())
        lean_t.append(dict(min_gap=th, bets=n, wins=int((cov & ~push).sum()), hit_rate=r4((cov & ~push).sum() / n) if n else None))
    # Conditional history: what actually happened in past games with a similar
    # closing line. NFL margins cluster on 3 and 7, so the spread of outcomes
    # depends on the line itself; one pooled residual curve gets close games wrong.
    h = df[df.home_score.notna() & df.spread_line.notna()]
    hm = pd.DataFrame(dict(line=np.r_[h.spread_line, -h.spread_line], margin=np.r_[h.home_score - h.away_score, h.away_score - h.home_score]))
    ht = h[h.total_line.notna() & (h.season >= 2015)]
    ht = pd.DataFrame(dict(line=ht.total_line, total=ht.home_score + ht.away_score))
    names = ['off_epa', 'def_epa_allowed', 'off_success', 'def_success_allowed', 'dropback_epa', 'redzone_epa', 'games']
    preds = {f['game_id']: dict(home_margin=f['home_score'] - f['away_score'], total=f['home_score'] + f['away_score'],
                                home_pts=f['home_score'], away_pts=f['away_score'],
                                efficiency={side: {n: f['efficiency'][f'{side}_{n}'] for n in names} for side in ('home', 'away')})
             for f in model['forecasts']}
    return dict(hist_margin=hm, hist_total=ht, weights=dict(margin=wm, total=wt), resid_m=res_m, resid_t=res_t, games=len(bt), folds=folds,
                lean_spread=lean, lean_total=lean_t, preds=preds,
                seasons=[int(s) for s in sorted(bt.season.unique())])


# --------------------------------------------------------- NFL player props
def player_model(players: dict) -> dict:
    """Ridge forecasts like nfl_player_forecast.py plus season-forward residuals."""
    from nfl_player_forecast import features as pfeat
    seasons = sorted(c['season'] for c in players['coverage'])
    latest_season = max(seasons)
    out = {}
    for k in METRICS:
        rows, latest = [], {}
        for p in players['players']:
            logs = sorted(p['logs'], key=lambda r: (r['season'], r['week']))
            h, season = [], None
            for r in logs:
                if r['season'] != season:
                    h, season = [], r['season']
                x = pfeat(h, k)
                v = r.get(k)
                if x is not None and isinstance(v, (int, float)) and math.isfinite(v):
                    rows.append((season, x, float(v)))
                h.append(r)
            x = pfeat(h, k)
            if x is not None and season == latest_season:
                vals = [r[k] for r in h if isinstance(r.get(k), (int, float))]
                latest[p['id']] = dict(x=x, games=len(vals), last5=vals[-5:], season_avg=float(np.mean(vals)),
                                       last_week=h[-1]['week'], last_team=h[-1]['team'])
        pred, act = [], []
        for y in seasons[1:]:
            tr = [r for r in rows if r[0] < y]; te = [r for r in rows if r[0] == y]
            if not tr or not te:
                continue
            m = make_pipeline(StandardScaler(), Ridge(alpha=100)).fit([r[1] for r in tr], [r[2] for r in tr])
            pred.extend(m.predict([r[1] for r in te]).tolist()); act.extend(r[2] for r in te)
        final = make_pipeline(StandardScaler(), Ridge(alpha=100)).fit([r[1] for r in rows], [r[2] for r in rows])
        for pid, v in latest.items():
            v['estimate'] = float(final.predict([v['x']])[0])
        order = np.argsort(pred)
        out[k] = dict(pred=np.array(pred)[order], resid=(np.array(act) - np.array(pred))[order], latest=latest, oos=len(pred))
    return out


def neighbour_resid(model: dict, estimate: float, k: int = 600) -> np.ndarray:
    pred, resid = model['pred'], model['resid']
    i = int(np.searchsorted(pred, estimate))
    lo, hi = max(0, i - k // 2), min(len(pred), i + k // 2)
    return resid[lo:hi]


# ------------------------------------------------------------- game context
def team_form(df: pd.DataFrame, team: str, before: str, n: int = 3) -> list[dict]:
    g = df[((df.home_team == team) | (df.away_team == team)) & df.home_score.notna() & (df.gameday < before)].sort_values('gameday').tail(n)
    out = []
    for r in g.itertuples():
        home = r.home_team == team
        us, them = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        out.append(dict(date=str(r.gameday.date()), opp=r.away_team if home else r.home_team, home=home,
                        score=f'{int(us)}-{int(them)}', result='W' if us > them else 'L' if us < them else 'T',
                        qb=(r.home_qb_name if home else r.away_qb_name) if isinstance(r.home_qb_name, str) else None))
    return out


def injuries_for(inj: pd.DataFrame | None, team: str, week: int) -> list[dict]:
    if inj is None:
        return []
    g = inj[(inj.team == team) & (inj.week == week) & inj.report_status.isin(['Out', 'Doubtful', 'Questionable'])]
    order = {'Out': 0, 'Doubtful': 1, 'Questionable': 2}
    g = g.assign(o=g.report_status.map(order)).sort_values(['o', 'position'])
    return [dict(player=r.full_name, pos=r.position, status=r.report_status,
                 injury=r.report_primary_injury if isinstance(r.report_primary_injury, str) else None) for r in g.itertuples()]


# ---------------------------------------------------------------- building
def readable(m: dict, side: str) -> str:
    """Plain-English name of a YES or NO position on a Kalshi contract."""
    title = (m.get('title') or '').rstrip('?')
    k = m.get('strike')
    if m['kind'] == 'total' and k is not None:
        return f"{'Over' if side == 'yes' else 'Under'} {k:g} total points"
    if m['kind'] == 'spread' and k is not None:
        team = re.sub(r' wins by over.*$', '', m.get('yes_label') or title)
        return f'{team} wins by {k + 0.5:g}+' if side == 'yes' else f'{team} does not win by {k + 0.5:g}+'
    if m['kind'] == 'moneyline':
        team = m.get('yes_label') or title
        return f'{team} wins' if side == 'yes' else f'{team} does not win'
    if m['kind'] == 'prop' and k is not None and ':' in title:
        player, rest = title.split(':', 1)
        stat = re.sub(r'^\s*\d+\+\s*', '', rest).strip()
        n = int(k + 0.5)
        return f'{player.strip()}: {n}+ {stat}' if side == 'yes' else f'{player.strip()}: under {n} {stat}'
    return ('' if side == 'yes' else 'NOT: ') + (m.get('yes_label') or title)


def leg(m: dict, side: str, p: float, why: dict) -> dict | None:
    ask = m['yes_ask'] if side == 'yes' else m['no_ask']
    bid = m['yes_bid'] if side == 'yes' else m['no_bid']
    if ask is None or not 0 < ask < 1:
        return None
    fee = kalshi.fee_per_contract(ask, multiplier=m.get('fee_multiplier', 1.0))
    mid = None
    if m['yes_bid'] is not None and m['yes_ask'] is not None and m['yes_ask'] > 0:
        ym = (m['yes_bid'] + m['yes_ask']) / 2
        mid = ym if side == 'yes' else 1 - ym
    label = readable(m, side)
    return dict(ticker=m['ticker'], url=m.get('url'), side=side, label=label, market=m['title'], kind=m['kind'], stat=m.get('stat'),
                sport=m['sport'], game=f"{m.get('away')} @ {m.get('home')}", game_key=f"{m['sport']}:{m['date']}:{m['event_teams']}",
                date=m['date'], occurs=m['occurs'], strike=m.get('strike'), team=m.get('team'), player=m.get('player'),
                ask=r4(ask), bid=r4(bid), fee=r4(fee), cost=r4(ask + fee), market_prob=r4(mid), model_prob=r4(p),
                edge=r4(p - ask - fee), ev_per_dollar=r4(p / (ask + fee) - 1), open_interest=m.get('open_interest'),
                volume=m.get('volume'), why=why, flags=[])


def build(target_date: str, snap: dict, games_csv, cache: Path, players_path: Path, cdl_path: Path,
          injuries: pd.DataFrame | None, injuries_updated: str | None, skip_team_model=False,
          ledger: list | None = None, yards: dict | None = None) -> dict:
    markets = [m for m in snap['markets'] if m['date'] == target_date]
    legs, games, notes = [], {}, []
    calibration = {}

    # ---------------- NFL
    nfl_m = [m for m in markets if m['sport'] == 'nfl']
    if nfl_m:
        df = nfl_frame(games_csv)
        latest_done = str(df.loc[df.home_score.notna(), 'gameday'].max().date())
        bt = None if skip_team_model else nfl_team_backtest(df)
        if bt:
            calibration['nfl_team'] = dict(weights=bt['weights'], games=bt['games'], seasons=bt['seasons'], folds=bt['folds'],
                                           lean_spread=bt['lean_spread'], lean_total=bt['lean_total'],
                                           resid_sd_margin=r4(float(np.std(bt['resid_m']))), resid_sd_total=r4(float(np.std(bt['resid_t']))))
        sched = df[df.gameday.dt.strftime('%Y-%m-%d') == target_date]
        for s in sched.itertuples():
            gid = s.game_id
            key = f"nfl:{target_date}:"
            pred = bt['preds'].get(gid) if bt else None
            week = int(s.week)
            hf, af = team_form(df, s.home_team, target_date), team_form(df, s.away_team, target_date)
            flags = []
            for side, form, qb in (('home', hf, s.home_qb_name), ('away', af, s.away_qb_name)):
                team = s.home_team if side == 'home' else s.away_team
                last_qb = form[-1]['qb'] if form else None
                if isinstance(qb, str) and last_qb and norm_name(qb) != norm_name(last_qb):
                    flags.append(f'{team} QB change: {qb} listed, {last_qb} started last game. Our model’s forecast uses {qb}.')
            eff = pred['efficiency'] if pred else None
            if eff and min(eff['home']['games'], eff['away']['games']) < 4:
                flags.append('Fewer than 4 games of efficiency data for a team.')
            hinj, ainj = injuries_for(injuries, s.home_team, week), injuries_for(injuries, s.away_team, week)
            g = dict(game_id=gid, sport='nfl', date=target_date, kickoff_et=str(s.gametime), home=s.home_team, away=s.away_team,
                     home_qb=s.home_qb_name if isinstance(s.home_qb_name, str) else None,
                     away_qb=s.away_qb_name if isinstance(s.away_qb_name, str) else None,
                     line_spread_home=None if pd.isna(s.spread_line) else float(s.spread_line),
                     line_total=None if pd.isna(s.total_line) else float(s.total_line),
                     home_moneyline=None if pd.isna(s.home_moneyline) else int(s.home_moneyline),
                     away_moneyline=None if pd.isna(s.away_moneyline) else int(s.away_moneyline),
                     roof=s.roof if isinstance(s.roof, str) else None, temp=None if pd.isna(s.temp) else float(s.temp),
                     wind=None if pd.isna(s.wind) else float(s.wind),
                     home_form=hf, away_form=af, home_injuries=hinj, away_injuries=ainj, flags=flags)
            if pred:
                g['model'] = dict(home_margin=r4(pred['home_margin']), total=r4(pred['total']), home_pts=r4(pred['home_pts']), away_pts=r4(pred['away_pts']))
                g['efficiency'] = {side: {n: r4(v) for n, v in eff[side].items()} for side in ('home', 'away')}
                if g['line_spread_home'] is not None:
                    wm, wt = bt['weights']['margin'], bt['weights']['total']
                    g['blend'] = dict(home_margin=r4(g['line_spread_home'] + wm * (pred['home_margin'] - g['line_spread_home'])),
                                      total=r4(g['line_total'] + wt * (pred['total'] - g['line_total'])) if g['line_total'] is not None else None)
            try:
                ko = pd.Timestamp(f'{target_date} {s.gametime}', tz='America/New_York').tz_convert('UTC')
                g['kickoff_utc'] = ko.isoformat()
            except Exception:
                g['kickoff_utc'] = None
            games[(s.away_team, s.home_team)] = g
        # Does Kalshi agree with the sportsbook line? If not, one of them has news.
        if bt:
            for m in nfl_m:
                if m['kind'] != 'moneyline' or m['yes_bid'] is None or m['yes_ask'] is None:
                    continue
                g = games.get((m.get('away'), m.get('home')))
                if not g or g['line_spread_home'] is None:
                    continue
                home = m['team'] == g['home']
                lt = g['line_spread_home'] if home else -g['line_spread_home']
                near = similar(bt['hist_margin'], lt, (1.0, 1.5, 2.0, 3.0))
                mv = near.margin.to_numpy() if (near.line - lt).abs().max() <= 1.0 else near.margin.to_numpy() - near.line.to_numpy() + lt
                hp = (np.sum(mv > 0) + 0.5 * np.sum(mv == 0)) / max(len(near), 1)
                mid = (m['yes_bid'] + m['yes_ask']) / 2
                g.setdefault('kalshi_win', {})[m['team']] = r4(mid)
                g.setdefault('line_win_history', {})[m['team']] = r4(hp)
                if abs(mid - hp) > KALSHI_LINE_GAP:
                    msg = f"Kalshi has {m['team']} at {mid:.0%} to win; the sportsbook line implies {hp:.0%}. One of them has news: check before betting."
                    if msg not in g['flags']:
                        g['flags'].append(msg)
        for (away, home), g in games.items():
            g['quotes'] = kalshi.quotes([m for m in nfl_m if (m.get('away'), m.get('home')) == (away, home)])
        # team markets
        for m in nfl_m:
            if m['kind'] == 'prop':
                continue
            g = games.get((m.get('away'), m.get('home')))
            if not g or 'blend' not in g:
                continue
            m_home = g['blend']['home_margin']
            hm, ht = bt['hist_margin'], bt['hist_total']
            if m['kind'] in ('moneyline', 'spread'):
                home = m['team'] == g['home']
                line_t = g['line_spread_home'] if home else -g['line_spread_home']
                c = m_home if home else -m_home
                near = similar(hm, line_t, (1.0, 1.5, 2.0, 3.0))
                # Narrow window: raw margins keep the 3- and 7-point clusters.
                # Wider window: re-centre each game on its own line first.
                if (near.line - line_t).abs().max() <= 1.0:
                    vals = near.margin.to_numpy() + (c - line_t)
                else:
                    vals = near.margin.to_numpy() - near.line.to_numpy() + c
                if m['kind'] == 'moneyline':
                    # Kalshi settles a tie at $0.50, so a tie counts half.
                    p = (np.sum(vals > 0) + 0.5 * np.sum(vals == 0) + 1) / (len(vals) + 2)
                else:
                    p = (np.sum(vals > m['strike']) + 1) / (len(vals) + 2)
                why = dict(model_margin=r4(c), line_margin=r4(line_t), similar_games=int(len(near)))
            elif m['kind'] == 'total':
                if g['blend']['total'] is None:
                    continue
                near = similar(ht, g['line_total'], (2.0, 3.0, 4.0))
                vals = near.total.to_numpy() - near.line.to_numpy() + g['blend']['total']
                p = (np.sum(vals > m['strike']) + 1) / (len(vals) + 2)
                why = dict(model_total=r4(g['blend']['total']), line_total=g['line_total'], similar_games=int(len(near)))
            else:
                continue
            if len(near) < MIN_SIMILAR:
                g_flags = [f'Only {len(near)} past games with a similar line: too thin to price.']
            else:
                g_flags = []
            why['backtest_games'] = bt['games']
            wk = bt['weights']['margin' if m['kind'] != 'total' else 'total']
            why['weight_on_model'] = r4(wk)
            why['source'] = ('Sportsbook consensus line with the model weight fitted on past seasons. '
                             + ('The model gets no weight on margins (it never beat the closing line), so any edge here is Kalshi vs the sportsbook line.' if wk == 0 else ''))
            if m['yes_bid'] is not None and m['yes_ask'] is not None:
                why['model_raw'] = r4(p)
                why['kalshi_mid'] = r4((m['yes_bid'] + m['yes_ask']) / 2)
                p = TEAM_WEIGHT * p + (1 - TEAM_WEIGHT) * (m['yes_bid'] + m['yes_ask']) / 2
            for side, pp in (('yes', p), ('no', 1 - p)):
                lg = leg(m, side, float(pp), why)
                if lg:
                    lg['flags'] = list(g['flags']) + g_flags
                    legs.append(lg)
        # props
        if players_path.exists():
            players = json.loads(players_path.read_text())
            pm = player_model(players)
            # Player projections come from nfl_yards.py when it covers this player this week.
            week_now = int(sched.week.max()) if len(sched) else None
            season_now = int(target_date[:4]) - (int(target_date[5:7]) <= 6)
            better = nfl_yards.overrides(yards, season_now, week_now)
            better_pool = {k: dict(pred=np.array(yards['models'][k]['pred']), resid=np.array(yards['models'][k]['resid'])) for k in better}
            calibration['nfl_yards'] = dict(used=bool(better), season=(yards or {}).get('season'), week=(yards or {}).get('week'),
                                            players={k: len(v) for k, v in better.items()})
            calibration['nfl_props'] = dict(weight_on_model=PROP_WEIGHT, weight_note='Fitted walk-forward on 11,471 settled 2026 Kalshi prop markets; Kalshi was more accurate.', team_weight_on_model=TEAM_WEIGHT,
                                            oos_samples={k: v['oos'] for k, v in pm.items()})
            by_name = defaultdict(list)
            for p in players['players']:
                by_name[norm_name(p['name'])].append(p)
            inj_status, out_by_team_pos = {}, defaultdict(list)
            cur_week = int(sched.week.max()) if len(sched) else None
            if injuries is not None and cur_week:
                for r in injuries[injuries.week == cur_week].itertuples():
                    st = r.report_status if isinstance(r.report_status, str) else None
                    inj_status[(norm_name(r.full_name), r.team)] = st
                    if st in ('Out', 'Doubtful'):
                        out_by_team_pos[(r.team, r.position)].append(norm_name(r.full_name))
            # market ladder centre for the blend: Kalshi's own price per strike
            for m in nfl_m:
                if m['kind'] != 'prop' or m['stat'] not in pm:
                    continue
                g = games.get((m.get('away'), m.get('home')))
                cands = [p for p in by_name.get(norm_name(m['player']), []) if p['team'] == m['team']] or by_name.get(norm_name(m['player']), [])
                if len(cands) != 1:
                    continue
                pl = cands[0]
                info = pm[m['stat']]['latest'].get(pl['id'])
                if not info or info['games'] < 5:
                    continue
                if m['yes_bid'] is None or m['yes_ask'] is None:
                    continue
                new = better.get(m['stat'], {}).get(pl['id'])
                estimate = new['estimate'] if new else info['estimate']
                resid = neighbour_resid(better_pool[m['stat']] if new else pm[m['stat']], estimate)
                p_model = prob_above(estimate, resid, m['strike'])
                p_mkt = (m['yes_bid'] + m['yes_ask']) / 2
                p = PROP_WEIGHT * p_model + (1 - PROP_WEIGHT) * p_mkt
                status = inj_status.get((norm_name(m['player']), m['team']))
                pflags = []
                if info['last_team'] != m['team']:
                    pflags.append(f"{m['player']} last recorded for {info['last_team']}, Kalshi lists {m['team']}.")
                if cur_week and info['last_week'] < cur_week - 2:
                    pflags.append(f"{m['player']} has no game recorded since week {info['last_week']}.")
                if abs(p_model - p_mkt) > DISAGREE:
                    pflags.append(f'Model {p_model:.0%} vs Kalshi {p_mkt:.0%}: gap too large, likely news the model cannot see (role, injury, depth chart).')
                l5 = [v for v in info['last5'] if isinstance(v, (int, float))]
                if info['season_avg'] >= 10 and sum(v < 0.25 * info['season_avg'] for v in l5) >= 2:
                    pflags.append(f"{m['player']}: role looks unstable (2+ of last 5 games far below the season average).")
                pos = pl.get('position')
                outs = [o for o in out_by_team_pos.get((m['team'], pos), []) if o != norm_name(m['player'])]
                if outs:
                    pflags.append(f"Role may change: {len(outs)} other {pos} on {m['team']} listed Out/Doubtful.")
                why = dict(position=pos, player_model_prob=r4(p_model), kalshi_mid=r4(p_mkt), estimate=r4(estimate),
                           season_avg=r4(info['season_avg']), last5=[r4(v) for v in info['last5']], games=info['games'],
                           last_week=info['last_week'], injury=status)
                for side, pp in (('yes', p), ('no', 1 - p)):
                    lg = leg(m, side, float(pp), why)
                    if not lg:
                        continue
                    lg['flags'].extend(pflags)
                    if status in ('Out', 'Doubtful'):
                        lg['flags'].append(f'{m["player"]} listed {status}.')
                    elif status == 'Questionable':
                        lg['flags'].append(f'{m["player"]} listed Questionable.')
                    if g:
                        lg['flags'].extend(f for f in g['flags'] if m['team'] and f.startswith(m['team'] + ' '))
                    legs.append(lg)
        else:
            notes.append('NFL player history (nfl_players_results.json) missing: no player props.')
        calibration['nfl_data'] = dict(latest_completed_game=latest_done, injuries_updated=injuries_updated,
                                       injuries_loaded=injuries is not None)

    # ---------------- CDL
    # CDL: shown next to the model for comparison only. The project's CDL backtest
    # (277 matches) found Kalshi more accurate than the CDL model and model edges lost
    # money, so CDL never enters picks or the parlay.
    cdl_compare = []
    cdl_m = [m for m in markets if m['sport'] == 'cdl']
    if cdl_m:
        if cdl_path.exists():
            cdl = json.loads(cdl_path.read_text())
            names = {}
            for u in cdl.get('upcoming', []):
                if u.get('date', '')[:10] in (target_date, (datetime.fromisoformat(target_date) + timedelta(days=1)).date().isoformat()):
                    names[(norm_name(u['team1']), norm_name(u['team2']))] = u
            for m in cdl_m:
                # Kalshi title: "Will OpTic Texas win the OpTic Texas vs. Paris Gentle Mates match?"
                mt = re.search(r'the (.+?) vs\.? (.+?) match', m['title'] or '')
                if not mt:
                    continue
                a, b = norm_name(mt.group(1)), norm_name(mt.group(2))
                team = norm_name(m['yes_label'] or '')
                u = names.get((a, b)) or names.get((b, a))
                if not u or m['yes_bid'] is None or m['yes_ask'] is None:
                    continue
                f = u['python_forecast']
                p1 = f.get('p_win', f.get('series_win_team1'))
                if p1 is None:
                    continue
                p_model = p1 if norm_name(u['team1']) == team else 1 - p1
                cdl_compare.append(dict(ticker=m['ticker'], url=m.get('url'), team=m.get('yes_label'), match=f"{u['team1']} vs {u['team2']}",
                                        team1=u['team1'], team2=u['team2'], model_prob=r4(p_model), yes_bid=m['yes_bid'], yes_ask=m['yes_ask'],
                                        kalshi_mid=r4((m['yes_bid'] + m['yes_ask']) / 2)))
        else:
            notes.append('CDL markets are open on Kalshi but cdl_results.json is missing.')

    # ---------------- rank and parlay
    now = now_utc()
    kick = {f"nfl:{target_date}:{g['away']}@{g['home']}": g.get('kickoff_utc') for g in games.values()}
    for lg in legs:
        start = None
        if lg['sport'] == 'nfl':
            a, h = lg['game'].split(' @ ') if ' @ ' in lg['game'] else (None, None)
            start = kick.get(f'nfl:{target_date}:{a}@{h}')
        if not start and lg.get('occurs'):
            # Kalshi's occurrence time is the expected end; games run about 3 hours.
            start = (pd.Timestamp(lg['occurs']) - pd.Timedelta(hours=3)).isoformat()
        lg['starts'] = start
        if start and pd.Timestamp(start) <= now:
            lg['flags'].append('Game has started: live prices, not pregame.')
        if lg['open_interest'] is not None and lg['open_interest'] < MIN_OPEN_INTEREST:
            lg['flags'].append(f'Thin market: {int(lg["open_interest"])} contracts open.')
    clean = [lg for lg in legs if not lg['flags']]
    # One pick per market: the side with the larger edge.
    best = {}
    for lg in clean:
        if lg['ticker'] not in best or lg['edge'] > best[lg['ticker']]['edge']:
            best[lg['ticker']] = lg
    picks = sorted(best.values(), key=lambda x: (-x['edge'], -x['model_prob']))
    # Single picks: skip long shots and near-certainties, where a 1c price tick is
    # bigger than any edge the history can resolve, and thin books.
    top = [lg for lg in picks if PICK_PRICE[0] <= lg['ask'] <= PICK_PRICE[1] and (lg['open_interest'] or 0) >= PICK_MIN_OI]
    best_plays = choose_best_plays(top, shown_plays(ledger, target_date))
    # Best side/total per NFL game (for the slate's Edge column), whatever its rank overall.
    for g in games.values():
        team_legs = [lg for lg in picks if lg['sport'] == 'nfl' and lg['kind'] != 'prop' and lg['game'] == f"{g['away']} @ {g['home']}"
                     and PICK_PRICE[0] <= lg['ask'] <= PICK_PRICE[1] and (lg['open_interest'] or 0) >= PICK_MIN_OI]
        g['best_leg'] = team_legs[0] if team_legs and team_legs[0]['edge'] > 0 else None
        props, seenp = [], set()
        for lg in top:
            if lg['kind'] == 'prop' and lg['game'] == f"{g['away']} @ {g['home']}" and lg['player'] not in seenp and lg['edge'] > 0:
                props.append(lg); seenp.add(lg['player'])
            if len(props) == 3:
                break
        g['top_props'] = props
        # Plain outlook: who the line favours (and how often such favourites won), and the total.
        if g.get('line_win_history') and g.get('blend'):
            fav = max(g['line_win_history'], key=g['line_win_history'].get)
            g['outlook'] = dict(favourite=fav, favourite_win=g['line_win_history'][fav], kalshi_win=(g.get('kalshi_win') or {}).get(fav),
                                model_margin_home=(g.get('model') or {}).get('home_margin'), line_home=g['line_spread_home'],
                                total_line=g['line_total'], total_blend=g['blend'].get('total'), total_model=(g.get('model') or {}).get('total'))
    games_left = len({lg['game_key'] for lg in clean if lg['sport'] == 'nfl'})
    # v0.21.39: a parlay never bets against our pick on the same game.
    ours = {f"{g['away']} @ {g['home']}": kalshi.favourite(g.get('kalshi_win')) for g in games.values()}
    agree = [lg for lg in clean if not kalshi.against_pick(lg, ours.get(lg['game']))]
    parlay = choose_parlay(agree, PARLAY_TARGET, 'Parlay of the day', 'Aims for about 2x your money: the most likely set of legs that pays about 2x.')
    alt = choose_parlay(agree, ALT_TARGET, 'Bigger-payout version', 'Aims for about 3x: hits less often.')
    parlay_note = None
    if not parlay:
        parlay_note = (f'No parlay today: no set of NFL legs on {target_date} pays about {PARLAY_TARGET[0]:.1f}-{PARLAY_TARGET[1]:.1f}x '
                       f'within the rules ({games_left} game{"s" if games_left != 1 else ""} with clean legs). No bet is better than a forced one.')
        notes.append(parlay_note)
    out = dict(schema_version=1, generated_at=now_utc().isoformat(timespec='seconds'), date=target_date,
               kalshi_retrieved_at=snap['retrieved_at'], kalshi_errors=snap['errors'], fee_note=snap['fee_note'],
               markets_seen=len(markets), legs_priced=len(legs), legs_flagged=len(legs) - len(clean),
               picks=top[:40], parlay_pool=kalshi.parlay_pool(clean, MIN_OPEN_INTEREST),
               bet_menu=kalshi.bet_menu(legs, 'nfl', now_utc().isoformat(timespec='seconds'), MIN_OPEN_INTEREST), leans=kalshi.model_leans(clean, PICK_PRICE), best_plays=best_plays, parlay=parlay, parlay_alt=alt, parlay_note=parlay_note, cdl_compare=cdl_compare, games=list(games.values()), calibration=calibration, notes=notes,
               settings=dict(pick_price=PICK_PRICE, prop_weight=PROP_WEIGHT, team_weight=TEAM_WEIGHT, edge_floor=EDGE_FLOOR, max_leg_price=MAX_LEG_PRICE,
                             min_open_interest=MIN_OPEN_INTEREST, legs=PARLAY_LEGS, parlay_target=PARLAY_TARGET, alt_target=ALT_TARGET),
               disclaimer='Model estimates, not guarantees. Most single picks are close to the market price; a 5-leg parlay usually loses.')
    return out



def _play_key(kind: str, game: str, label: str) -> tuple:
    """What a best play is about: one player, or one game's winner, spread or total."""
    return ('p', str(label).split(':')[0]) if kind == 'prop' else ('g', game, kind)


def shown_plays(ledger: list, date: str) -> dict:
    """NFL best plays the Pick tracker already holds for this date: key -> (ticker, side) first shown."""
    out = {}
    for e in ledger or []:
        if e.get('category') == 'best_play' and e.get('sport') == 'nfl' and e.get('date') == date:
            out.setdefault(_play_key(e.get('kind'), e.get('game'), e.get('label')), (e['ticker'], e['side']))
    return out


def choose_best_plays(top: list, shown: dict | None = None, n: int = 5) -> list:
    """Best plays today (v0.21.27): only bets with an edge left after Kalshi's fee, one per player or
    game market. A player already shown today keeps that first bet: a different line later in the day
    would count the same opinion twice in the record."""
    out, seen = [], set()
    for lg in top:
        key = _play_key(lg['kind'], lg['game'], lg['label'])
        if lg['edge'] <= 0 or key in seen:
            continue
        if (shown or {}).get(key, (lg['ticker'], lg['side'])) != (lg['ticker'], lg['side']):
            continue
        seen.add(key); out.append(lg)
        if len(out) == n:
            break
    return out


def _slot(lg: dict):
    """What a leg is about inside one game: a player, or the game's result/total.
    Same-game legs must use different slots (never two bets on one player, never
    a spread and a total together)."""
    return ('player', lg.get('player')) if lg['kind'] == 'prop' else ('game',)


def choose_parlay(clean: list, target: tuple, name: str, about: str):
    """v0.21.11: the parlay that pays about target[0]-target[1]x and is most likely to hit.

    Legs: no data flags, model chance >= 50%, model chance at least Kalshi ask + fee + EDGE_FLOOR,
    price MIN_LEG_PRICE-MAX_LEG_PRICE. With two or more games, one leg per game (independent).
    With a single game left (e.g. Monday night), legs may share the game, one per player plus at
    most one spread/total/moneyline; such legs are linked, so the combined chance is rough."""
    eligible = [lg for lg in clean if lg['sport'] == 'nfl' and lg['edge'] >= EDGE_FLOOR and MIN_LEG_PRICE <= lg['ask'] <= MAX_LEG_PRICE
                and lg['model_prob'] >= 0.5]
    by_game = defaultdict(list)
    for lg in sorted(eligible, key=lambda x: (-x['model_prob'], -x['edge'])):
        by_game[lg['game_key']].append(lg)
    best = None

    def consider(combo):
        nonlocal best
        price = float(np.prod([c['ask'] for c in combo]))
        if not target[0] <= 1 / price <= target[1]:
            return
        prob = float(np.prod([c['model_prob'] for c in combo]))
        key = (prob, prob / float(np.prod([c['cost'] for c in combo])))
        if best is None or key > best[0]:
            best = (key, combo)

    same_game = len(by_game) < 2
    if not same_game:
        cands = [v[:PARLAY_PER_GAME] for v in by_game.values()]
        for n in range(2, PARLAY_LEGS + 1):
            for gs in itertools.combinations(range(len(cands)), n):
                for combo in itertools.product(*[cands[i] for i in gs]):
                    consider(combo)
    elif by_game:
        pool, seen = [], set()
        for lg in next(iter(by_game.values())):
            if _slot(lg) not in seen:  # best leg per player / one game-level leg
                seen.add(_slot(lg)); pool.append(lg)
        pool = pool[:12]
        for n in range(2, PARLAY_LEGS + 1):
            for combo in itertools.combinations(pool, n):
                consider(combo)
    if not best:
        return None
    chosen = sorted(best[1], key=lambda c: (c.get('starts') or '', -c['model_prob']))
    prob = float(np.prod([c['model_prob'] for c in chosen])); price = float(np.prod([c['ask'] for c in chosen]))
    cost = float(np.prod([c['cost'] for c in chosen]))
    mk = [c['market_prob'] for c in chosen if c['market_prob'] is not None]
    rule = (f'Legs with no data flags, model chance 50%+ and at least Kalshi price + fee {EDGE_FLOOR:+.2f}, priced '
            f'{MIN_LEG_PRICE:.2f}-{MAX_LEG_PRICE:.2f} with {MIN_OPEN_INTEREST}+ contracts open; '
            + ('one game left, so legs share it: one per player and at most one spread/total/winner leg; '
               if same_game else 'one leg per game; ')
            + f'payout {target[0]:.2f}-{target[1]:.2f}x. Among those, the set most likely to hit.')
    note = ('Only one game is left today, so these legs are from the same game. They are linked (a high-scoring game moves several '
            'of them together), so the combined chance is a rough estimate. Kalshi quotes its own price for a same-game combo: '
            'check it in the app before buying.' if same_game else
            'Combined chance assumes the legs are independent (different games). Kalshi prices a combo with its own quote, which can '
            'differ from the product of single prices. Check the combo price in the Kalshi app before buying.')
    return dict(name=name, about=about, legs=list(chosen), same_game=same_game, combined_model_prob=r4(prob),
                combined_market_prob=r4(float(np.prod(mk))) if len(mk) == len(chosen) else None, price_product=r4(price),
                price_with_fees=r4(cost), payout_multiple=r4(1 / price), ev_per_dollar=r4(prob / cost - 1),
                target_multiple=round(sum(target) / 2), rule=rule, note=note)

def pick_date(snap: dict) -> str:
    """Today in US Pacific time; if nothing modelled is still to start today, the next day that has games."""
    today = (now_utc() - timedelta(hours=8)).date()
    for d in range(4):
        day = (today + timedelta(days=d)).isoformat()
        cut = now_utc() + timedelta(hours=3)  # occurrence time is about 3 h after the start
        if any(m['date'] == day and m['occurs'] and pd.Timestamp(m['occurs']) > cut for m in snap['markets']):
            return day
    return today.isoformat()


def load_injuries(season: int, cache: Path, offline: bool):
    path = cache / f'injuries_{season}.csv'
    try:
        if not offline:
            df = pd.read_csv(INJURY_URL.format(season))
            df.to_csv(path, index=False)
            return df, now_utc().isoformat(timespec='seconds')
    except Exception as e:  # keep going with cache, but say so
        print(f'Injury download failed: {e}', file=sys.stderr)
    if path.exists():
        return pd.read_csv(path), datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec='seconds') + ' (cached)'
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--date', help='YYYY-MM-DD (default: today in US Pacific time)')
    ap.add_argument('--snapshot', type=Path, help='use a saved Kalshi snapshot instead of downloading')
    ap.add_argument('--games-csv', default=GAMES_URL)
    ap.add_argument('--output', type=Path, default=ROOT / 'daily_picks_results.json')
    ap.add_argument('--offline', action='store_true', help='needs --snapshot; uses cached nflverse files')
    a = ap.parse_args()
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    target = a.date
    if not target and a.offline and not a.snapshot:
        saved = sorted(cache.glob('kalshi_*.json'))
        target = saved[-1].stem.split('_', 1)[1] if saved else (now_utc() - timedelta(hours=8)).date().isoformat()
    if a.snapshot:
        snap = json.loads(a.snapshot.read_text())
    elif a.offline:
        saved = cache / f'kalshi_{target}.json'
        if not saved.exists():
            raise SystemExit(f'--offline needs a saved Kalshi snapshot ({saved.name}); Kalshi prices are live data.')
        snap = json.loads(saved.read_text())
        print(f"Offline: using Kalshi prices saved at {snap['retrieved_at']}; they may be stale.")
    else:
        snap = kalshi.snapshot()
        if not target:
            target = pick_date(snap)
        (cache / f'kalshi_{target}.json').write_text(json.dumps(snap))
    if not target:
        target = pick_date(snap)
    games_csv = a.games_csv
    if not a.offline:
        local = cache / 'games.csv'
        try:
            pd.read_csv(games_csv).to_csv(local, index=False)
            games_csv = local
        except Exception as e:
            print(f'Schedule download failed ({e}); using cache', file=sys.stderr)
            games_csv = local
    else:
        games_csv = cache / 'games.csv'
    inj, inj_time = load_injuries(int(target[:4]) if int(target[5:7]) > 6 else int(target[:4]) - 1, cache, a.offline)
    try:
        ledger = json.loads((ROOT / 'tracker_results.json').read_text()).get('ledger')
    except (OSError, ValueError):
        ledger = None   # no pick record yet
    try:
        yards = json.loads((ROOT / 'nfl_yards_results.json').read_text())
    except (OSError, ValueError):
        yards = None   # not built yet: the older estimate is used
    out = build(target, snap, games_csv, cache, ROOT / 'nfl_players_results.json', ROOT / 'cdl_results.json', inj, inj_time, ledger=ledger, yards=yards)
    # v0.21.53: Rate my bet also lists the next week's NFL games (Monday and Thursday night games).
    menus = [out.get('bet_menu')]
    for day in kalshi.menu_dates(snap, target, 7):
        try:
            menus.append(build(day, snap, games_csv, cache, ROOT / 'nfl_players_results.json', ROOT / 'cdl_results.json', inj, inj_time, ledger=ledger, yards=yards).get('bet_menu'))
        except Exception as e:  # the main file is still right; say what the list is missing
            print(f'Rate my bet list: {day} skipped ({type(e).__name__}: {e})', file=sys.stderr)
    out['bet_menu'] = kalshi.merge_menus(menus)
    kalshi.write_menu(out, a.output.with_name('nfl_menu_results.json'))  # every open bet, for Rate my bet
    tmp = a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(out, indent=1, allow_nan=False)); tmp.replace(a.output)
    p = out['parlay']
    print(f"Saved {a.output}: {len(out['picks'])} picks, {out['legs_flagged']} flagged legs left out.")
    if p:
        print(f"Parlay of the day: {len(p['legs'])} legs{' (same game)' if p.get('same_game') else ''}, model {p['combined_model_prob']:.1%}"
              f"{' vs Kalshi ' + format(p['combined_market_prob'], '.1%') if p.get('combined_market_prob') is not None else ''}, pays about {p['payout_multiple']:.2f}x.")
    for n in out['notes']:
        print('Note:', n)


if __name__ == '__main__':
    main()
