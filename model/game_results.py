"""v0.21.12 Game results: what we predicted before each game, and whether it was right.

v0.21.22: the board grades OUR PICK only, the same blended prediction the site shows in
its "Our pick" box (team model blended with the market, weighted by past accuracy).
The raw team model's own winner, spread and total calls are no longer graded: over
1,038 NFL games (2023-2026, walk-forward, against closing lines) its spread calls hit
49% and its total calls 52.5%, coin flips, and three per game made one correlated day
look like 8-18.

For every NFL, NBA and college football game the site covers, this keeps our last
pregame prediction (`pick`: home_win, home_margin, total) and, once the game is final,
grades it:
  winner  the side our pick gives the higher win chance (moneyline)
  spread  our margin against the market line: the side it says covers
  total   our total against the market total: over or under
When our number equals the line (the blend gives the model no weight there, e.g. the NFL
margin and everything in the NBA) there is no spread or total call for that game.
Games saved before v0.21.22 have no `pick`; theirs is rebuilt from the market prices
saved before kickoff (Kalshi win price, then the line), which is what the blend
followed: the NBA blend gives the model 0% weight, NFL 0% on the margin, college
football about 9%.

v0.21.32: every priced game has one main pick (`main`), the bet to make from -150 to +150:
our pick to win when Kalshi sells it for 40c to 60c, otherwise the same team on the Kalshi
spread closest to -150 without going past it. The first one found is kept until the game
starts, and it is the winner or spread call that gets graded. main.own is our own model's
chance for that bet, with no market price in it; recommend.py turns it into Best Pick,
Lean or Pass. No main pick is saved while nothing in that range is for sale.

Honesty rules:
 - A prediction is only saved from a file that was generated before kickoff. Until
   kickoff a newer pregame file replaces the snapshot; after kickoff it is frozen.
 - A graded game is never changed again (validate() refuses it).
 - Final scores come from ESPN's public scoreboard. If ESPN can't be reached the game
   stays pending; nothing is guessed.

Reads (from the folder it runs in):
  nfl_results.json            NFL team model (scores, win chance)
  daily_picks_results.json    NFL sportsbook line and total, Kalshi win prices
  nba_picks_results.json      NBA model and Kalshi line, total and win price
  cfb_picks_results.json      college football model and Kalshi line, total and win price
  game_results.json           this file's previous output (the archive)
Writes game_results.json.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist
from zoneinfo import ZoneInfo

OUTPUT = 'game_results.json'
ET = ZoneInfo('America/New_York')
KEEP_DAYS = 200               # archive window
MAX_PRICE = 0.60             # -150: a call priced above this is info only, not a pick
MIN_PRICE = 0.40             # +150: the other end of the main pick's range
MAX_GAP = 0.10               # a spread with a wider bid-ask gap has no real price yet
# How far a final margin lands from our model's margin (standard deviation, past games).
MARGIN_SD = {'nfl': 13.0, 'nba': 14.9, 'cfb': 16.5}
GRADE_AFTER = timedelta(hours=2)   # don't ask ESPN before a game could be over
HIT, MISS, PUSH, PENDING, NO_PICK = 'hit', 'miss', 'push', 'pending', 'no_pick'
UA = 'juniors-locks/1.0'
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/{route}/scoreboard?dates={day}&limit=300{extra}'
ROUTES = {'nfl': ('football/nfl', ''), 'nba': ('basketball/nba', ''),
          'cfb': ('football/college-football', '&groups=80')}
# ESPN abbreviations -> the codes the site's files use (same maps as daily_picks.js,
# kalshi_sport.js and cfb_picks.js).
CODE = {
    'nfl': {'LAR': 'LA', 'WSH': 'WAS', 'JAC': 'JAX', 'LVR': 'LV'},
    'nba': {'GS': 'GSW', 'NY': 'NYK', 'NO': 'NOP', 'SA': 'SAS', 'UTAH': 'UTA', 'WSH': 'WAS', 'BK': 'BKN', 'PHO': 'PHX'},
    'cfb': {'MTSU': 'MTU', 'M-OH': 'MOH', 'UL': 'ULL', 'UL MON': 'ULM', 'MIA (OH)': 'MOH'},
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='seconds')


def parse_time(s):
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def r2(x):
    v = num(x)
    return None if v is None else round(v, 2)


def r4(x):
    v = num(x)
    return None if v is None else round(v, 4)


def et_date(t: datetime) -> str:
    return t.astimezone(ET).date().isoformat()


def read(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def norm(s) -> str:
    return ''.join(ch for ch in str(s or '').lower() if ch.isalnum())


def fmt_line(x: float) -> str:
    """-3.5 -> '−3.5', 3 -> '+3', 0 -> 'PK'."""
    if x == 0:
        return 'PK'
    v = ('%g' % abs(x))
    return ('+' if x > 0 else '−') + v


# ------------------------------------------------------------------ grading
def blend(model: dict, market: dict, w_margin: float = 0.0, w_total: float = 0.0) -> dict:
    """Our pick from the team model and the market, with the model's weight on margin and total.
    Win chance: Kalshi's price when there is one (the blend follows it), else the model's."""
    m, t, p = num(model.get('home_margin')), num(model.get('total')), num(model.get('home_win'))
    h, tl, kh = num(market.get('spread_home')), num(market.get('total')), num(market.get('kalshi_home_win'))
    margin = m if h is None else (-h if m is None else w_margin * m + (1 - w_margin) * -h)
    total = t if tl is None else (tl if t is None else w_total * t + (1 - w_total) * tl)
    return dict(home_win=r4(kh if kh is not None else p), home_margin=r2(margin), total=r2(total))


def our_pick(rec: dict) -> dict:
    """The saved pick, or (games saved before v0.21.22) one rebuilt from the saved market prices."""
    if rec.get('pick'):
        return rec['pick']
    return blend(rec.get('model') or {}, rec.get('market') or {})


def predictions(model: dict, market: dict, away: str, home: str, lean: dict | None = None) -> list:
    """Our graded calls for one game (no result yet): winner, spread and total, all from our pick.
    model: our pick (home_margin, total, home_win; any may be None). market: spread_home, total, kalshi_home_win.
    lean: the team model's own numbers. v0.21.24: where our number equals the line, the spread or
    total is still graded, on the side the model leaned to before blending (junior wants every
    row to say Hit or Miss)."""
    out = []
    m, t, p = num(model.get('home_margin')), num(model.get('total')), num(model.get('home_win'))
    # Winner: the higher win chance; the projected margin breaks a missing or 50/50 chance.
    side = None
    if p is not None and p != 0.5:
        side = 'home' if p > 0.5 else 'away'
    elif m is not None and m != 0:
        side = 'home' if m > 0 else 'away'
    if side:
        team = home if side == 'home' else away
        kh = num(market.get('kalshi_home_win'))
        price = None if kh is None else (kh if side == 'home' else 1 - kh)
        out.append(dict(market='winner', side=side, pick=team, label=team + ' to win',
                        model_prob=r4(None if p is None else (p if side == 'home' else 1 - p)),
                        price=r4(price), playable=price is None or price <= MAX_PRICE))
    # Spread: our margin against the market line; home covers if (home margin + home spread) > 0.
    # Where our number equals the line (the blend gives the model no weight there) there is no call.
    h = num(market.get('spread_home'))
    lm = num((lean or {}).get('home_margin'))
    if m is not None and h is not None:
        by_lean = r2(m + h) == 0
        edge = (lm + h) if by_lean and lm is not None else (m + h)
        if r2(edge) != 0:
            side = 'home' if edge > 0 else 'away'
            team, line = (home, h) if side == 'home' else (away, -h)
            out.append(dict(market='spread', side=side, pick=team, line=line, spread_home=h,
                            label=team + ' ' + fmt_line(line), model_home_margin=r2(m), lean=by_lean, playable=True))
    # Total: over if our total is above the market total.
    t, tl = num(model.get('total')), num(market.get('total'))
    lt = num((lean or {}).get('total'))
    if t is not None and tl is not None:
        by_lean = r2(t - tl) == 0
        edge = (lt - tl) if by_lean and lt is not None else (t - tl)
        if r2(edge) != 0:
            side = 'over' if edge > 0 else 'under'
            out.append(dict(market='total', side=side, pick=side, line=tl,
                            label=('Over ' if side == 'over' else 'Under ') + ('%g' % tl), model_total=r2(t), lean=by_lean, playable=True))
    return out


def grade_one(pred: dict, away_pts: float, home_pts: float) -> str:
    margin = home_pts - away_pts
    if pred['market'] == 'winner':
        if margin == 0:
            return PUSH
        return HIT if (margin > 0) == (pred['side'] == 'home') else MISS
    if pred['market'] == 'spread':
        cover = margin + pred['spread_home']
        if cover == 0:
            return PUSH
        return HIT if (cover > 0) == (pred['side'] == 'home') else MISS
    if pred['market'] == 'total':
        total = away_pts + home_pts
        if total == pred['line']:
            return PUSH
        return HIT if (total > pred['line']) == (pred['side'] == 'over') else MISS
    return PENDING


# ------------------------------------------------------------------ main pick
def choose_main(side: str, team: str, quotes: dict | None) -> dict | None:
    """The bet from -150 to +150 on `team`: to win, or the posted spread closest to -150."""
    fits = lambda q: MIN_PRICE <= q['ask'] <= MAX_PRICE and q['ask'] - q['bid'] <= MAX_GAP + 1e-9
    win = ((quotes or {}).get('winner') or {}).get(team)
    if not win:
        return None
    if fits(win):
        return dict(win, market='winner', side=side, team=team, line=None)
    if win['ask'] <= MAX_PRICE:
        return None
    rungs = [q for q in quotes.get('spreads') or [] if q['team'] == team and fits(q)]
    if not rungs:
        return None
    q = max(rungs, key=lambda q: (q['ask'], -q['strike']))
    return dict({k: v for k, v in q.items() if k != 'strike'}, market='spread', side=side, line=-q['strike'])


def own_chance(sport: str, model: dict, main: dict):
    """Our own model's chance that the main pick hits. No market price goes in."""
    p, m = num(model.get('home_win')), num(model.get('home_margin'))
    home = main['side'] == 'home'
    if main['market'] == 'winner':
        return None if p is None else r4(p if home else 1 - p)
    sd = MARGIN_SD[sport]
    if sport != 'cfb' and p is not None:
        m = sd * NormalDist().inv_cdf(min(max(p, 0.01), 0.99))   # as tested: the margin that goes with our win chance
    if m is None:
        return None
    return r4(1 - NormalDist().cdf((-main['line'] - (m if home else -m)) / sd))


