"""NBA daily picks and a ~2x parlay, priced on Kalshi (v0.21.10).

What it does, in order:
 1. Forecasts the coming games with the NBA game model (nba_model.py): form, Elo,
    rest, opponent-adjusted ratings, pace, and who is out on the injury report.
 2. The win chance comes from how its past week-by-week forecasts turned out, and
    the spread of its margin and total misses (normal approximation) prices
    spreads and totals. The older ridge model (features, fit, predict) stays here
    for the frozen paper test (nba_open_paper.py) and as a fallback.
 3. Downloads Kalshi's open NBA markets (game winner, spread, total) for the
    target date.
 4. Blends the model with Kalshi's own price:  p = q + w * (model - q).
    w comes from a backtest of this model against Kalshi's real pre-game
    prices on settled NBA games (nba_kalshi_backtest.json, built with
    --backtest). If the backtest says the model adds nothing, w is 0 and no
    edge is claimed. The same w is used for spreads and totals; only the
    winner market was backtested, so that part is an assumption.
 5. Edge = p - (Kalshi ask + taker fee).
    Model picks: at most 4, one per game, Kalshi price 35-60c (v0.21.12; -150 or better
    money), edge > 0.
    Parlay: one leg per game, each leg with edge > 0, combined Kalshi price
    giving about a 2x payout. Among those, the combination most likely to hit.

Nothing here is guaranteed. Kalshi prices are live: run it again close to
tip-off. A scratch after the last refresh is not in the model.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import kalshi  # noqa: E402
import parlay as parlay_search  # noqa: E402
from nba import REQUIRED  # noqa: E402
from nba_research import KEYS  # noqa: E402

SERIES = {'KXNBAGAME': 'moneyline', 'KXNBASPREAD': 'spread', 'KXNBATOTAL': 'total'}
# v0.21.35: Kalshi's NBA player props, for the Bet Builder only. There is no NBA prop model that
# has been tested against Kalshi, so a prop leg's chance is Kalshi's own mid price (no edge is
# claimed) and props never enter the picks, leans or parlay of the day.
PROP_SERIES = {'KXNBAPTS': 'points', 'KXNBAREB': 'rebounds', 'KXNBAAST': 'assists', 'KXNBA3PT': 'threes',
               'KXNBAPRA': 'points + rebounds + assists'}
PICK_PRICE = (0.35, 0.60)      # v0.21.12: model picks priced 35-60c (about +185 to -150; was 40-60c)
TOP_PICKS = 4
PARLAY_TARGET = (1 / parlay_search.PRICE[1], 1 / parlay_search.PRICE[0])   # payout multiple, 2x (1.98 to 2.27)
PARLAY_LEG_PRICE = (0.50, 0.92)
ANY_MIN_OI, ANY_MAX_GAP = 100, 0.03   # v0.21.54: the 'any' parlay's legs need a busier market
MIN_EDGE = 0.0                 # every leg must beat Kalshi's price after the fee
MIN_OPEN_INTEREST = 20         # contracts; thinner books are skipped
MAX_SPREAD = 0.05              # bid/ask gap; wider books are skipped
DAYS_AHEAD = 3                 # coming games forecast for the game cards
DEFAULT_W = 0.0                # weight on the model when there is no backtest
AGREE_GAP = 0.10               # consensus parlay: model and Kalshi within 10 points on each leg
KALSHI_CODE = {'GS': 'GSW', 'NY': 'NYK', 'NO': 'NOP', 'SA': 'SAS', 'UTAH': 'UTA', 'WSH': 'WAS', 'BK': 'BKN', 'PHO': 'PHX'}
TEAM_NAMES = {
    'ATL': 'Atlanta Hawks', 'BKN': 'Brooklyn Nets', 'BOS': 'Boston Celtics', 'CHA': 'Charlotte Hornets', 'CHI': 'Chicago Bulls',
    'CLE': 'Cleveland Cavaliers', 'DAL': 'Dallas Mavericks', 'DEN': 'Denver Nuggets', 'DET': 'Detroit Pistons',
    'GSW': 'Golden State Warriors', 'HOU': 'Houston Rockets', 'IND': 'Indiana Pacers', 'LAC': 'LA Clippers',
    'LAL': 'Los Angeles Lakers', 'MEM': 'Memphis Grizzlies', 'MIA': 'Miami Heat', 'MIL': 'Milwaukee Bucks',
    'MIN': 'Minnesota Timberwolves', 'NOP': 'New Orleans Pelicans', 'NYK': 'New York Knicks', 'OKC': 'Oklahoma City Thunder',
    'ORL': 'Orlando Magic', 'PHI': 'Philadelphia 76ers', 'PHX': 'Phoenix Suns', 'POR': 'Portland Trail Blazers',
    'SAC': 'Sacramento Kings', 'SAS': 'San Antonio Spurs', 'TOR': 'Toronto Raptors', 'UTA': 'Utah Jazz', 'WAS': 'Washington Wizards',
}


def now_utc():
    return datetime.now(timezone.utc)


def r4(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), 4)


def ncdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def code(c):
    c = str(c or '').upper()
    return KALSHI_CODE.get(c, c)


# ------------------------------------------------------------------ data
def load_logs(cache: Path) -> pd.DataFrame:
    files = sorted(cache.glob('nba_mirror_*.csv'))
    if not files:
        raise SystemExit('No NBA game logs in model/cache. Run: bash refresh_nba.command')
    raw = pd.concat([pd.read_csv(f, dtype=str) for f in files], ignore_index=True)
    return pairs(raw)


def pairs(raw: pd.DataFrame) -> pd.DataFrame:
    """One row per team-game, as in nba.summarize, plus the team code from MATCHUP."""
    d = raw[REQUIRED].copy().drop_duplicates(['GAME_ID', 'TEAM_ID'])
    d['GAME_DATE'] = pd.to_datetime(d.GAME_DATE, errors='raise')
    nums = REQUIRED[5:]
    d[nums] = d[nums].apply(pd.to_numeric, errors='coerce')
    d = d.dropna(subset=nums)
    out = []
    for gid, g in d.groupby('GAME_ID'):
        if len(g) != 2 or g.GAME_DATE.nunique() != 1:
            continue
        h = g[g.MATCHUP.str.contains(' vs. ', regex=False, na=False)]
        a = g[g.MATCHUP.str.contains(' @ ', regex=False, na=False)]
        if len(h) == 1 and len(a) == 1:
            h, a = h.iloc[0], a.iloc[0]; roles = (True, False)
        elif len(h) == 0 and len(a) == 2:
            h, a = a.iloc[0], a.iloc[1]; roles = (None, None)
        else:
            continue
        poss = (h.FGA + .44 * h.FTA - h.OREB + h.TOV + a.FGA + .44 * a.FTA - a.OREB + a.TOV) / 2
        if poss <= 0:
            continue
        for x, y, home in [(h, a, roles[0]), (a, h, roles[1])]:
            out.append(dict(game_id=str(gid), date=x.GAME_DATE, team=str(x.TEAM_NAME), team_id=str(x.TEAM_ID),
                            code=code(str(x.MATCHUP).split()[0]), home=home, points=x.PTS, allowed=y.PTS, possessions=poss,
                            off_rating=100 * x.PTS / poss, def_rating=100 * y.PTS / poss, efg=(x.FGM + .5 * x.FG3M) / max(x.FGA, 1),
                            ts=x.PTS / max(2 * (x.FGA + .44 * x.FTA), 1), turnover_rate=x.TOV / max(x.FGA + .44 * x.FTA + x.TOV, 1),
                            oreb_rate=x.OREB / max(x.OREB + y.DREB, 1)))
    if not out:
        raise ValueError('No valid paired completed games')
    return pd.DataFrame(out).sort_values(['date', 'game_id']).reset_index(drop=True)


def features(p: pd.DataFrame):
    """Same features as nba_research.features, keeping the team codes of each row.

    Returns (rows, state): rows are dicts with date, season, home/away codes, x, y;
    state holds the latest history, Elo and last-game date per team code."""
    hist = defaultdict(list); elo = defaultdict(lambda: 1500.); last = {}; rows = []
    for date, day in p.groupby('date', sort=True):
        updates = []
        for gid, g in day.groupby('game_id'):
            if len(g) != 2:
                continue
            known = g.home.eq(True).sum() == 1
            g = g.sort_values('team_id')
            a, b = list(g.itertuples(index=False))
            if known and b.home == True:  # noqa: E712
                a, b = b, a
            ids = [a.team_id, b.team_id]
            if known and min(len(hist[i]) for i in ids) >= 5:
                x = []
                for i in ids:
                    for w in (5, 10, 20):
                        x.extend(np.mean(hist[i][-w:], axis=0))
                    x.extend([elo[i], min(14, (date - last[i]).days), float((date - last[i]).days == 1)])
                rows.append(dict(date=date, season=int(date.year if date.month >= 10 else date.year - 1), home=a.code, away=b.code,
                                 x=x, y=[a.points, b.points]))
            delta = elo[ids[0]] - elo[ids[1]] + (65 if known else 0)
            prob = 1 / (1 + 10 ** (-delta / 400)); change = 20 * (float(a.points > b.points) - prob)
            updates.append((a, b, change))
        for a, b, change in updates:
            elo[a.team_id] += change; elo[b.team_id] -= change
            for t in (a, b):
                hist[t.team_id].append([getattr(t, k) for k in KEYS]); last[t.team_id] = date
    codes = p.groupby('team_id').code.last().to_dict()
    state = {codes[t]: dict(hist=hist[t], elo=elo[t], last=last[t]) for t in hist}
    return rows, state


def team_vector(s: dict, date: pd.Timestamp, rest_days: float | None = None):
    rest = rest_days if rest_days is not None else (date - s['last']).days
    vec = []
    for w in (5, 10, 20):
        vec.extend(np.mean(s['hist'][-w:], axis=0))
    return vec + [s['elo'], min(14, rest), float(rest == 1)]


def fit(rows: list[dict]) -> dict:
    """Ridge score model on the earliest 80%; calibration on the latest 20% (by date)."""
    dates = np.array([r['date'] for r in rows]); X = np.array([r['x'] for r in rows]); Y = np.array([r['y'] for r in rows])
    cutoff = dates[int(len(rows) * .8)]
    tr, cal = dates < cutoff, dates >= cutoff
    model = make_pipeline(StandardScaler(), Ridge(alpha=100)).fit(X[tr], Y[tr])
    cp = model.predict(X[cal]); cm = cp[:, 0] - cp[:, 1]; win = Y[cal, 0] > Y[cal, 1]
    lr = LogisticRegression().fit(cm.reshape(-1, 1), win)
    em = (Y[cal, 0] - Y[cal, 1]) - cm; et = Y[cal].sum(axis=1) - cp.sum(axis=1)
    return dict(model=model, lr=lr, sd_margin=float(np.std(em)), sd_total=float(np.std(et)), bias_total=float(np.mean(et)),
                train_games=int(tr.sum()), calibration_games=int(cal.sum()), calibration_start=pd.Timestamp(cutoff).strftime('%Y-%m-%d'))


def predict(m: dict, x) -> dict:
    h, a = m['model'].predict([x])[0]
    margin = h - a
    return dict(home_score=float(h), away_score=float(a), margin=float(margin), total=float(h + a),
                home_win=float(m['lr'].predict_proba([[margin]])[0, 1]))


# --------------------------------------------------------------- Kalshi
def snapshot() -> dict:
    """Kalshi rows for the NBA series, in kalshi.normalise's schema."""
    rows, errors = [], []
    for s, kind in list(SERIES.items()) + [(s, 'prop') for s in PROP_SERIES]:
        try:
            info = kalshi._get(f'/series/{s}', {}).get('series') or {}
            mult = float(info.get('fee_multiplier') or 1)
            for m in kalshi.fetch_series(s):
                r = normalise(s, kind, m)
                if r:
                    r['fee_multiplier'] = mult
                    rows.append(r)
        except Exception as e:
            errors.append(dict(series=s, error=str(e)))
    return dict(retrieved_at=now_utc().isoformat(timespec='seconds'), source=kalshi.API, markets=rows, errors=errors)


