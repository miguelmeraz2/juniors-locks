"""College football picks and a ~2x parlay, priced on Kalshi (v0.21.10).

How a probability is made (same idea as the NFL picks):
  1. Sportsbook consensus line for the game (CollegeFootballData /lines).
  2. Moved toward the NCAAF Ridge team model by a weight w that is fitted
     season-forward on past games (w = 0 means "trust the line").
  3. Outcomes of past games with a similar line give the spread of results
     around that number, so P(win), P(win by 7.5+), P(over 52.5) are counted,
     not assumed.
Edge = model chance - (Kalshi ask + Kalshi taker fee).

Needs the CFBD key (bash configure_cfb.command) and model/cfb_results.json
(bash refresh_all.command --only cfb-team). Without them the file still lists
Kalshi prices, but makes no picks and no parlay: nothing is invented.
"""
from __future__ import annotations

import argparse
import difflib
import itertools
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

import cfbd
import kalshi

ROOT = Path(__file__).resolve().parent
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard'
SCHEDULE_HOURS, LINES_HOURS = 24, 12  # how often CollegeFootballData is asked; ESPN fills in between
LINE_MAX_HOURS = 24                    # an older saved line is not used for a coming game
SERIES = {
    'KXNCAAFGAME': ('cfb', 'moneyline', None),
    'KXNCAAFSPREAD': ('cfb', 'spread', None),
    'KXNCAAFTOTAL': ('cfb', 'total', None),
}
kalshi.SERIES.update(SERIES)

HIST_YEARS = (2022, 2023, 2024, 2025, 2026)
TOP_PRICE = (0.40, 0.60)        # v0.21.22: "Model picks" priced 40-60c (about +150 to -150), as the user asked
TOP_N = 4
TOP_MIN_OI = 100
PARLAY_BAND = (0.45, 0.55)      # combined Kalshi price -> pays about 1.8x-2.2x
ALT_BAND = (0.28, 0.38)         # bigger payout, about 2.6x-3.6x
LEG_PRICE = (0.40, 0.92)
LEG_MIN_OI = 50
MIN_LEGS = 2                    # a parlay is at least 2 legs
MAX_LEGS = 4
KALSHI_LINE_GAP = 0.07          # Kalshi win price vs what the sportsbook line implies
MODEL_LINE_GAP = dict(margin=14.0, total=14.0)  # model this far from the line = it is missing news
MIN_SIMILAR = 300
DAYS_AHEAD = 7
PREFERRED_BOOKS = ('consensus', 'DraftKings', 'ESPN Bet', 'Bovada', 'FanDuel', 'William Hill (New Jersey)')