def set_main(rec: dict, old: dict | None, quotes: dict | None, at: str) -> None:
    """Keep the game's first main pick, or choose one. Its price now and our chance follow the newest file."""
    quotes = quotes or {}
    win = {s: ((quotes.get('winner') or {}).get(rec[s]) or ((old or {}).get('winner_quotes') or {}).get(s)) for s in ('home', 'away')}
    rec['winner_quotes'] = {s: q for s, q in win.items() if q}
    main = dict((old or {}).get('main') or {})
    if not main:
        side = next((p['side'] for p in predictions(our_pick(rec), rec['market'], rec['away'], rec['home']) if p['market'] == 'winner'), None)
        main = choose_main(side, rec[side], quotes) if side else None
        if not main:
            return
        main.update(picked_at=at)
    now = [q for q in [*(quotes.get('winner') or {}).values(), *(quotes.get('spreads') or [])] if q['ticker'] == main['ticker']]
    main['ask_now'] = now[0]['ask'] if now else main.get('ask_now', main['ask'])
    main['own'] = own_chance(rec['sport'], rec['model'], main)
    rec['main'] = main


def with_main(preds: list, rec: dict) -> list:
    """The saved main pick replaces the winner or spread call it stands for, and the winner call is on the same team."""
    main = rec.get('main')
    out = {p['market']: p for p in preds}
    if main:
        home, team = main['side'] == 'home', main['team']
        win = out.get('winner')
        if not win or win['side'] != main['side']:
            p, kh = num(rec['pick'].get('home_win')), num((rec.get('market') or {}).get('kalshi_home_win'))
            price = None if kh is None else (kh if home else 1 - kh)
            out['winner'] = dict(market='winner', side=main['side'], pick=team, label=team + ' to win',
                                 model_prob=r4(None if p is None else (p if home else 1 - p)), price=r4(price),
                                 playable=price is None or price <= MAX_PRICE)
        if main['market'] == 'spread':
            line = main['line']
            out['spread'] = dict(market='spread', side=main['side'], pick=team, line=line, spread_home=line if home else -line,
                                 label=team + ' ' + fmt_line(line), model_home_margin=r2(rec['pick'].get('home_margin')), lean=False, playable=True)
        out[main['market']].update(main=True, **{k: main[k] for k in ('ticker', 'url', 'ask', 'fee', 'own')})
    win = out.get('winner')
    quote = (rec.get('winner_quotes') or {}).get(win['side']) if win else None
    if quote and not win.get('main'):
        win.update({k: quote[k] for k in ('ticker', 'url', 'ask', 'fee')})
    return [out[k] for k in ('winner', 'spread', 'total') if k in out]