def normalise(series: str, kind: str, m: dict) -> dict | None:
    ev = kalshi.parse_event(m.get('event_ticker', ''))
    if not ev:
        return None
    f = kalshi._f
    suffix = m['ticker'][len(m['event_ticker']) + 1:]
    row = dict(ticker=m['ticker'], event=m['event_ticker'], series=series, kind=kind, title=m.get('title'),
               yes_label=m.get('yes_sub_title'), date=ev['date'], event_teams=ev['teams'], strike=f(m.get('floor_strike')),
               yes_bid=f(m.get('yes_bid_dollars')), yes_ask=f(m.get('yes_ask_dollars')), no_bid=f(m.get('no_bid_dollars')),
               no_ask=f(m.get('no_ask_dollars')), open_interest=f(m.get('open_interest_fp')), volume=f(m.get('volume_fp')),
               occurs=m.get('occurrence_datetime') or m.get('expected_expiration_time'), status=m.get('status'))
    row['url'] = f"https://kalshi.com/markets/{series.lower()}/event/{m['event_ticker'].lower()}"
    if kind in ('moneyline', 'spread'):
        team = ''.join(ch for ch in suffix if ch.isalpha())
        row['team'] = code(team)
    if kind == 'prop':
        p = PROP_TITLE.match(m.get('title') or '')
        if not p:
            return None
        row.update(player=p.group(1).strip(), stat=PROP_SERIES.get(series, p.group(3).strip()), stat_words=p.group(3).strip(),
                   team_hint=suffix)
    return row