ALIASES = {
    'miamifl': 'miami', 'appalachianstate': 'appstate', 'ulmonroe': 'louisianamonroe', 'ulm': 'louisianamonroe',
    'massachusetts': 'umass', 'southernmississippi': 'southernmiss', 'floridainternational': 'fiu',
    'northcarolinastate': 'ncstate', 'connecticut': 'uconn', 'mississippi': 'olemiss', 'louisianalafayette': 'louisiana',
    'ullafayette': 'louisiana', 'texaselpaso': 'utep', 'texassanantonio': 'utsa', 'centralflorida': 'ucf',
    'brighamyoung': 'byu', 'southerncalifornia': 'usc', 'southernmethodist': 'smu', 'texaschristian': 'tcu',
    'louisianastateuniversity': 'lsu', 'nevadalasvegas': 'unlv', 'sanjosest': 'sanjosestate', 'hawaii': 'hawaii',
    'pittsburgh': 'pitt', 'sambhouston': 'samhouston', 'samhoustonstate': 'samhouston', 'gardnerwebb': 'gardnerwebb',
    'middletennesseestate': 'middletennessee', 'olddominion': 'olddominion', 'jacksonvillest': 'jacksonvillestate',
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def r4(x):
    return None if x is None else round(float(x), 4)


def norm(name: str) -> str:
    s = unicodedata.normalize('NFD', str(name or '')).encode('ascii', 'ignore').decode()
    s = re.sub(r'\bSt\.?$', 'State', s.strip())
    s = re.sub(r'\bSt\.\s', 'State ', s)
    s = re.sub(r'[^a-z0-9]', '', s.lower())
    return ALIASES.get(s, s)


def prob_above(center: float, resid: np.ndarray, strike: float) -> float:
    """P(center + resid > strike), +1/+2 smoothed so 0 and 1 never appear."""
    k = int(np.sum(center + resid > strike)) + 0.5 * int(np.sum(center + resid == strike))
    return (k + 1) / (len(resid) + 2)


# ------------------------------------------------------------------ CFBD
def cached(cache: Path, name: str, path: str, params: dict, key: str, max_age_hours: float | None, offline: bool):
    """(data, time downloaded) for one CollegeFootballData file. The saved copy is used while it is younger
    than max_age_hours (None = it never changes), and whenever the download fails."""
    f = cache / name
    age = (now_utc() - cfbd.fetched_at(f)).total_seconds() / 3600 if f.exists() else None
    if age is None or (max_age_hours is not None and age >= max_age_hours):
        if offline or not key:
            if age is None:
                return None, None
        else:
            try:
                data = cfbd.get(path, params, key, cache=cache, optional=True)
                tmp = f.with_suffix('.tmp'); tmp.write_text(json.dumps(data)); tmp.replace(f)
            except (OSError, ValueError) as e:
                print(f"{name}: {e}. {'Using the saved copy.' if f.exists() else 'No saved copy.'}", file=sys.stderr)
                if not f.exists():
                    return None, None
    return json.loads(f.read_text()), cfbd.fetched_at(f).isoformat(timespec='seconds')


# ------------------------------------------------------------------ ESPN
def espn_day(day: str) -> dict:
    """ESPN's FBS scoreboard for one US Eastern date: schedule and sportsbook line, free and without a key."""
    url = f"{ESPN}?dates={day.replace('-', '')}&groups=80&limit=300"
    req = urllib.request.Request(url, headers={'User-Agent': 'juniors-locks-refresh/1.0', 'Accept': 'application/json'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def espn_games(raw: dict) -> tuple[list, dict]:
    """(games in CollegeFootballData's shape, {game id: line}). Both sites use the same game and team ids."""
    games, lines = [], {}
    for e in raw.get('events') or []:
        comp = (e.get('competitions') or [{}])[0]
        side = {t.get('homeAway'): t.get('team') or {} for t in comp.get('competitors') or []}
        if not all(side.get(k, {}).get('id') and side[k].get('location') for k in ('home', 'away')) or not str(e.get('id', '')).isdigit():
            continue
        games.append(dict(id=int(e['id']), startDate=e.get('date'), neutralSite=bool(comp.get('neutralSite')),
                          seasonType='postseason' if (e.get('season') or {}).get('type') == 3 else 'regular',
                          homeId=int(side['home']['id']), awayId=int(side['away']['id']),
                          homeTeam=side['home']['location'], awayTeam=side['away']['location'],
                          homeClassification='fbs', awayClassification='fbs',
                          venue=(comp.get('venue') or {}).get('fullName'),
                          notes=next((n['headline'] for n in comp.get('notes') or [] if n.get('headline')), None)))
        ln = pick_line([dict(o, provider=(o.get('provider') or {}).get('name')) for o in comp.get('odds') or [] if o])
        if ln:
            lines[int(e['id'])] = ln
    return games, lines


def add_espn(sched: list, lines: dict, days: list, get=espn_day) -> tuple[list, dict, str | None]:
    """Put ESPN's kickoffs, matchups and lines for these days over the saved ones. Unknown days keep the saved ones."""
    by, lines, got = {g.get('id'): g for g in sched}, dict(lines), None
    for day in days:
        try:
            games, new = espn_games(get(day))
        except (OSError, ValueError) as e:
            print(f'ESPN college football {day}: {type(e).__name__}: {e}', file=sys.stderr)
            continue
        got = now_utc().isoformat(timespec='seconds')
        for g in games:
            old = by.get(g['id'])
            if old and (old.get('homeId'), old.get('awayId')) == (g['homeId'], g['awayId']):
                g = dict(old, startDate=g['startDate'], neutralSite=g['neutralSite'], notes=old.get('notes') or g['notes'])
            by[g['id']] = g
        lines.update(new)
    return list(by.values()), lines, got


def pick_line(lines: list) -> dict | None:
    """One sportsbook line per game: consensus if present, else the first preferred book with a spread."""
    good = [ln for ln in lines or [] if isinstance(ln.get('spread'), (int, float))]
    if not good:
        return None
    by = {ln.get('provider'): ln for ln in good}
    for b in PREFERRED_BOOKS:
        if b in by:
            ln = by[b]; break
    else:
        ln = good[0]
    tot = ln.get('overUnder')
    if not isinstance(tot, (int, float)):
        tots = [x['overUnder'] for x in good if isinstance(x.get('overUnder'), (int, float))]
        tot = float(np.median(tots)) if tots else None
    # CFBD's spread is quoted for the home team: -7 means home favoured by 7.
    return dict(spread_home=-float(ln['spread']), total=None if tot is None else float(tot), provider=ln.get('provider'))


def lines_by_game(raw: list) -> dict:
    out = {}
    for g in raw or []:
        ln = pick_line(g.get('lines'))
        if ln and g.get('id') is not None:
            out[g['id']] = ln
    return out


# -------------------------------------------------------------- backtest
def backtest(games: list, lines: dict) -> dict | None:
    """Season-forward refits of the NCAAF Ridge model, blended with the closing line."""
    from cfb_research import features
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    rows = features(games)
    if not rows or len(rows[0]) < 6:
        return None
    recs = []
    seasons = sorted({r[0] for r in rows})
    for year in seasons[1:]:
        tr = [r for r in rows if r[0] < year]; te = [r for r in rows if r[0] == year]
        if len(tr) < 300 or not te:
            continue
        m = make_pipeline(StandardScaler(), Ridge(alpha=100)).fit([r[2] for r in tr], [r[3] for r in tr])
        for r, (pm, pt) in zip(te, m.predict([r[2] for r in te])):
            ln = lines.get(r[5])
            if not ln or ln['total'] is None:
                continue
            recs.append((year, pm, pt, ln['spread_home'], ln['total'], r[3][0], r[3][1]))
    if len(recs) < 300:
        return None
    a = np.array(recs, float)
    season, pm, pt, lm, lt, am, at = a.T

    def w_of(mask, pred, ref, act):
        x = pred[mask] - ref[mask]; y = act[mask] - ref[mask]
        return float(min(max(np.dot(x, y) / np.dot(x, x), 0.0), 1.0)) if np.dot(x, x) > 0 else 0.0

    folds = []
    for year in sorted(set(season))[1:]:
        past, cur = season < year, season == year
        for name, pred, ref, act in (('margin', pm, lm, am), ('total', pt, lt, at)):
            w = w_of(past, pred, ref, act)
            blend = ref[cur] + w * (pred[cur] - ref[cur])
            folds.append(dict(season=int(year), target=name, games=int(cur.sum()), w=r4(w),
                              mae_line=r4(np.mean(np.abs(act[cur] - ref[cur]))), mae_model=r4(np.mean(np.abs(act[cur] - pred[cur]))),
                              mae_blend=r4(np.mean(np.abs(act[cur] - blend)))))
    every = np.ones(len(a), bool)
    wm, wt = w_of(every, pm, lm, am), w_of(every, pt, lt, at)
    bm = lm + wm * (pm - lm); bt = lt + wt * (pt - lt)
    return dict(weights=dict(margin=wm, total=wt), games=len(a), seasons=sorted({int(s) for s in season}), folds=folds,
                line_m=lm, line_t=lt, resid_m=am - bm, resid_t=at - bt,
                resid_sd=dict(margin=r4(np.std(am - bm)), total=r4(np.std(at - bt))))


def similar_resid(line_vals: np.ndarray, resid: np.ndarray, line: float, symmetric: bool) -> np.ndarray:
    """Residuals of past games whose line was near this one (widening until there are enough)."""
    if symmetric:  # a 7-point home favourite and a 7-point away favourite behave alike, mirrored
        line_vals = np.r_[line_vals, -line_vals]; resid = np.r_[resid, -resid]
    for w in (1.5, 3, 5, 8, 1e9):
        sel = np.abs(line_vals - line) <= w
        if sel.sum() >= MIN_SIMILAR:
            return resid[sel]
    return resid


# --------------------------------------------------------------- model
REST_CAP = 14  # days; see model_forecast


def model_forecast(state: dict, home_id, away_id, neutral: bool, kickoff: str) -> dict | None:
    """Python twin of slate.js cfbForecast for one game (postseason allowed)."""
    if not state:
        return None
    teams = {str(t['team_id']): t for t in state.get('teams', [])}
    day = datetime.fromisoformat(kickoff.replace('Z', '+00:00')).date() if kickoff else None

    def vec(tid):
        t = teams.get(str(tid))
        if not t or t.get('games', 0) < 3 or not day:
            return None, None
        rest = (day - datetime.fromisoformat(t['last_date']).date()).days
        if rest < 1:
            return None, None
        # Rest is capped at 14 days (a bye week), the most the regular-season training rows really
        # cover. Bowl and playoff layoffs of 3+ weeks otherwise push the rest term far outside the
        # training range: BYU's 21 days vs Indiana's 13 added about 2 points for BYU on its own.
        # Checked on 2023-25 postseason games: margin error 13.95 -> 13.84, log loss .742 -> .728.
        return list(t['features']) + [min(rest, REST_CAP), t['games']], t.get('conference')

    h, hc = vec(home_id); a, ac = vec(away_id)
    if h is None or a is None:
        return None
    x = np.array(h + a + [int(bool(neutral)), int(hc == ac)], float)
    mean, scale = np.array(state['mean']), np.array(state['scale'])
    if len(x) != len(mean):
        return None
    z = (x - mean) / scale
    margin, total = (float(np.dot(c, z) + b) for c, b in zip(state['coef'], state['intercept']))
    p = 1 / (1 + np.exp(-(state['logit_intercept'] + state['logit_coef'] * margin)))
    return dict(home_margin=r4(margin), total=r4(total), home_win=r4(p))


# ---------------------------------------------------------------- kalshi
def readable(m: dict, side: str, names: dict) -> str:
    k = m.get('strike')
    team = names.get(m.get('team'), m.get('yes_label') or m.get('team'))
    if m['kind'] == 'total' and k is not None:
        return f"{'Over' if side == 'yes' else 'Under'} {k:g} total points"
    if m['kind'] == 'spread' and k is not None:
        return f'{team} wins by {k + 0.5:g}+' if side == 'yes' else f'{team} does not win by {k + 0.5:g}+'
    if m['kind'] == 'moneyline':
        return f'{team} wins' if side == 'yes' else f'{team} does not win'
    return m.get('title') or m['ticker']


def make_leg(m: dict, side: str, p: float, why: dict, game: dict) -> dict | None:
    ask = m['yes_ask'] if side == 'yes' else m['no_ask']
    bid = m['yes_bid'] if side == 'yes' else m['no_bid']
    if ask is None or not 0 < ask < 1:
        return None
    fee = kalshi.fee_per_contract(ask, multiplier=m.get('fee_multiplier', 1.0))
    mid = None
    if m['yes_bid'] is not None and m['yes_ask'] is not None and m['yes_ask'] > 0:
        ym = (m['yes_bid'] + m['yes_ask']) / 2
        mid = ym if side == 'yes' else 1 - ym
    names = {game['away_code']: game['away'], game['home_code']: game['home']}
    return dict(ticker=m['ticker'], url=m.get('url'), side=side, label=readable(m, side, names), market=m.get('title'),
                kind=m['kind'], sport='cfb', game=f"{game['away']} @ {game['home']}", game_key=game['key'], date=m['date'],
                occurs=m.get('occurs'), strike=m.get('strike'), team=names.get(m.get('team')),
                ask=r4(ask), bid=r4(bid), fee=r4(fee), cost=r4(ask + fee), market_prob=r4(mid), model_prob=r4(p),
                edge=r4(p - ask - fee), ev_per_dollar=r4(p / (ask + fee) - 1), open_interest=m.get('open_interest'),
                volume=m.get('volume'), why=why, flags=list(game['flags']))


def find_cfbd(sched: list, date: str, a_name: str, h_name: str):
    """CFBD game for a Kalshi event: same date (+-1 day), both teams matched by name, either order."""
    day = datetime.fromisoformat(date).date()
    na, nh = norm(a_name), norm(h_name)
    best, best_score, best_swap = None, 0.0, False
    for g in sched:
        try:
            gd = datetime.fromisoformat(g['startDate'].replace('Z', '+00:00')).astimezone(timezone(timedelta(hours=-5))).date()
        except (KeyError, ValueError, AttributeError):
            continue
        if abs((gd - day).days) > 1:
            continue
        gh, ga = norm(g.get('homeTeam')), norm(g.get('awayTeam'))
        for x, y, swapped in ((na, nh, False), (nh, na, True)):
            s = difflib.SequenceMatcher(None, x, ga).ratio() + difflib.SequenceMatcher(None, y, gh).ratio()
            if x == ga and y == gh:
                s = 3
            elif x == ga or y == gh:
                s = max(s, 2.2) if min(difflib.SequenceMatcher(None, x, ga).ratio(), difflib.SequenceMatcher(None, y, gh).ratio()) >= 0.6 else s
            if s > best_score:
                best, best_score, best_swap = g, s, swapped
    if best is None or best_score < 2.2:
        return None, False, False
    return best, best_score < 3, best_swap


def _market_of(ticker: str) -> str:
    """One game's winner, spread or total: Kalshi's event ticker, shared by every line of that market."""
    return str(ticker).rsplit('-', 1)[0]


def shown_picks(ledger: list) -> dict:
    """Model picks the Pick tracker already holds: market -> (ticker, side) first shown."""
    out = {}
    for e in ledger or []:
        if e.get('category') == 'model_pick' and e.get('sport') == 'cfb':
            out.setdefault(_market_of(e['ticker']), (e['ticker'], e['side']))
    return out


def choose_top(legs: list, shown: dict | None = None) -> list:
    """Model picks (legs sorted by edge): near even money, one per game. v0.21.30: a game's winner,
    spread or total keeps the first bet shown. Another line or side of it later is skipped, so one
    game never holds both the over and the under."""
    top, used = [], set()
    for lg in legs:
        bet = (lg['ticker'], lg['side'])
        if (not TOP_PRICE[0] <= lg['ask'] <= TOP_PRICE[1] or (lg['open_interest'] or 0) < TOP_MIN_OI or lg['game_key'] in used
                or (shown or {}).get(_market_of(lg['ticker']), bet) != bet):
            continue
        top.append(lg); used.add(lg['game_key'])
        if len(top) == TOP_N:
            break
    return top


def build(snap: dict, target: str, sched: list, cur_lines: dict, results: dict | None, cal: dict | None,
          data_info: dict, now: datetime | None = None, ledger: list | None = None) -> dict:
    now = now or now_utc()
    last_day = (datetime.fromisoformat(target) + timedelta(days=DAYS_AHEAD)).date().isoformat()
    markets = [m for m in snap['markets'] if m['sport'] == 'cfb' and target <= m['date'] <= last_day]
    state = (results or {}).get('forecast_state')
    notes = []
    if not results or not state:
        notes.append('The college football model file is missing. '
                     'Kalshi prices are shown, but no picks or parlay are made without the model and sportsbook lines.')
    elif not cal:
        notes.append('No line backtest yet (needs CFBD lines for past seasons), so picks use the sportsbook line only with a pooled spread of outcomes.')

    events = {}
    for m in markets:
        ev = m['event'].split('-', 1)[1]
        events.setdefault(ev, []).append(m)
    games, legs = [], []
    for ev, ms in sorted(events.items(), key=lambda kv: (kv[1][0]['date'], kv[0])):
        ml = [m for m in ms if m['kind'] == 'moneyline']
        code_name = {m['team']: (m.get('yes_label') or m['team']) for m in ml if m.get('team')}
        any_m = ms[0]
        away_code, home_code = any_m.get('away_code'), any_m.get('home_code')
        if not away_code or not home_code:
            pair = kalshi.split_teams(any_m['event_teams'], set(code_name))
            if not pair:
                continue
            away_code, home_code = pair
        k_away, k_home = code_name.get(away_code, away_code), code_name.get(home_code, home_code)
        flags = []
        cg, fuzzy, swapped = find_cfbd(sched, any_m['date'], k_away, k_home) if sched else (None, False, False)
        if swapped:  # Kalshi listed the home team first
            away_code, home_code = home_code, away_code
        fcs = bool(cg) and 'fbs' not in (cg.get('homeClassification'), cg.get('awayClassification'))
        g = dict(key=f"cfb:{any_m['date']}:{any_m['event_teams']}", event=f'KXNCAAFGAME-{ev}',
                 date=any_m['date'], away_code=away_code, home_code=home_code,
                 away=(cg['awayTeam'] if cg else code_name.get(away_code, away_code)),
                 home=(cg['homeTeam'] if cg else code_name.get(home_code, home_code)),
                 espn_names=[code_name.get(away_code, away_code), code_name.get(home_code, home_code)],
                 cfbd_id=cg.get('id') if cg else None, kickoff_utc=cg.get('startDate') if cg else None,
                 neutral=cg.get('neutralSite') if cg else None, venue=cg.get('venue') if cg else None,
                 notes=cg.get('notes') if cg else None, postseason=(cg.get('seasonType') == 'postseason') if cg else None,
                 fcs=fcs, line=None, model=None, blend=None, win=None, kalshi_win=None, outlook=None,
                 best_leg=None, legs=[], flags=flags,
                 url=f'https://kalshi.com/markets/kxncaafgame/event/kxncaafgame-{ev.lower()}')
        # Kalshi's occurrence time is not the kickoff (it is set after the expected finish),
        # so without the schedule the kickoff stays unknown; it is only used for the started check.
        g['_occurs'] = any_m.get('occurs')
        if fuzzy:
            flags.append(f"Team names matched approximately (Kalshi {k_away} / {k_home} to {g['away']} / {g['home']}).")
        names = {away_code: g['away'], home_code: g['home']}
        # Kalshi win prices (mid).
        kw = {}
        for m in ml:
            if m['yes_bid'] is not None and m['yes_ask'] is not None and m['team'] in names:
                kw[names[m['team']]] = r4((m['yes_bid'] + m['yes_ask']) / 2)
        g['kalshi_win'] = kw or None
        games.append(g)
        if fcs:
            g['flags'].append('FCS game: the model covers FBS teams only. Kalshi prices shown, no pick.')
            continue
        if not cg:
            if sched:
                flags.append('Not found in the CollegeFootballData schedule.')
            continue
        ln = cur_lines.get(cg['id'])
        g['line'] = ln
        mdl = model_forecast(state, cg.get('homeId'), cg.get('awayId'), bool(cg.get('neutralSite')), cg.get('startDate')) if state else None
        g['model'] = mdl
        if not ln:
            # v0.21.22: no line means no blended pick. The site follows Kalshi's price on the game card
            # instead of showing the team model on its own (it lost to the market both seasons).
            flags.append('No sportsbook line yet, so no Kalshi bets are picked in this game.')
            continue
        far_m = bool(mdl) and abs(mdl['home_margin'] - ln['spread_home']) > MODEL_LINE_GAP['margin']
        far_t = bool(mdl) and ln['total'] is not None and abs(mdl['total'] - ln['total']) > MODEL_LINE_GAP['total']
        # A model that far from the line is missing news: do not let it move the number.
        wm = cal['weights']['margin'] if cal and mdl and not far_m else 0.0
        wt = cal['weights']['total'] if cal and mdl and ln['total'] is not None and not far_t else 0.0
        bm = ln['spread_home'] + wm * ((mdl['home_margin'] if mdl else ln['spread_home']) - ln['spread_home'])
        btot = None if ln['total'] is None else ln['total'] + wt * ((mdl['total'] if mdl else ln['total']) - ln['total'])
        g['blend'] = dict(home_margin=r4(bm), total=r4(btot))
        if cal:
            rm = similar_resid(cal['line_m'], cal['resid_m'], ln['spread_home'], True)
            rt = similar_resid(cal['line_t'], cal['resid_t'], ln['total'], False) if btot is not None else None
        else:  # fallback: normal-ish spread of outcomes typical of college football
            rng = np.random.default_rng(7)
            rm = np.round(rng.normal(0, 15.5, 4000)); rt = np.round(rng.normal(0, 16.5, 4000))
        p_home = prob_above(bm, rm, 0)
        g['win'] = {g['home']: r4(p_home), g['away']: r4(1 - p_home)}
        line_p = prob_above(ln['spread_home'], rm, 0)
        if g['home'] in kw and abs(kw[g['home']] - line_p) > KALSHI_LINE_GAP:
            flags.append(f"Kalshi's win price ({kw[g['home']]:.0%} {g['home']}) is more than 7 points from what the sportsbook line implies "
                         f"({line_p:.0%}). One of them has news (injury, opt-out or line move): left out.")
        if far_m:
            flags.append(f"Our model and the sportsbook line are {abs(mdl['home_margin'] - ln['spread_home']):.0f} points apart on the margin: "
                         'the model is likely missing news (injuries, opt-outs, a new QB). Left out.')
        if far_t:
            flags.append(f"Our model and the sportsbook total are {abs(mdl['total'] - ln['total']):.0f} points apart: left out.")
        if mdl is None and state:
            g['model_note'] = 'No model forecast for this game, so our pick follows the sportsbook line.'
        if g['postseason']:
            g['layoff_note'] = 'Bowl/playoff game: teams have had weeks off and some players opt out; the sportsbook line sees that and our pick leans on it.'
        g['outlook'] = outlook(g, ln, mdl, g['blend'], kw)
        why = dict(source='line+model' if mdl and cal else 'line only', line_margin=ln['spread_home'], model_margin=mdl and mdl['home_margin'],
                   blend_margin=r4(bm), line_total=ln['total'], model_total=mdl and mdl['total'], blend_total=r4(btot),
                   weight_on_model=r4(wm), weight_on_model_total=r4(wt), backtest_games=cal['games'] if cal else 0,
                   similar_games=int(len(rm)), provider=ln.get('provider'))
        if g['kickoff_utc']:
            started = datetime.fromisoformat(g['kickoff_utc'].replace('Z', '+00:00')) <= now
        else:
            started = bool(g['_occurs']) and datetime.fromisoformat(g['_occurs'].replace('Z', '+00:00')) - timedelta(hours=4) <= now
        if started:
            flags.append('Game has started: no picks.')
        rawm = mdl['home_margin'] if mdl else None
        rawt = mdl['total'] if mdl else None
        for m in ms:
            raw = None
            if m['kind'] == 'moneyline' and m.get('team') in names:
                home_side = names[m['team']] == g['home']
                py = p_home if home_side else 1 - p_home
                if rawm is not None:
                    raw = prob_above(rawm, rm, 0) if home_side else 1 - prob_above(rawm, rm, 0)
            elif m['kind'] == 'spread' and m.get('team') in names and m.get('strike') is not None:
                sign = 1 if names[m['team']] == g['home'] else -1
                py = prob_above(sign * bm, sign * rm, m['strike'])
                if rawm is not None:
                    raw = prob_above(sign * rawm, sign * rm, m['strike'])
            elif m['kind'] == 'total' and m.get('strike') is not None and btot is not None:
                py = prob_above(btot, rt, m['strike'])
                if rawt is not None:
                    raw = prob_above(rawt, rt, m['strike'])
            else:
                continue
            w = dict(why)
            if m['kind'] != 'total' and m.get('team') in names and names[m['team']] == g['away']:
                for k in ('line_margin', 'model_margin', 'blend_margin'):  # margins for the team named in the bet
                    w[k] = None if w[k] is None else -w[k]
            for side, p in (('yes', py), ('no', 1 - py)):
                lg = make_leg(m, side, p, w, g)
                if lg:
                    lg['model_raw'] = None if raw is None else r4(raw if side == 'yes' else 1 - raw)
                    legs.append(lg)
    # Clean legs: no game flags, enough contracts open, game not started.
    gflags = {g['key']: g['flags'] for g in games}
    for lg in legs:
        lg['flags'] = list(gflags.get(lg['game_key'], []))
    clean = [lg for lg in legs if not lg['flags'] and (lg['open_interest'] or 0) >= LEG_MIN_OI]
    clean.sort(key=lambda x: -x['edge'])
    seen, picks = set(), []
    for lg in clean:  # one side per contract
        if lg['ticker'] in seen or lg['edge'] <= 0:
            continue
        seen.add(lg['ticker']); picks.append(lg)
    for g in games:
        mine = [lg for lg in picks if lg['game_key'] == g['key']]
        g['legs'] = mine[:3]
        g['best_leg'] = mine[0] if mine else None
        even = [lg for lg in mine if TOP_PRICE[0] <= lg['ask'] <= TOP_PRICE[1]]
        g['best_even_leg'] = even[0] if even else None
    day = [lg for lg in picks if lg['date'] == target]
    top = choose_top(day, shown_picks(ledger))
    # v0.21.39: a parlay never bets against our pick on the same game.
    ours = {g['key']: kalshi.favourite(g.get('kalshi_win')) for g in games}
    agree = [lg for lg in day if not kalshi.against_pick(lg, ours.get(lg['game_key']))]
    parlay = make_parlay(agree, PARLAY_BAND, 'College football parlay', 'Aims for about 2x your money. Every leg has the model above Kalshi\'s price after fees.')
    alt = make_parlay(agree, ALT_BAND, 'Bigger-payout version', 'About 3x. Hits less often.')
    parlay_note = None
    if not state:
        parlay_note = 'No parlay yet: the college football model file is missing.'
    elif not parlay:
        parlay_note = f'No parlay for {target}: no set of 2-4 legs that each beat Kalshi pays about 2x. No bet is better than a forced one.'
    if state and not parlay:
        notes.append(f'No parlay today: no set of legs on {target} with the model above Kalshi\'s price pays close to 2x. No bet is better than a forced one.')
    data_info = dict(data_info, model=(state or {}).get('model'), latest_completed_game=(results or {}).get('latest_completed_game'))
    by_event = {}
    for m in markets:
        by_event.setdefault(m['event_teams'], []).append(m)
    for g in games:
        g.pop('_occurs', None)
        to_shared_schema(g, by_event.get(g['key'].rsplit(':', 1)[1], []))
    for lg in {id(x): x for x in legs + picks}.values():
        if 'game_names' not in lg:
            lg['game_names'] = lg['game']
            gg = next((x for x in games if x['key'] == lg['game_key']), None)
            if gg:
                lg['game'] = f"{gg['away']} @ {gg['home']}"
    return dict(schema_version=1, sport='cfb', generated_at=now.isoformat(timespec='seconds'), date=target,
                dates=sorted({g['date'] for g in games}), kalshi_retrieved_at=snap['retrieved_at'], kalshi_errors=snap.get('errors', []),
                fee_note=snap.get('fee_note'), markets_seen=len(markets), legs_priced=len(legs), legs_flagged=len(legs) - len(clean),
                data=data_info,
                calibration=None if not cal else dict(games=cal['games'], seasons=cal['seasons'], weights={k: r4(v) for k, v in cal['weights'].items()},
                                                      folds=cal['folds'], resid_sd=cal['resid_sd']),
                games=games, picks=picks[:40], parlay_pool=kalshi.parlay_pool([lg for lg in clean if lg['date'] == target], LEG_MIN_OI), top_picks=top, leans=top, parlay=parlay, parlay_alt=alt, parlay_note=parlay_note, notes=notes,
                data_through=(results or {}).get('latest_completed_game'), model=(state or {}).get('model'),
                settings=dict(pick_price=TOP_PRICE, top_price=TOP_PRICE, parlay_band=PARLAY_BAND, alt_band=ALT_BAND, leg_price=LEG_PRICE, leg_min_oi=LEG_MIN_OI, max_legs=MAX_LEGS),
                disclaimer='Model estimates, not guarantees. Edges of a few cents are small, and a parlay that pays 2x loses about half the time.')


def mid(m):
    return None if m.get('yes_bid') is None or m.get('yes_ask') is None else (m['yes_bid'] + m['yes_ask']) / 2


def to_shared_schema(g: dict, ms: list) -> None:
    """Add the keys kalshi_sport.js reads (shared with the NBA picks): codes in away/home,
    names in away_name/home_name, our blended numbers in model, the team model in team_model."""
    g['away_name'], g['home_name'] = g['away'], g['home']
    g['away'], g['home'] = g['away_code'], g['home_code']
    g['start'] = g['kickoff_utc']
    g['team_model'] = g['model']
    b, w = g.get('blend'), g.get('win')
    g['model'] = None if not (b and w) or b.get('total') is None else dict(
        home_win=w[g['home_name']], home_margin=b['home_margin'], total=b['total'])
    g['kalshi_home_win'] = (g.get('kalshi_win') or {}).get(g['home_name'])
    fav = None
    if g['kalshi_home_win'] is not None:
        fav = g['home'] if g['kalshi_home_win'] >= 0.5 else g['away']
    sp = [m for m in ms if m['kind'] == 'spread' and m.get('team') == fav and m.get('strike') is not None and mid(m) is not None]
    g['quotes'] = kalshi.quotes(ms)
    g['kalshi_spread'] = None
    if sp:
        m = min(sp, key=lambda m: abs(mid(m) - 0.5))
        g['kalshi_spread'] = dict(team=fav, points=m['strike'])
    tot = [m for m in ms if m['kind'] == 'total' and m.get('strike') is not None and mid(m) is not None]
    g['kalshi_total'] = min(tot, key=lambda m: abs(mid(m) - 0.5))['strike'] if tot else None
    g.setdefault('best_even_leg', None)
    soft = []
    if g.get('layoff_note'):
        soft.append(g['layoff_note'])
    if g.get('model_note'):
        soft.append(g['model_note'])
    g['flags_soft'] = soft


def outlook(g, ln, mdl, blend, kw):
    m = (blend or mdl or {}).get('home_margin')
    if m is None:
        return None
    fav, by = (g['home'], m) if m >= 0 else (g['away'], -m)
    win = (g.get('win') or {}).get(fav) if g.get('win') else (mdl['home_win'] if fav == g['home'] else 1 - mdl['home_win'])
    tot = (blend or mdl or {}).get('total')
    parts = [f"{fav} by {by:.1f}, {win:.0%} to win" + (f" (Kalshi {kw[fav]:.0%})" if fav in kw else '') + '.']
    if ln:
        lf = g['home'] if ln['spread_home'] >= 0 else g['away']
        parts.append(f"Sportsbook: {lf} -{abs(ln['spread_home']):g}" + (f", total {ln['total']:g}" if ln['total'] is not None else '') + '.')
    return dict(favourite=fav, favourite_win=r4(win), kalshi_win=kw.get(fav), margin=r4(by), total=r4(tot),
                total_line=ln and ln['total'], text=' '.join(parts))


def make_parlay(legs: list, band: tuple, name: str, about: str) -> dict | None:
    """Best set of 2-4 legs (one per game, every leg edge > 0) whose combined price is inside band."""
    cands = [lg for lg in legs if lg['edge'] > 0 and LEG_PRICE[0] <= lg['ask'] <= LEG_PRICE[1] and (lg['open_interest'] or 0) >= LEG_MIN_OI]
    by_game = {}
    for lg in sorted(cands, key=lambda x: -x['model_prob']):
        by_game.setdefault(lg['game_key'], []).append(lg)
    pool = [lg for v in by_game.values() for lg in v[:6]][:40]
    best, best_key = None, None
    for n in range(MIN_LEGS, MAX_LEGS + 1):
        for combo in itertools.combinations(pool, n):
            if len({c['game_key'] for c in combo}) < n:
                continue
            price = float(np.prod([c['ask'] for c in combo]))
            if not band[0] <= price <= band[1]:
                continue
            prob = float(np.prod([c['model_prob'] for c in combo]))
            cost = float(np.prod([c['cost'] for c in combo]))
            key = (prob / cost, prob)  # best expected return, then highest chance
            if best_key is None or key > best_key:
                best, best_key = combo, key
    if not best:
        return None
    prob = float(np.prod([c['model_prob'] for c in best])); price = float(np.prod([c['ask'] for c in best]))
    cost = float(np.prod([c['cost'] for c in best]))
    mk = [c['market_prob'] for c in best]
    return dict(name=name, about=about, legs=list(best), combined_model_prob=r4(prob),
                combined_market_prob=r4(np.prod(mk)) if all(x is not None for x in mk) else None,
                price_product=r4(price), price_with_fees=r4(cost), payout_multiple=r4(1 / price), ev_per_dollar=r4(prob / cost - 1),
                target_multiple=round(1 / np.mean(band), 1),
                rule=f'{MIN_LEGS}-{MAX_LEGS} legs, one per game, each with the model above the Kalshi price plus fee, each priced '
                     f'{LEG_PRICE[0]:.2f}-{LEG_PRICE[1]:.2f} with {LEG_MIN_OI}+ contracts open and no data flags; combined price '
                     f'{band[0]:.2f}-{band[1]:.2f}. Among those, the set with the best expected return.',
                note='Combined chance assumes the games are independent. Kalshi quotes its own combo price, which can differ from '
                     'the product of single prices: check it in the app before buying.')


def pick_date(snap: dict, now: datetime | None = None) -> str:
    """Today (US Eastern, like Kalshi's tickers); if every game today has started, the next day with games."""
    now = now or now_utc()
    today = (now - timedelta(hours=5)).date()
    for d in range(DAYS_AHEAD + 1):
        day = (today + timedelta(days=d)).isoformat()
        if any(m['sport'] == 'cfb' and m['date'] == day and m.get('occurs') and
               datetime.fromisoformat(m['occurs'].replace('Z', '+00:00')) > now for m in snap['markets']):
            return day
    return today.isoformat()


def load_games(cache: Path) -> list:
    """Completed regular-season FBS games from the CFB team engine's caches."""
    from cfb import normalize
    out = []
    for y in HIST_YEARS:
        p = cache / f'cfb_games_{y}.json'
        if p.exists():
            try:
                out.extend(normalize(json.loads(p.read_text()), y))
            except ValueError as e:
                print(f'Skipping cached {y} games: {e}', file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--date', help='slate date YYYY-MM-DD (default: next day with games)')
    ap.add_argument('--offline', action='store_true', help='use cached Kalshi prices and CFBD files only')
    ap.add_argument('--snapshot', type=Path, help='use a saved Kalshi snapshot')
    ap.add_argument('--output', type=Path, default=ROOT / 'cfb_picks_results.json')
    a = ap.parse_args()
    cache = ROOT / 'cache'; cache.mkdir(exist_ok=True)
    key = os.environ.get('CFBD_API_KEY', '').strip()
    if a.snapshot:
        snap = json.loads(a.snapshot.read_text())
    elif a.offline:
        saved = sorted(cache.glob('kalshi_cfb_*.json'))
        if not saved:
            raise SystemExit('--offline needs a saved Kalshi snapshot (cache/kalshi_cfb_*.json); Kalshi prices are live data.')
        snap = json.loads(saved[-1].read_text())
        print(f"Offline: Kalshi prices saved at {snap['retrieved_at']}; they may be stale.")
    else:
        snap = kalshi.snapshot(list(SERIES))
        if snap['errors'] and not snap['markets']:
            raise SystemExit(f"Kalshi download failed: {snap['errors']}")
        (cache / f"kalshi_cfb_{now_utc():%Y-%m-%d}.json").write_text(json.dumps(snap))
    target = a.date or pick_date(snap)
    season = int(target[:4]) if int(target[5:7]) >= 7 else int(target[:4]) - 1
    if not key and not a.offline:
        print('No CFBD key (run bash configure_cfb.command): schedule and lines from ESPN only.', file=sys.stderr)
    info = dict(cfbd_games_updated=None, lines_updated=None, line_source=None)
    # v0.21.38: each step stands alone, so one refused download no longer removes the rest.
    sched, info['cfbd_games_updated'] = cached(cache, f'cfb_schedule_{season}.json', '/games', dict(year=season, seasonType='both'), key, SCHEDULE_HOURS, a.offline)
    raw_cur, at = cached(cache, f'cfb_lines_{season}.json', '/lines', dict(year=season, seasonType='both'), key, LINES_HOURS, a.offline)
    hist = lines_by_game(raw_cur)
    fresh = at and now_utc() - datetime.fromisoformat(at) < timedelta(hours=LINE_MAX_HOURS)
    cur_lines = dict(hist) if fresh or a.offline else {}
    if cur_lines:
        info.update(lines_updated=at, line_source='CollegeFootballData')
    sched = sched or []
    if not a.offline:
        last = (datetime.fromisoformat(target) + timedelta(days=DAYS_AHEAD)).date().isoformat()
        days = sorted({m['date'] for m in snap['markets'] if m['sport'] == 'cfb' and target <= m['date'] <= last})
        sched, cur_lines, got = add_espn(sched, cur_lines, days)
        if got:
            info.update(lines_updated=got, line_source='ESPN')
    cal = None
    try:
        for y in HIST_YEARS:
            if y < season:
                raw, _ = cached(cache, f'cfb_lines_{y}.json', '/lines', dict(year=y, seasonType='regular'), key, None, a.offline)
                hist.update(lines_by_game(raw))
        games = load_games(cache)
        cal = backtest(games, hist) if games else None
    except Exception as e:  # keep Kalshi prices and lines; say why the backtest is missing
        print(f'Line backtest failed ({type(e).__name__}: {e}).', file=sys.stderr)
    results_path = ROOT / 'cfb_results.json'
    results = json.loads(results_path.read_text()) if results_path.exists() else None
    try:
        ledger = json.loads((ROOT / 'tracker_results.json').read_text()).get('ledger')
    except (OSError, ValueError):
        ledger = None   # no pick record yet
    out = build(snap, target, sched, cur_lines, results, cal, info, ledger=ledger)
    tmp = a.output.with_suffix('.tmp'); tmp.write_text(json.dumps(out, indent=1, allow_nan=False)); tmp.replace(a.output)
    print(f"Saved {a.output}: {len(out['games'])} games from {target}, {len(out['picks'])} picks with an edge, {out['legs_flagged']} legs left out.")
    if out['calibration']:
        c = out['calibration']
        print(f"Backtest: {c['games']} games {c['seasons'][0]}-{c['seasons'][-1]}, weight on model: margin {c['weights']['margin']}, total {c['weights']['total']}.")
    for lg in out['top_picks']:
        print(f"  Pick: {lg['label']} ({lg['game']}) buy {lg['side'].upper()} at {lg['ask']:.2f}, model {lg['model_prob']:.0%}, edge {lg['edge'] * 100:+.1f}c")
    p = out['parlay']
    if p:
        print(f"Parlay: {len(p['legs'])} legs, model {p['combined_model_prob']:.1%}, pays about {p['payout_multiple']:.2f}x.")
    for n in out['notes']:
        print('Note:', n)


if __name__ == '__main__':
    main()