def grade(rec: dict) -> dict:
    """Fill each prediction's result and the game's summary from rec['final']."""
    f = rec.get('final')
    pick = our_pick(rec)
    rec['pick'] = pick
    preds = with_main(predictions(pick, rec.get('market') or {}, rec['away'], rec['home'], rec.get('model')), rec)
    for pr in preds:
        pr['result'] = grade_one(pr, f['away'], f['home']) if f else PENDING
    rec['predictions'] = preds
    rec['summary'] = {k: sum(1 for pr in preds if pr['result'] == k) for k in (HIT, MISS, PUSH, PENDING)}
    return rec


# ------------------------------------------------------------------ snapshots
def snap(sport, away, home, away_name, home_name, kickoff, generated, source, model, market, pick=None, quotes=None, version=None):
    return dict(key=f'{sport}:{et_date(kickoff)}:{away}@{home}', sport=sport, date=et_date(kickoff),
                away=away, home=home, away_name=away_name or away, home_name=home_name or home,
                kickoff=iso(kickoff), snapshot_at=iso(generated), source=source, model_version=version,
                model={k: r4(v) for k, v in model.items()}, market=market,
                pick=pick if pick is not None else blend(model, market), final=None, quotes=quotes)


def nfl_snapshots(results, picks):
    """NFL: the team model (same numbers as the game cards) plus the sportsbook line from the picks file."""
    out = []
    gen = parse_time((results or {}).get('generated_at'))
    wts = ((((picks or {}).get('calibration') or {}).get('nfl_team') or {}).get('weights') or {})
    w_m, w_t = num(wts.get('margin')) or 0.0, num(wts.get('total')) or 0.0
    lines = {}
    pgen = parse_time((picks or {}).get('generated_at'))
    for g in (picks or {}).get('games') or []:
        k = parse_time(g.get('kickoff_utc'))
        if not k or not pgen or pgen >= k:
            continue
        sp, tot = num(g.get('line_spread_home')), num(g.get('line_total'))
        kw = g.get('kalshi_win') or {}
        kh = num(kw.get(g['home']))
        # nflverse spread_line is the expected home margin (+3 = home favoured by 3),
        # so the home team's betting spread is its negative (home -3).
        o = g.get('outlook') or {}
        fw = num(o.get('favourite_win'))
        # The card's chance when Kalshi has no winner price: how often a team favoured by this line wins.
        outlook = None if fw is None else fw if o.get('favourite') == g['home'] else 1 - fw
        lines[(g['away'], g['home'], g.get('date'))] = dict(
            outlook_home_win=outlook, quotes=g.get('quotes'),
            kickoff=k, spread_home=None if sp is None else -sp, total=tot, spread_source='Sportsbook line (nflverse)',
            total_source='Sportsbook total (nflverse)', kalshi_home_win=kh,
            home_ml=num(g.get('home_moneyline')), away_ml=num(g.get('away_moneyline')), lines_at=iso(pgen))
    for f in (results or {}).get('forecasts') or []:
        ln = lines.get((f.get('away'), f.get('home'), f.get('date')))
        kick = ln['kickoff'] if ln else None
        if kick is None:
            # The team model file has no kickoff time; without the picks file we can't prove "before kickoff".
            continue
        if not gen or gen >= kick:
            continue
        hs, as_ = num(f.get('home_score')), num(f.get('away_score'))
        if hs is None or as_ is None:
            continue
        market = {k: v for k, v in ln.items() if k not in ('kickoff', 'outlook_home_win', 'quotes')}
        model = dict(away_score=as_, home_score=hs, home_margin=hs - as_, total=hs + as_,
                     home_win=num(f.get('home_win_probability')))
        pick = blend(model, market, w_m, w_t)
        if market['kalshi_home_win'] is None and ln['outlook_home_win'] is not None:
            pick['home_win'] = r4(ln['outlook_home_win'])
        out.append(snap('nfl', f['away'], f['home'], None, None, kick, gen, 'NFL team model', model, market, pick, ln['quotes'], (results or {}).get('model_version')))
    return out