PROP_TITLE = re.compile(r'^(.*?):\s*(\d+)\+\s*(.+)$')  # "Derik Queen: 5+ points"


def split_event(teams: str, known: set[str]):
    for i in (2, 3, 4):
        a, b = code(teams[:i]), code(teams[i:])
        if a in known and b in known:
            return a, b
    return None


# ----------------------------------------------------------- the picks
def readable(m: dict, side: str, names: dict) -> str:
    k = m.get('strike')
    if m['kind'] == 'prop':
        n = f'{k + 0.5:g}'
        return f"{m['player']}: {n}+ {m['stat_words']}" if side == 'yes' else f"{m['player']}: under {n} {m['stat_words']}"
    if m['kind'] == 'total':
        return f"{'Over' if side == 'yes' else 'Under'} {k:g} total points"
    team = names.get(m.get('team'), m.get('team'))
    if m['kind'] == 'spread':
        return f'{team} win by {k + 0.5:g}+' if side == 'yes' else f'{team} do not win by {k + 0.5:g}+'
    return f'{team} win' if side == 'yes' else f'{team} do not win'


def contract_prob(m: dict, g: dict) -> float | None:
    """Model chance that YES wins, from the score forecast."""
    if m['kind'] == 'prop':
        return mid(m)  # no tested prop model: Kalshi's own price
    f = g['model_raw']
    home_margin = f['margin']
    if m['kind'] == 'moneyline':
        return f['home_win'] if m['team'] == g['home'] else 1 - f['home_win'] if m['team'] == g['away'] else None
    if m['kind'] == 'spread':
        mu = home_margin if m['team'] == g['home'] else -home_margin if m['team'] == g['away'] else None
        return None if mu is None or m['strike'] is None else 1 - ncdf((m['strike'] - mu) / g['sd_margin'])
    if m['kind'] == 'total' and m['strike'] is not None:
        return 1 - ncdf((m['strike'] - f['total']) / g['sd_total'])
    return None


def mid(m: dict):
    if m['yes_bid'] is None or m['yes_ask'] is None or m['yes_ask'] <= 0 or m['yes_bid'] <= 0:
        return None
    return (m['yes_bid'] + m['yes_ask']) / 2


def make_leg(m: dict, side: str, g: dict, w: float, names: dict) -> dict | None:
    p_yes = contract_prob(m, g); q_yes = mid(m)
    ask = m['yes_ask'] if side == 'yes' else m['no_ask']
    bid = m['yes_bid'] if side == 'yes' else m['no_bid']
    if p_yes is None or q_yes is None or ask is None or not 0 < ask < 1 or bid is None or bid <= 0:
        return None
    pm = p_yes if side == 'yes' else 1 - p_yes
    q = q_yes if side == 'yes' else 1 - q_yes
    p = q + w * (pm - q)
    fee = kalshi.fee_per_contract(ask, multiplier=m.get('fee_multiplier', 1.0))
    return dict(ticker=m['ticker'], url=m['url'], side=side, label=readable(m, side, names), market=m['title'], kind=m['kind'],
                sport='nba', game=f"{g['away']} @ {g['home']}", game_key=f"nba:{m['date']}:{m['event_teams']}", date=m['date'],
                occurs=m['occurs'], strike=m.get('strike'), team=prop_team(m, g) if m['kind'] == 'prop' else m.get('team'), ask=r4(ask), bid=r4(bid), fee=r4(fee),
                cost=r4(ask + fee), market_prob=r4(q), model_raw=r4(pm), model_prob=r4(p), edge=r4(p - ask - fee),
                ev_per_dollar=r4(p / (ask + fee) - 1), open_interest=m.get('open_interest'), book_gap=r4(ask - bid), flags=[],
                **({'player': m['player'], 'stat': m['stat']} if m['kind'] == 'prop' else {}))


def prop_team(m: dict, g: dict):
    """The player's team, from the ticker ("...-NOPDQUEEN22-5" -> NOP)."""
    hint = str(m.get('team_hint') or '').upper()
    for c in sorted((g['away'], g['home']), key=len, reverse=True):
        for alias in {c} | {k for k, v in KALSHI_CODE.items() if v == c}:
            if hint.startswith(alias):
                return c
    return None