def kalshi_sport_snapshots(sport, picks):
    """NBA and college football: the picks file has the model and Kalshi's main line and total."""
    out = []
    gen = parse_time((picks or {}).get('generated_at'))
    meta = (picks or {}).get('model')
    version = meta.get('name') if isinstance(meta, dict) else meta             # which model made these numbers
    w_nba = (num(meta.get('w')) if isinstance(meta, dict) else None) or 0.0   # NBA model weight (0 = follow Kalshi)
    for g in (picks or {}).get('games') or []:
        kick = parse_time(g.get('start'))
        if not kick or not gen or gen >= kick:
            continue
        m = g.get('team_model') if sport == 'cfb' and g.get('team_model') else g.get('model')
        if sport == 'cfb' and num(g.get('kalshi_home_win')) is None and not g.get('line'):
            continue   # no line and no Kalshi price: the card shows no pick, so there is nothing to grade
        if not m and (sport != 'cfb' or num(g.get('kalshi_home_win')) is None):
            continue
        m = m or {}   # college football against a team we don't model: the card follows Kalshi's price
        if sport == 'nba':
            model = dict(away_score=m.get('away_score'), home_score=m.get('home_score'),
                         home_margin=m.get('home_margin'), total=m.get('total'), home_win=m.get('home_win'))
            src = 'NBA team model'
        else:
            hw = m.get('home_win')
            if isinstance(hw, dict):
                hw = hw.get(g.get('home_name'))
            model = dict(home_margin=m.get('home_margin'), total=m.get('total'), home_win=hw)
            src = 'College football model' if g.get('team_model') else 'College football model (blended with lines)'
        if m and num(model.get('home_margin')) is None and num(model.get('home_win')) is None:
            continue
        sp = g.get('kalshi_spread') or None
        spread_home = None
        if sp and sp.get('team') in (g['home'], g['away']) and num(sp.get('points')) is not None:
            pts = num(sp['points'])
            if sport == 'nba' and 'strike' not in sp:
                # Files before v0.21.12 stored "win by N+" (strike + 0.5); Kalshi's contract is "wins by over strike".
                pts -= 0.5
            spread_home = -pts if sp['team'] == g['home'] else pts
        total, src_s, src_t = num(g.get('kalshi_total')), 'Kalshi main spread', 'Kalshi main total'
        if sport == 'cfb' and g.get('line'):
            # v0.21.29: Kalshi hasn't posted this one yet, but a sportsbook has: grade on the line the card shows.
            ln = g['line']
            book = ln.get('provider') or 'Sportsbook'
            if spread_home is None and num(ln.get('spread_home')) is not None:
                spread_home, src_s = 0.0 - num(ln['spread_home']), f'{book} spread'   # the file stores the home margin
            if total is None and num(ln.get('total')) is not None:
                total, src_t = num(ln['total']), f'{book} total'
        market = dict(spread_home=spread_home, total=total, spread_source=src_s, total_source=src_t,
                      kalshi_home_win=num(g.get('kalshi_home_win')), lines_at=iso(gen))
        if sport == 'nba':
            pick = blend(model, market, w_nba, w_nba)
            if num(g.get('blend_home_win')) is not None:
                pick['home_win'] = r4(num(g['blend_home_win']))
        else:
            # College football: the file's `model` is already the site's blend when `team_model` is present.
            b = g.get('model') or {}
            hw = b.get('home_win')
            if isinstance(hw, dict):
                hw = hw.get(g.get('home_name'))
            pick = dict(home_win=r4(num(hw)), home_margin=r2(num(b.get('home_margin'))), total=r2(num(b.get('total'))))
            if pick['home_win'] is None and pick['home_margin'] is None:
                pick = blend(model, market)
        out.append(snap(sport, g['away'], g['home'], g.get('away_name'), g.get('home_name'), kick, gen, src, model, market, pick, g.get('quotes'), version))
    return out


def merge(archive: dict, cand: dict) -> bool:
    """Put a pregame snapshot into the archive. Returns True if anything changed."""
    old = archive.get(cand['key'])
    if old and old.get('final'):
        return False                                   # graded: frozen
    if old and parse_time(old['snapshot_at']) >= parse_time(cand['snapshot_at']) and old.get('market') == cand.get('market'):
        if not old.get('pick') and old['snapshot_at'] == cand['snapshot_at']:
            old['pick'] = cand['pick']   # saved before v0.21.22: take the pick from the same pregame file
            return True
        return False
    if old:
        # Keep a market line the new file no longer carries (lines leave the file near kickoff).
        new_mk = cand.get('market') or {}
        mk = dict(old.get('market') or {})
        mk.update({k: v for k, v in new_mk.items() if v is not None})
        # v0.21.29: a kept line keeps the number we had against it, so its side cannot flip.
        kept = {f: old['pick'][f] for f, k in (('home_margin', 'spread_home'), ('total', 'total'))
                if num(new_mk.get(k)) is None and num(mk.get(k)) is not None and num((old.get('pick') or {}).get(f)) is not None}
        cand = dict(cand, market=mk, pick=dict(cand.get('pick') or {}, **kept))
        if parse_time(old['snapshot_at']) > parse_time(cand['snapshot_at']):
            cand = dict(cand, model=old['model'], snapshot_at=old['snapshot_at'], source=old['source'], model_version=old.get('model_version'),
                        pick=old.get('pick') or blend(old['model'], mk))
    rec = {k: v for k, v in cand.items() if k != 'quotes'}
    set_main(rec, old, cand.get('quotes'), cand['market'].get('lines_at') or cand['snapshot_at'])
    archive[cand['key']] = grade(rec)
    return True