def choose_parlay(legs: list[dict], mode: str = 'edge'):
    """One leg per game, payout within PARLAY_TARGET; the combination most likely to hit.

    mode 'edge': every leg's blended chance beats Kalshi's ask + fee.
    mode 'consensus' (used when the backtest gives the model no weight): every leg is
    favoured by both Kalshi and the model, and they agree within AGREE_GAP. Kalshi's
    price is then the best estimate, so the expected return is about minus the fees.
    mode 'any' (v0.21.54, when the first choice can't pay about 2x): any NBA bet Kalshi favours, player
    props included. On a day with one game its legs share the game."""
    lo, hi = PARLAY_LEG_PRICE
    pool = []
    for lg in legs:
        if not lo <= lg['ask'] <= hi or lg['flags']:
            continue
        raw = lg.get('model_raw')
        if mode == 'edge' and lg['edge'] > MIN_EDGE:
            pool.append(lg)
        if mode == 'consensus' and lg.get('main') and lg['model_raw'] >= .5 and lg['market_prob'] >= .5 and abs(lg['model_raw'] - lg['market_prob']) <= AGREE_GAP:
            pool.append(lg)
        if mode == 'any' and lg['market_prob'] >= .5 and (raw is None or raw >= .5) and (lg.get('open_interest') or 0) >= ANY_MIN_OI \
                and lg['bid'] and lg['ask'] - lg['bid'] <= ANY_MAX_GAP + 1e-9:
            pool.append(lg)
    price = (1 / PARLAY_TARGET[1], 1 / PARLAY_TARGET[0])
    same_game = mode == 'any' and len({lg['game_key'] for lg in pool}) == 1
    best = parlay_search.choose(pool, price, same_game)
    if not best:
        return None
    chosen = sorted(best, key=lambda c: c['occurs'] or '')
    prob = float(np.prod([c['model_prob'] for c in chosen])); price = float(np.prod([c['ask'] for c in chosen]))
    cost = float(np.prod([c['cost'] for c in chosen])); mkt = float(np.prod([c['market_prob'] for c in chosen]))
    raw = [c.get('model_raw') for c in chosen]
    raw = None if None in raw else float(np.prod(raw))
    return dict(name='NBA parlay of the day', mode=mode, legs=chosen, same_game=same_game, combined_model_prob=r4(prob), combined_raw_model_prob=r4(raw),
                combined_market_prob=r4(mkt), price_product=r4(price), price_with_fees=r4(cost), payout_multiple=r4(1 / price),
                ev_per_dollar=r4(prob / cost - 1),
                rule=(f'One leg per game; every leg beats Kalshi ask + fee' if mode == 'edge' else
                      'Any NBA bets Kalshi favours, player props included; ' + ('one game left, so the legs share it' if same_game else 'one leg per game') if mode == 'any' else
                      f'One leg per game; every leg favoured by both Kalshi and the model, within {AGREE_GAP * 100:.0f} points of each other')
                     + f'; leg price {lo:.2f}-{hi:.2f}; payout {PARLAY_TARGET[0]:.1f}-{PARLAY_TARGET[1]:.1f}x; legs with similar odds; the combination most likely to hit.',
                note=('These legs are from the same game and move together, so the combined chance is rough. ' if same_game else 'Combined chance assumes the games are independent. ') + 'Kalshi prices a combo with its own quote; check it in the app.')


def rest_days(last: dict, played: dict, date: str, team: str) -> int:
    """Days since the team's last game, from the game logs and Kalshi's own schedule (which has no gaps)."""
    before = [last[team]] + [pd.Timestamp(d) for d, teams in (played or {}).items() if d < date and team in teams]
    return (pd.Timestamp(date) - max(before)).days


def games_ahead(snap: dict, last: dict, target: str) -> list[dict]:
    """Every game Kalshi lists from the target date on, up to DAYS_AHEAD days later, with each team's rest."""
    end = (pd.Timestamp(target) + pd.Timedelta(days=DAYS_AHEAD)).strftime('%Y-%m-%d')
    out = {}
    for x in snap['markets']:
        pair = split_event(x['event_teams'], set(TEAM_NAMES)) if target <= x['date'] <= end else None
        if pair and pair[0] in last and pair[1] in last:
            rest = {side: rest_days(last, snap.get('played'), x['date'], t) for side, t in zip(('away', 'home'), pair)}
            if min(rest.values()) >= 1:
                out[x['date'], *pair] = dict(date=x['date'], away=pair[0], home=pair[1], rest=rest)
    return [out[k] for k in sorted(out)]