# ------------------------------------------------------------------ final scores
def fetch_json(url, retries=2):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception as e:  # network error: retry once, then give up (game stays pending)
            last = e
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f'{url}: {last}')


def espn_finals(payload, sport):
    """Completed games in an ESPN scoreboard payload: list of dict(away, home, names, kickoff, scores)."""
    out = []
    cmap = CODE.get(sport, {})
    for e in (payload or {}).get('events') or []:
        st = ((e.get('status') or {}).get('type') or {})
        if st.get('state') != 'post' or st.get('completed') is not True or not str(st.get('name', '')).startswith('STATUS_FINAL'):
            continue
        c = (e.get('competitions') or [{}])[0]
        teams = {x.get('homeAway'): x for x in c.get('competitors') or []}
        a, h = teams.get('away'), teams.get('home')
        if not a or not h:
            continue
        try:
            ap, hp = int(str(a.get('score'))), int(str(h.get('score')))
        except ValueError:
            continue

        def ident(x):
            t = x.get('team') or {}
            ab = str(t.get('abbreviation') or '').upper()
            return dict(code=cmap.get(ab, ab), names={norm(t.get(k)) for k in ('displayName', 'location', 'shortDisplayName', 'name') if t.get(k)})
        out.append(dict(id=str(e.get('id')), away=ident(a), home=ident(h), kickoff=parse_time(e.get('date')),
                        away_pts=ap, home_pts=hp, status=st.get('shortDetail') or st.get('description') or 'Final'))
    return out


def side_match(rec_code, rec_name, ident) -> bool:
    return rec_code == ident['code'] or (rec_name and norm(rec_name) in ident['names'])


def attach_finals(archive: dict, fetch=fetch_json, now=None) -> list:
    """Look up final scores for pending games. Returns a list of error strings."""
    now = now or now_utc()
    errors = []
    want = {}
    for rec in archive.values():
        k = parse_time(rec['kickoff'])
        if rec.get('final') or not k or now - k < GRADE_AFTER:
            continue
        for day in {et_date(k), k.astimezone(timezone.utc).date().isoformat()}:
            want.setdefault((rec['sport'], day), []).append(rec)
    for (sport, day), recs in sorted(want.items()):
        route, extra = ROUTES[sport]
        try:
            finals = espn_finals(fetch(ESPN.format(route=route, day=day.replace('-', ''), extra=extra)), sport)
        except Exception as e:
            errors.append(f'{sport} {day}: ESPN unavailable ({str(e)[:120]})')
            continue
        for rec in recs:
            if rec.get('final'):
                continue
            k = parse_time(rec['kickoff'])
            for f in finals:
                if f['kickoff'] and abs((f['kickoff'] - k).total_seconds()) > 36 * 3600:
                    continue
                if side_match(rec['away'], rec.get('away_name'), f['away']) and side_match(rec['home'], rec.get('home_name'), f['home']):
                    rec['final'] = dict(away=f['away_pts'], home=f['home_pts'], status=f['status'], espn_id=f['id'],
                                        observed_at=iso(now), source='ESPN scoreboard')
                    grade(rec)
                    break
    return errors


# ------------------------------------------------------------------ totals
def totals(recs) -> dict:
    out = {}
    for rec in recs:
        for pr in rec.get('predictions') or []:
            keys = ['all', rec['sport'], rec['sport'] + ':' + pr['market'], pr['market']]
            if pr.get('main'):
                keys += ['main', rec['sport'] + ':main']   # the one bet per game from -150 to +150
            if pr.get('playable'):
                keys.append('playable')   # calls priced -150 or better
            for key in keys:
                s = out.setdefault(key, {HIT: 0, MISS: 0, PUSH: 0, PENDING: 0})
                s[pr['result']] = s.get(pr['result'], 0) + 1
    for s in out.values():
        n = s[HIT] + s[MISS]
        s['hit_rate'] = round(s[HIT] / n, 4) if n else None
    return out