def build(target: str, snap: dict, p: pd.DataFrame, backtest: dict | None, model=None) -> dict:
    """model: takes games_ahead() and returns ({(date, away, home): forecast}, info), as in new_model().
    Without it the older ridge model (features, fit, predict above) is used."""
    if model:
        last = p.groupby('code').date.max().to_dict()
        state = {c: dict(last=d) for c, d in last.items()}
        ahead = games_ahead(snap, last, target)
        ahead_f, m = model(ahead)
    else:
        rows, state = features(p)
        m = fit(rows)
        ahead, ahead_f = [], {}
    w = float((backtest or {}).get('w', DEFAULT_W))
    data_through = p.date.max().strftime('%Y-%m-%d')
    markets = [x for x in snap['markets'] if x['date'] == target]
    known = set(TEAM_NAMES)
    # Who played the day before, from Kalshi's own events (covers days missing from the game logs).
    day_before = (pd.Timestamp(target) - pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    played_before = set((snap.get('played') or {}).get(day_before, []))
    games, notes = {}, []
    t = pd.Timestamp(target)
    for x in sorted(markets, key=lambda x: x['kind'] == 'prop'):  # game markets set each game's start time
        pair = split_event(x['event_teams'], known)
        if not pair:
            continue
        away, home = pair
        x['away'], x['home'] = away, home
        key = x['event_teams']
        if key in games:
            continue
        g = dict(away=away, home=home, away_name=TEAM_NAMES[away], home_name=TEAM_NAMES[home], date=target, flags=[],
                 start=(pd.Timestamp(x['occurs']) - pd.Timedelta(hours=3)).isoformat() if x['occurs'] else None)
        if away not in state or home not in state:
            g['flags'].append('No game history for one of the teams.')
            games[key] = g; continue
        rest = {}
        for side, c in (('home', home), ('away', away)):
            days = (t - state[c]['last']).days
            if c in played_before:
                days = 1
            rest[side] = days
        if model:
            f = ahead_f.get((target, away, home))
            if f is None:
                g['flags'].append('No forecast for this game.')
                games[key] = g; continue
        else:
            f = predict(m, team_vector(state[home], t, rest['home']) + team_vector(state[away], t, rest['away']))
        g.update(model_raw=f, sd_margin=m['sd_margin'], sd_total=m['sd_total'], rest=rest,
                 back_to_back=[c for c, s in ((home, 'home'), (away, 'away')) if rest[s] == 1])
        stale = [c for c in (home, away) if (t - state[c]['last']).days > 1 and c in played_before]
        if stale:
            g['flags_soft'] = [f'{", ".join(stale)} played yesterday but that game is not in the data yet, so recent form misses it (rest is set to 1 day).']
        games[key] = g
    legs = []
    for x in markets:
        g = games.get(x['event_teams'])
        if not g or 'model_raw' not in g:
            continue
        for side in ('yes', 'no'):
            if x['kind'] == 'moneyline' and side == 'no':
                continue  # "A do not win" is the same bet as "B win", which has its own market
            lg = make_leg(x, side, g, w, TEAM_NAMES)
            if not lg:
                continue
            if (x['open_interest'] or 0) < MIN_OPEN_INTEREST:
                lg['flags'].append('thin')
            if lg['book_gap'] is not None and lg['book_gap'] > MAX_SPREAD:
                lg['flags'].append('wide')
            if x['occurs'] and pd.Timestamp(x['occurs']) - pd.Timedelta(hours=3) <= now_utc():
                lg['flags'].append('started')
            legs.append(lg)
    clean_all = [lg for lg in legs if not lg['flags']]
    clean = [lg for lg in clean_all if lg['kind'] != 'prop']  # props are for the Bet Builder pool only
    # Main lines: every winner market, and the spread/total strike closest to 50/50 in each game.
    main = {}
    for x in markets:
        if x['kind'] in ('spread', 'total') and mid(x) is not None:
            k = (x['event_teams'], x['kind'])
            if k not in main or abs(mid(x) - .5) < abs(mid(main[k]) - .5):
                main[k] = x
    main_strikes = {(k[0], k[1], v['strike']) for k, v in main.items()}
    for lg in legs:
        ev = lg['game_key'].split(':')[-1]
        lg['main'] = lg['kind'] == 'moneyline' or (ev, lg['kind'], lg['strike']) in main_strikes
    legs_game = [lg for lg in legs if lg['kind'] != 'prop']
    # Per game: Kalshi's own view (win chance, 50/50 spread and total) next to the model.
    for key, g in games.items():
        gm = [x for x in markets if x['event_teams'] == key]
        ml = {x['team']: mid(x) for x in gm if x['kind'] == 'moneyline' and mid(x) is not None}
        if g['home'] in ml and g['away'] in ml:
            g['kalshi_home_win'] = r4(ml[g['home']] / (ml[g['home']] + ml[g['away']]))
        tot = sorted((x for x in gm if x['kind'] == 'total' and mid(x) is not None), key=lambda x: abs(mid(x) - .5))
        g['kalshi_total'] = tot[0]['strike'] if tot else None
        sp = sorted((x for x in gm if x['kind'] == 'spread' and mid(x) is not None), key=lambda x: abs(mid(x) - .5))
        # v0.21.12: points = Kalshi's strike ("wins by over 5.5" = -5.5), as for college football.
        # (Before v0.21.12 this was strike + 0.5, i.e. "win by 6+".)
        g['kalshi_spread'] = dict(team=sp[0]['team'], points=sp[0]['strike'], strike=sp[0]['strike']) if sp else None
        g['quotes'] = kalshi.quotes([x for x in gm if x['kind'] != 'prop'])
        if 'model_raw' in g:
            f = g.pop('model_raw')
            g['model'] = dict(home_score=r4(f['home_score']), away_score=r4(f['away_score']), home_margin=r4(f['margin']),
                              total=r4(f['total']), home_win=r4(f['home_win']))
            if g.get('kalshi_home_win') is not None:
                g['blend_home_win'] = r4(g['kalshi_home_win'] + w * (f['home_win'] - g['kalshi_home_win']))
            gl = sorted((lg for lg in clean if lg['game_key'].endswith(key)), key=lambda z: -z['edge'])
            g['best_leg'] = gl[0] if gl and gl[0]['edge'] > 0 else None
            even = [lg for lg in gl if PICK_PRICE[0] <= lg['ask'] <= PICK_PRICE[1]]
            g['best_even_leg'] = even[0] if even and even[0]['edge'] > 0 else None
            g.pop('sd_margin', None); g.pop('sd_total', None)
    top, seen = [], set()
    for lg in sorted(clean, key=lambda z: -z['edge']):
        if lg['edge'] > 0 and PICK_PRICE[0] <= lg['ask'] <= PICK_PRICE[1] and lg['game_key'] not in seen:
            top.append(lg); seen.add(lg['game_key'])
        if len(top) == TOP_PICKS:
            break
    mode = 'edge' if w > 0 else 'consensus'
    # v0.21.39: a parlay never bets against our pick on the same game.
    ours = {f"{g['away']} @ {g['home']}": (g['home'] if g['kalshi_home_win'] > 0.5 else g['away']) for g in games.values() if g.get('kalshi_home_win') not in (None, 0.5)}
    parlay = choose_parlay([lg for lg in clean if not kalshi.against_pick(lg, ours.get(lg['game']))], mode) \
        or choose_parlay([lg for lg in clean_all if not kalshi.against_pick(lg, ours.get(lg['game']))], 'any')
    if w == 0:
        notes.append('The backtest found the model less accurate than Kalshi, so its weight is 0 and no NBA edge is claimed. '
                     + ('The parlay is a consensus pick: sides that Kalshi and the model both favour.' if not parlay or parlay['mode'] != 'any' else
                     'No sides that Kalshi and the model both favour pay about 2x together, so the parlay uses any bets Kalshi favours.'))
    if not parlay:
        notes.append('No combination of legs passed the parlay rules at about 2x today.')
    if any(g.get('flags_soft') for g in games.values()):
        notes.append('Some games played yesterday are not in the downloaded game logs yet.')
    started = sum(1 for lg in legs if 'started' in lg['flags'])
    if legs and started == len(legs):
        notes.append('Every game on this date has started; no picks.')
    return dict(schema_version=1, sport='nba', generated_at=now_utc().isoformat(timespec='seconds'), date=target,
                kalshi_retrieved_at=snap['retrieved_at'], kalshi_errors=snap.get('errors', []), data_through=data_through,
                markets_seen=len(markets), legs_priced=len(legs_game), legs_flagged=len(legs_game) - len(clean),
                props_priced=len(legs) - len(legs_game),
                model=dict(name=m.get('name', 'NBA Ridge 100 (older model)'), injuries=m.get('injuries'), train_games=m['train_games'], calibration_games=m['calibration_games'],
                           calibration_start=m['calibration_start'], sd_margin=r4(m['sd_margin']), sd_total=r4(m['sd_total']), w=w),
                backtest=backtest, top_picks=top, leans=kalshi.model_leans(clean, PICK_PRICE, TOP_PICKS), picks=sorted(clean, key=lambda z: -z['edge'])[:30], parlay_pool=kalshi.parlay_pool(clean_all, MIN_OPEN_INTEREST), parlay=parlay,
                bet_menu=kalshi.bet_menu(legs, 'nba', now_utc().isoformat(timespec='seconds'), MIN_OPEN_INTEREST),
                games=sorted(games.values(), key=lambda g: (g.get('start') or '', g['home'])), notes=notes,
                upcoming=[dict(date=a['date'], away=a['away'], home=a['home'], **{k: r4(ahead_f[k0][k]) for k in ('home_score', 'away_score', 'home_win')})
                          for a in ahead if (k0 := (a['date'], a['away'], a['home'])) in ahead_f],
                settings=dict(pick_price=PICK_PRICE, top_picks=TOP_PICKS, parlay_target=PARLAY_TARGET, parlay_leg_price=PARLAY_LEG_PRICE,
                              min_open_interest=MIN_OPEN_INTEREST, max_book_gap=MAX_SPREAD),
                disclaimer='Model estimates, not guarantees. The model is blended with Kalshi because Kalshi has been the more accurate '
                           'of the two; the edges are small and these bets lose often. ' + (
                               'The injury report is in the model; a scratch after the last refresh is not.' if m.get('injuries') == 'injury report'
                               else 'Today’s injury report is not in the model.'))


# ------------------------------------------------------------- backtest
def backtest(past: pd.DataFrame, prices: dict) -> dict:
    """Test of the model's week-by-week forecasts (nba_model.forecast) against Kalshi pre-game prices.

    prices: {'YYYY-MM-DD:AWAYHOME': home_win_mid}. w is fitted the same way as
    the NFL picks: least squares of (outcome - market) on (model - market)."""
    recs = []
    for r in past[past.home_win.notna()].itertuples():
        q = prices.get(f'{r.date:%Y-%m-%d}:{r.away}{r.home}')
        if q is not None:
            recs.append(dict(season=r.season - 1, date=f'{r.date:%Y-%m-%d}', game=f'{r.away} @ {r.home}', model=r.home_win, market=q, won=float(r.act_margin > 0)))
    if len(recs) < 100:
        return dict(games=len(recs), w=DEFAULT_W, note='Too few matched games for a backtest; model weight set to 0.')
    bt = pd.DataFrame(recs)

    def scores(pcol):
        pr = bt[pcol].clip(1e-4, 1 - 1e-4)
        return dict(brier=r4(((pr - bt.won) ** 2).mean()), log_loss=r4(-(bt.won * np.log(pr) + (1 - bt.won) * np.log(1 - pr)).mean()),
                    hit_rate=r4(((pr > .5) == (bt.won == 1)).mean()))

    x = (bt.model - bt.market).to_numpy(); y = (bt.won - bt.market).to_numpy()
    w_raw = float(np.dot(x, y) / np.dot(x, x))
    se = float(np.sqrt(np.sum((y - w_raw * x) ** 2) / (len(x) - 1) / np.dot(x, x)))
    # Only trust the model if its weight is clearly above zero (2 standard errors).
    w = min(max(w_raw, 0.0), 1.0) if w_raw - 2 * se > 0 else 0.0
    # Out of sample: fit w on earlier seasons, score the later one.
    oos = []
    for season in sorted(bt.season.unique())[1:]:
        a, b = bt[bt.season < season], bt[bt.season == season]
        xa = (a.model - a.market).to_numpy(); ya = (a.won - a.market).to_numpy()
        wa = min(max(float(np.dot(xa, ya) / np.dot(xa, xa)), 0), 1)
        pb = (b.market + wa * (b.model - b.market)).clip(1e-4, 1 - 1e-4)
        oos.append(dict(season=f'{season}-{(season + 1) % 100:02d}', games=len(b), w_from_earlier=r4(wa),
                        brier_blend=r4(((pb - b.won) ** 2).mean()), brier_market=r4(((b.market - b.won) ** 2).mean())))
    bt['blend'] = bt.market + w * (bt.model - bt.market)
    # Flat $1 bets where the blended chance beats the ask (approximated as mid + 1c) plus fee.
    bets = []
    for r in bt.itertuples():
        for pm, q, won in ((r.blend, r.market, r.won), (1 - r.blend, 1 - r.market, 1 - r.won)):
            ask = min(q + 0.01, 0.99); cost = ask + kalshi.fee_per_contract(ask)
            if pm - cost > 0.0:
                bets.append(won / cost - 1)
    # The same flat bets using the model alone (what "model beats Kalshi" would have meant).
    alone = []
    for thr in (0.0, 0.03, 0.05):
        res = []
        for r in bt.itertuples():
            for pm, q, won in ((r.model, r.market, r.won), (1 - r.model, 1 - r.market, 1 - r.won)):
                ask = min(q + 0.01, 0.99); cost = ask + kalshi.fee_per_contract(ask)
                if pm - cost > thr:
                    res.append(won / cost - 1)
        if res:
            alone.append(dict(min_edge=thr, bets=len(res), roi=r4(np.mean(res)), roi_se=r4(np.std(res) / math.sqrt(len(res)))))
    return dict(games=len(bt), model_alone_bets=alone, seasons=sorted({f'{s}-{(s + 1) % 100:02d}' for s in bt.season}), first=bt.date.min(), last=bt.date.max(),
                model=scores('model'), kalshi=scores('market'), blend=scores('blend'), w_fitted=r4(w_raw), w_se=r4(se), w=r4(w),
                out_of_sample=oos, flat_bets=dict(bets=len(bets), roi=r4(np.mean(bets)) if bets else None),
                price_note='Kalshi price = bid/ask midpoint of the last hourly candle before 16:00 UTC (11 AM ET) on game day.',
                note='Game-winner markets only. Spreads and totals use the same weight; that is an assumption, not a test.')


def _get(path: str, params: dict) -> dict:
    """kalshi._get with a longer back-off: Kalshi rate-limits bursts (HTTP 429)."""
    import time as _t
    for i in range(8):
        try:
            return kalshi._get(path, params, retries=1)
        except Exception as e:
            if '404' in str(e):
                raise
            _t.sleep(min(2 ** i, 30))
    return kalshi._get(path, params)


def fetch_prices(cache: Path, since: str = '2025-10-21', max_minutes: float = 25) -> dict:
    """Pre-game (11 AM ET) Kalshi win prices for settled NBA games, cached in
    model/cache/nba_kalshi_candles.json. Recent games come in one request per day;
    older (archived) games need one request each, so the first run can take a while.
    Stops after max_minutes and keeps what it has; run again to fill in the rest."""
    import concurrent.futures as cf
    import threading
    import time as _t
    path = cache / 'nba_kalshi_candles.json'
    out = json.loads(path.read_text()) if path.exists() else {}
    events = {}
    for hist, url in ((False, '/markets'), (True, '/historical/markets')):
        cursor = None
        while True:
            params = {'series_ticker': 'KXNBAGAME', 'limit': 1000}
            if not hist:
                params['status'] = 'settled'
            if cursor:
                params['cursor'] = cursor
            d = _get(url, params)
            for mk in d.get('markets') or []:
                events.setdefault(mk['event_ticker'], (mk['ticker'], hist))
            cursor = d.get('cursor')
            if not cursor or not d.get('markets'):
                break
    todo = {}
    for ev, (ticker, hist) in events.items():
        pe = kalshi.parse_event(ev)
        if ev in out or not pe or pe['date'] < since:
            continue
        todo.setdefault((hist, pe['date']), []).append((ev, ticker))
    deadline = _t.time() + max_minutes * 60
    lock = threading.Lock()
    print(f'{len(events)} settled Kalshi NBA games found; {sum(len(v) for v in todo.values())} need prices.', flush=True)

    def end_ts(date):
        return int(datetime.fromisoformat(date + 'T16:00:00+00:00').timestamp())

    def save():
        tmp = path.with_suffix('.tmp'); tmp.write_text(json.dumps(out)); tmp.replace(path)

    # Recent games: one batch request per day.
    for (hist, date), evs in sorted(todo.items()):
        if hist or _t.time() > deadline:
            continue
        e = end_ts(date)
        try:
            d = _get('/markets/candlesticks', {'market_tickers': ','.join(t for _, t in evs), 'start_ts': e - 6 * 3600,
                                                      'end_ts': e, 'period_interval': 60})
        except Exception:
            continue
        got = {m.get('market_ticker'): m.get('candlesticks') or [] for m in d.get('markets') or []}
        for ev, t in evs:
            if t in got:
                out[ev] = dict(ticker=t, candles=got[t])
        print(f'  {date}: {len(got)} games', flush=True)
    save()

    def job(item):
        ev, t, date = item
        if _t.time() > deadline:
            return
        e = end_ts(date)
        try:
            d = _get(f'/historical/markets/{t}/candlesticks', {'start_ts': e - 6 * 3600, 'end_ts': e, 'period_interval': 60})
        except Exception:
            return
        with lock:
            out[ev] = dict(ticker=t, candles=d.get('candlesticks') or [])
            if len(out) % 50 == 0:
                save()

    old = [(ev, t, date) for (hist, date), evs in sorted(todo.items()) if hist for ev, t in evs]
    with cf.ThreadPoolExecutor(2) as ex:
        list(ex.map(job, old))
    save()
    left = sum(1 for (_, date), evs in todo.items() for ev, _ in evs if ev not in out)
    if left:
        print(f'{left} older games still without prices; run --backtest again to add them.', flush=True)
    return candles_to_prices(out)


def candles_to_prices(candles: dict) -> dict:
    prices = {}
    for ev, v in candles.items():
        pe = kalshi.parse_event(ev)
        if not pe:
            continue
        # Live candles say close_dollars; archived (historical) candles say close.
        close = lambda side: (side or {}).get('close_dollars') or (side or {}).get('close')
        good = [c for c in v.get('candles') or [] if close(c.get('yes_bid')) and close(c.get('yes_ask'))]
        if not good:
            continue
        c = good[-1]
        b, a = float(close(c['yes_bid'])), float(close(c['yes_ask']))
        if not (0 < b < a < 1) or a - b > 0.05:
            continue
        q = (a + b) / 2
        team = code(''.join(ch for ch in v['ticker'][len(ev) + 1:] if ch.isalpha()))
        pair = split_event(pe['teams'], set(TEAM_NAMES))
        if not pair:
            continue
        away, home = pair
        if team not in pair:
            continue
        prices[f"{pe['date']}:{away}{home}"] = q if team == home else 1 - q
    return prices


def played_by_date(cache: Path, snap_markets: list[dict]) -> dict:
    """Teams with a Kalshi NBA game on each date (settled or open), to catch back-to-backs."""
    out = defaultdict(set)
    try:
        evs = {m['event'] for m in snap_markets if m['series'] == 'KXNBAGAME'}
        params = {'series_ticker': 'KXNBAGAME', 'limit': 1000, 'min_close_ts': int(now_utc().timestamp()) - 4 * 86400}
        d = _get('/markets', params)
        evs |= {mk['event_ticker'] for mk in d.get('markets') or []}
        for ev in evs:
            pe = kalshi.parse_event(ev)
            pair = pe and split_event(pe['teams'], set(TEAM_NAMES))
            if pair:
                out[pe['date']].update(pair)
    except Exception as e:
        print(f'Could not read recent Kalshi NBA events ({e}); back-to-backs come from the game logs only.', file=sys.stderr)
    return {k: sorted(v) for k, v in out.items()}


def new_model(p: pd.DataFrame, players: pd.DataFrame, report: dict | None):
    """nba_model.py as build() wants it."""
    import nba_model

    def run(ahead: list[dict]):
        _, coming, info = nba_model.forecast(p, players, ahead, report)
        out = {(f'{r.date:%Y-%m-%d}', r.away, r.home): dict(home_score=(r.total + r.margin) / 2, away_score=(r.total - r.margin) / 2, margin=r.margin,
                                                             total=r.total, home_win=r.home_win) for r in coming.itertuples()}
        return out, dict(info, name=nba_model.VERSION)
    return run


def pick_date(snap: dict) -> str:
    """Today in US Pacific time; if every game today has started, the next day with games."""
    today = (now_utc() - timedelta(hours=8)).date()
    for d in range(4):
        day = (today + timedelta(days=d)).isoformat()
        if any(m['date'] == day and m['occurs'] and pd.Timestamp(m['occurs']) - pd.Timedelta(hours=3) > now_utc() for m in snap['markets']):
            return day
    return today.isoformat()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--date', help='YYYY-MM-DD (default: today in US Pacific time)')
    ap.add_argument('--snapshot', type=Path, help='use a saved Kalshi snapshot instead of downloading')
    ap.add_argument('--offline', action='store_true', help='use the saved Kalshi snapshot for --date')
    ap.add_argument('--backtest', action='store_true', help='rebuild the model-vs-Kalshi backtest (about 20 minutes the first time)')
    ap.add_argument('--output', type=Path, default=ROOT / 'nba_picks_results.json')
    a = ap.parse_args()
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    import nba_model
    report = None
    try:
        report = nba_model.injury_report(json.loads((ROOT / 'nba_injuries_results.json').read_text()), now_utc())
    except (OSError, ValueError):
        pass
    if report is None:
        print('No fresh injury report: using who missed each team’s last game.', file=sys.stderr)
    try:
        p, players = nba_model.load(cache, nba_model.season_of(now_utc()), a.offline)
        model = new_model(p, players, report)
    except (OSError, ValueError, KeyError) as e:   # keep prices moving on the older model, and say so in the file
        print(f'NBA model data is not available ({type(e).__name__}: {e}); using the older model.', file=sys.stderr)
        p, model = load_logs(cache), None
    bt_path = ROOT / 'nba_kalshi_backtest.json'
    if a.backtest:
        if not model:
            raise SystemExit('The backtest needs the NBA model data.')
        print('Backtesting the NBA model against Kalshi pre-game prices…', flush=True)
        bt = backtest(nba_model.forecast(p, players, [])[0], fetch_prices(cache))
        bt_path.write_text(json.dumps(bt, indent=1, allow_nan=False))
        print(f"Backtest: {bt['games']} games, model weight w = {bt['w']}")
    bt = json.loads(bt_path.read_text()) if bt_path.exists() else None
    if a.offline and not a.date and not a.snapshot:
        saved = sorted(cache.glob('nba_kalshi_2*.json'))
        a.date = saved[-1].stem.split('_')[-1] if saved else None
    if a.snapshot or a.offline:
        path = a.snapshot or cache / f'nba_kalshi_{a.date}.json'
        if not path.exists():
            raise SystemExit(f'No saved Kalshi snapshot at {path}; Kalshi prices are live data.')
        snap = json.loads(path.read_text())
        print(f"Using Kalshi prices saved at {snap['retrieved_at']}; they may be stale.")
    else:
        snap = snapshot()
        if snap['errors'] and not snap['markets']:
            raise SystemExit(f"Kalshi download failed: {snap['errors']}. The previous picks file is unchanged.")
        snap['played'] = played_by_date(cache, snap['markets'])
    target = a.date or pick_date(snap)
    if not (a.snapshot or a.offline):
        (cache / f'nba_kalshi_{target}.json').write_text(json.dumps(snap))
    out = build(target, snap, p, bt, model)
    # v0.21.53: Rate my bet also lists tomorrow's NBA games.
    menus = [out.get('bet_menu')]
    for day in kalshi.menu_dates(snap, target, 1):
        try:
            menus.append(build(day, snap, p, bt, model).get('bet_menu'))
        except Exception as e:  # the main file is still right; say what the list is missing
            print(f'Rate my bet list: {day} skipped ({type(e).__name__}: {e})', file=sys.stderr)
    out['bet_menu'] = kalshi.merge_menus(menus)
    kalshi.write_menu(out, a.output.with_name('nba_menu_results.json'))  # every open bet, for Rate my bet
    tmp = a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(out, indent=1, allow_nan=False)); tmp.replace(a.output)
    print(f"Saved {a.output.name}: {len(out['games'])} games on {target}, {len(out['top_picks'])} model picks, data through {out['data_through']}.")
    pr = out['parlay']
    if pr:
        print(f"NBA parlay: {len(pr['legs'])} legs, pays about {pr['payout_multiple']:.2f}x, model {pr['combined_model_prob']:.0%} vs Kalshi {pr['combined_market_prob']:.0%}.")
        for lg in pr['legs']:
            print(f"  {lg['label']} ({lg['game']}): Kalshi {lg['ask'] * 100:.0f}c, model alone {lg['model_raw']:.0%}  {lg['url']}")
    for n in out['notes']:
        print('Note:', n)


if __name__ == '__main__':
    main()