def validate(d: dict, old: dict | None = None) -> None:
    if not isinstance(d, dict) or d.get('schema_version') != 1 or not isinstance(d.get('games'), list):
        raise ValueError('game_results.json: bad schema')
    keys = set()
    for rec in d['games']:
        if rec['key'] in keys:
            raise ValueError('duplicate game ' + rec['key'])
        keys.add(rec['key'])
        k, s = parse_time(rec['kickoff']), parse_time(rec['snapshot_at'])
        if not k or not s or s >= k:
            raise ValueError('snapshot not before kickoff: ' + rec['key'])
        for pr in rec.get('predictions') or []:
            if pr['result'] not in (HIT, MISS, PUSH, PENDING):
                raise ValueError('bad result in ' + rec['key'])
            if pr['result'] != PENDING and not rec.get('final'):
                raise ValueError('graded without a final score: ' + rec['key'])
    if old:
        cutoff = now_utc() - timedelta(days=KEEP_DAYS - 2)
        new = {r['key']: r for r in d['games']}
        for r in old.get('games') or []:
            kept, now = r.get('main'), (new.get(r['key']) or {}).get('main')
            if kept and r['key'] in new and (not now or now['ticker'] != kept['ticker'] or now['ask'] != kept['ask']):
                raise ValueError('main pick changed: ' + r['key'])
            if not r.get('final'):
                continue
            n = new.get(r['key'])
            if n is None:
                if parse_time(r['kickoff']) and parse_time(r['kickoff']) > cutoff:
                    raise ValueError('graded game removed: ' + r['key'])
                continue
            if n.get('final') != r['final'] or n.get('model') != r.get('model') or n.get('market') != r.get('market') or n.get('main') != r.get('main'):
                raise ValueError('graded game changed: ' + r['key'])


def build(folder: Path, offline=False, fetch=fetch_json, now=None) -> dict:
    now = now or now_utc()
    old = read(folder / OUTPUT) or {}
    archive = {r['key']: r for r in old.get('games') or []}
    cands = (nfl_snapshots(read(folder / 'nfl_results.json'), read(folder / 'daily_picks_results.json'))
             + kalshi_sport_snapshots('nba', read(folder / 'nba_picks_results.json'))
             + kalshi_sport_snapshots('cfb', read(folder / 'cfb_picks_results.json')))
    added = sum(1 for c in cands if c['key'] not in archive)
    changed = sum(merge(archive, c) for c in cands)
    for r in archive.values():
        grade(r)   # v0.21.22: re-grade with today's rule (our pick's winner); finals and prices are untouched
    errors = [] if offline else attach_finals(archive, fetch, now)
    cutoff = now - timedelta(days=KEEP_DAYS)
    recs = sorted((r for r in archive.values() if parse_time(r['kickoff']) > cutoff), key=lambda r: (r['kickoff'], r['key']))
    return dict(
        schema_version=1, generated_at=iso(now), added=added, updated=changed, errors=errors,
        games=recs, totals=totals(recs),
        rules=[
            'Graded: our pick (the same blend as the site\'s "Our pick" box). Winner: the side it gives the higher win chance. A tie is a push.',
            'Spread and total: the side our number leans to against the market line and total. When our number equals the line, the side the team model leaned to before blending. Landing exactly on the line is a push.',
            'The raw team model\'s own calls are not graded.',
            'Main pick: our pick to win if Kalshi sells it from -150 to +150, otherwise the same team on the Kalshi spread closest to -150. The first one saved stays.',
            'A winner call priced worse than -150 on Kalshi (above 60c) is shown for information and left out of the "playable" record.',
            'Games saved before 20 Dec 2026 have their pick rebuilt from the market prices saved before kickoff.',
            'Only predictions saved from a model file generated before kickoff count. After kickoff the prediction is frozen.',
            'Final scores: ESPN scoreboard. If ESPN is unreachable the game stays pending.',
            'NFL lines are sportsbook lines (nflverse). NBA and college football lines are Kalshi\'s main spread and total (the strike nearest 50¢); college football uses the sportsbook line until Kalshi posts one.',
        ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='save snapshots only; do not look up final scores')
    a = ap.parse_args(argv)
    folder = Path.cwd()
    old = read(folder / OUTPUT)
    d = build(folder, offline=a.offline)
    validate(d, old)
    (folder / OUTPUT).write_text(json.dumps(d, indent=1))
    t = d['totals'].get('all', {})
    print(f"game results: {len(d['games'])} games, {d['added']} new; graded predictions "
          f"{t.get(HIT, 0)} hit, {t.get(MISS, 0)} miss, {t.get(PUSH, 0)} push, {t.get(PENDING, 0)} pending")
    for e in d['errors']:
        print('warning:', e)
    return 0


if __name__ == '__main__':
    sys.exit(main())
