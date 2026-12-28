"""v0.21.10 Pick tracker: a permanent record of every pick the site published.

What it does, in order:
 1. Reads every published picks file (model/*picks*_results.json: NFL daily
    picks, and the NBA / college football picks files when they exist).
 2. Records each pick the first time it appears, before its game starts, at the
    price the site showed then. A recorded pick is never edited or removed, so
    the record cannot be improved after the fact.
      model_pick  the "Model picks" table (top_picks, or the top 4 game
                  best_legs by edge when a file has no top_picks list)
      best_play   "Best plays today"
      parlay      each parlay card, graded as one bet
 3. Grades recorded picks from Kalshi's own settlement of each contract.
 4. Sums up win rate and profit per sport and per kind of pick, at a flat $1
    per pick and at the site's suggested stake (fractional Kelly) on a $100
    reference bankroll.
 5. Line movement: compares each still-open pick's Kalshi price now with the
    price when the site first showed it, and with 24 hours ago.
 6. v0.21.11 Closing-line value (CLV): for each single pick, the Kalshi price
    to buy the same side in the last minute before the game started (from
    Kalshi's 1-minute price history), against the price when the pick was
    recorded. A pick "beat the close" when the close is at least 1c higher
    than the price we took: the market moved toward the pick. Over many
    picks this is the quickest honest sign of a real edge, long before win
    rates settle down. Parlays get no CLV (graded as one bet).
 8. v0.21.13 One stake cap per game: single picks on the same game win or
    lose together, so their suggested stakes share one 2% cap. A new pick
    only gets the room its game has left (a pick already in another list
    keeps the stake it was recorded with).
 9. v0.21.13 Luck check: a one-sided t-test on profit per $1 and on CLV,
    and how many picks it would take to confirm the current average edge
    (n = (2.33 x sd / edge)^2, about a 1-in-100 chance of luck).
 7. v0.21.11 Daily recap: yesterday's picks (Pacific time) per sport, with
    record, profit and hit or miss for each pick.
10. v0.21.21 One parlay per card per day: the refresh runs every 30 minutes
    and the parlay cards re-pick their legs as prices move, so one slate used
    to be recorded as up to 35 near-identical parlays, and one bad leg showed
    as a dozen losses. Every version is still kept in the ledger, but only
    the FIRST version of each card (sport, day, card name) counts in the
    record, the profit, the luck check and the recap. Later versions get
    `repeat_of` (the id of the counted one). Choosing the first version uses
    time only, never the result, so the record cannot be flattered.
11. v0.21.25 Units by time span: moved to performance.py in v0.21.41.

12. v0.21.28 Soccer and CDL: the pick on each La Liga, Premier League and CDL
    match card (who wins, or the draw) is recorded once per match, on the
    first refresh within a day of the start, at Kalshi's price then. Those
    pages list matches two weeks ahead and the pick can move with the price,
    so recording it earlier would lock in a pick the card no longer shows.
    A soccer "Best plays" bet is recorded the same way. A match Kalshi has
    not priced cannot be recorded or graded.

13. v0.21.30 College football: a game's winner, spread and total each keep
    the first Model pick shown. Another line or the other side of the same
    market later is not shown or recorded. Re-picks recorded before this
    stay in the record and still count.

14. v0.21.32 Soccer: when the club we pick costs more than -150 to win, the
    recorded pick is that club to win by 2 or more, if Kalshi sells it from
    -150 to +150. It is the same bet the match card shows.

15. v0.21.41 Saved in time: a pick only enters the record if it is saved here before its
    game starts. The first 11 rows were shown before their games on Dec 13 but saved
    that night, after them. They stay in the ledger, marked `late`, and no longer count.

16. v0.21.41 Best Picks: the site now makes one call per game (recommend.py: Best Pick, Lean
    or Pass), so the old Model picks, Best plays and soccer/CDL match lists are no longer
    recorded. Their rows stay as history. A game's first Best Pick is recorded instead, at
    Kalshi's price then, and it counts even if the call changes before the start. Every
    call, Leans and Passes included, is kept in call_log.py.

Nothing here changes a model or a pick. Kalshi prices and results are real
downloads; if Kalshi cannot be reached, pending picks stay pending.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import kalshi  # noqa: E402

OUTPUT = 'tracker_results.json'
TOP_MODEL_PICKS = 4          # same as slate.js TOP_EDGES
# Bet sizing (also in extras.js; tests/test_tracker.py checks they match).
KELLY_FRACTION = 0.25        # quarter Kelly for single picks
MAX_SINGLE = 0.02            # never more than 2% of bankroll on one pick
PARLAY_KELLY_FRACTION = 0.125
MAX_PARLAY = 0.005           # parlays: at most 0.5% of bankroll
MAX_GAME = 0.02              # v0.21.13: all single picks on one game together, at most 2% of bankroll
T_CONFIRM = 2.33             # v0.21.13: one-sided t needed before an edge counts as more than luck (about 1 in 100)
REFERENCE_EDGE = 0.02        # v0.21.13: "picks needed" is also shown for a 2% edge
REFERENCE_BANKROLL = 100.0
MOVE_FLAG = 0.03             # a price move of 3c or more is flagged
WON, LOST, VOID, PENDING = 'won', 'lost', 'void', 'pending'
# Closing-line value (v0.21.11)
CLV_LOOKBACK = timedelta(hours=3)    # 1-minute price history searched before the start
CLV_SNAPSHOT_MAX = timedelta(minutes=90)  # a refresh's own price this close to the start can stand in for the close
CLV_GIVE_UP = timedelta(days=3)      # stop retrying a close that Kalshi cannot supply
CLV_TIE = 0.01                       # closes within 1c of our price count as "even"
SITE_TZ = ZoneInfo('America/Los_Angeles')
# v0.21.28 soccer and CDL match picks
MATCH_WINDOW = timedelta(hours=24)   # a match pick is recorded on the first refresh this close to the start
SOCCER_FILES = {'laliga_results.json': 'laliga', 'epl_results.json': 'epl'}
CDL_FILE, CDL_PRICES = 'cdl_results.json', 'daily_picks_results.json'
RECOMMENDATIONS = 'recommendations_results.json'   # v0.21.41: one call per game, from recommend.py
SINGLES = ('best_pick', 'model_pick', 'best_play')  # single-pick lists; the last two ended with v0.21.41
SOCCER_MODEL_WEIGHT = 0.1            # same as MODEL_WEIGHT in soccer_lines.js (tests check they match)
MAIN_PRICE = (0.4, 0.6)              # v0.21.32: +150 to -150, the main pick's range (also in game_results.py)
SOCCER_PLAY = (0.4, 0.6, 0.03)       # soccer.js Best plays: lowest and highest cost, smallest edge after the fee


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


def r4(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), 4)


# ------------------------------------------------------------------ sizing
def kelly_fraction(p: float, cost: float) -> float:
    """Full-Kelly share of bankroll for a $1 contract bought at `cost` (price + fee) that wins with chance p."""
    if p is None or cost is None or not 0 < cost < 1 or not 0 <= p <= 1:
        return 0.0
    return max(0.0, (p - cost) / (1 - cost))


def suggested_share(p: float, cost: float, parlay: bool = False) -> float:
    """The share of bankroll the site suggests: fractional Kelly with a hard cap."""
    if parlay:
        return min(MAX_PARLAY, PARLAY_KELLY_FRACTION * kelly_fraction(p, cost))
    return min(MAX_SINGLE, KELLY_FRACTION * kelly_fraction(p, cost))


# ------------------------------------------------------------------ inputs
def sport_of(path: Path, d: dict) -> str:
    name = path.name
    if name.startswith('nba'):
        return 'nba'
    if name.startswith('cfb'):
        return 'cfb'
    return (d.get('sport') or 'nfl').lower()


def leg_fields(lg: dict, sport: str) -> dict | None:
    ask, p = lg.get('ask'), lg.get('model_prob')
    if not lg.get('ticker') or lg.get('side') not in ('yes', 'no') or ask is None or p is None:
        return None
    fee = lg.get('fee')
    if fee is None:
        fee = kalshi.fee_per_contract(ask)
    cost = lg.get('cost') if lg.get('cost') is not None else ask + fee
    starts = lg.get('starts')
    if not starts and parse_time(lg.get('occurs')):
        # Kalshi's occurrence time is the expected end; games run about 3 hours.
        starts = iso(parse_time(lg['occurs']) - timedelta(hours=3))
    return dict(ticker=lg['ticker'], side=lg['side'], label=lg.get('label') or lg['ticker'], game=lg.get('game'),
                kind=lg.get('kind'), sport=(lg.get('sport') or sport).lower(), url=lg.get('url'), starts=starts,
                ask=r4(ask), fee=r4(fee), cost=r4(cost), model_prob=r4(p), market_prob=r4(lg.get('market_prob')),
                edge=r4(lg['edge'] if lg.get('edge') is not None else p - cost))


def model_picks(d: dict) -> list[dict]:
    """What the "Model picks" table shows for this file."""
    if isinstance(d.get('top_picks'), list):
        return d['top_picks'][:TOP_MODEL_PICKS]
    best = [g['best_leg'] for g in d.get('games') or [] if g.get('best_leg') and not g.get('flags')
            and (g['best_leg'].get('edge') or 0) > 0]
    return sorted(best, key=lambda x: -x['edge'])[:TOP_MODEL_PICKS]


def recommended(d: dict | None, calls=('best',)) -> list[dict]:
    """v0.21.41: the calls in recommendations_results.json that have a Kalshi price, as ledger candidates."""
    out = []
    for g in [*((d or {}).get('games') or []), *((d or {}).get('props') or [])]:
        p = g.get('pick') or {}
        start = parse_time(g.get('start') or p.get('starts'))
        if g.get('call') not in calls or g.get('started') or start is None:
            continue
        # Our own model's chance decides the call, so it is the one on record. market_prob is Kalshi's.
        f = leg_fields(dict(p, kind=p.get('market'), model_prob=p.get('own') if p.get('own') is not None else p.get('chance'),
                            starts=iso(start), game=f"{g['away']} @ {g['home']}" if g.get('away') and g.get('home') else g.get('game')), g['sport'])
        if f:
            out.append(dict(f, category='best_pick', date=g.get('date') or site_date(start), shown_at=d.get('generated_at'),
                            source=RECOMMENDATIONS, match=g.get('key') or f"{f['ticker']}:{f['side']}"))
    return out


def published(path: Path, d: dict, lists: bool = True) -> list[dict]:
    """Every pick in one picks file, as ledger candidates. lists=False: only its parlay cards."""
    sport = sport_of(path, d)
    date = d.get('date')
    seen_at = d.get('kalshi_retrieved_at') or d.get('generated_at')
    out = []
    for cat, legs in (('model_pick', model_picks(d)), ('best_play', d.get('best_plays') or [])) if lists else ():
        for lg in legs:
            f = leg_fields(lg, sport)
            if f:
                out.append(dict(f, category=cat, date=lg.get('date') or date, shown_at=seen_at, source=path.name))
    cards = [(sport, date, d.get(key), name) for key, name in (('parlay', 'Parlay of the day'), ('parlay_alt', 'Bigger-payout parlay'))]
    # v0.21.54: the soccer and CDL parlays of the day, in the same file as Today's.
    cards += [(s, (x.get('parlay') or {}).get('date'), x.get('parlay'), 'Parlay of the day') for s, x in (d.get('sections') or {}).items()]
    for sport, date, p, name in cards:
        if not p or not p.get('legs'):
            continue
        legs = [leg_fields(lg, sport) for lg in p['legs']]
        if any(x is None for x in legs):
            continue
        prob = p.get('combined_model_prob')
        cost = p.get('price_with_fees')
        if prob is None:
            prob = math.prod(x['model_prob'] for x in legs)
        if cost is None:
            cost = math.prod(x['cost'] for x in legs)
        starts = [x['starts'] for x in legs if x.get('starts')]
        out.append(dict(category='parlay', name=p.get('name') or name, sport=sport, date=date, shown_at=seen_at, source=path.name,
                        label=f"{p.get('name') or name}: {len(legs)} leg{'s' if len(legs) != 1 else ''}", game=None, kind='parlay',
                        starts=min(starts) if starts else None, model_prob=r4(prob), cost=r4(cost),
                        ask=r4(p.get('price_product') if p.get('price_product') is not None else math.prod(x['ask'] for x in legs)),
                        edge=r4(prob - cost), legs=[dict(x, result=PENDING) for x in legs]))
    return out


def match_leg(category, sport, match, start, shown_at, source, **kw) -> dict | None:
    """One soccer or CDL candidate, or None outside the last day before the start."""
    t, shown = parse_time(start), parse_time(shown_at)
    if t is None or shown is None or not timedelta(0) < t - shown <= MATCH_WINDOW:
        return None
    f = leg_fields(dict(kw, side='yes', kind='moneyline', starts=iso(t)), sport)
    return f and dict(f, category=category, date=site_date(t), shown_at=shown_at, source=source, match=match)


def soccer_picks(path: Path, d: dict) -> list[dict]:
    """The pick on each match card and the Best plays list: the same rules as soccer_lines.js and soccer.js."""
    out = []
    for u in d.get('upcoming') or []:
        if u.get('started') or not u.get('event_ticker'):
            continue
        rows = {m['label']: m for m in u.get('markets') or [] if m.get('ask') is not None and m.get('bid') is not None}
        lean = lambda model, m: (lambda k: k + SOCCER_MODEL_WEIGHT * (model - k))((m['ask'] + m['bid']) / 2)
        labels = {f"{u['home_short']} wins": 'home', 'Draw': 'draw', f"{u['away_short']} wins": 'away'}
        ours = {lb: lean(u['model'][k], rows[lb]) if lb in rows else u['model'][k] for lb, k in labels.items()}
        total = sum(ours.values())
        ours = {lb: p / total for lb, p in ours.items()}
        add = lambda cat, m, p: match_leg(cat, SOCCER_FILES[path.name], u['event_ticker'], u.get('kickoff'), d.get('generated_at'), path.name,
                                          ticker=m['ticker'], label=m['label'], game=f"{u['home_short']} vs {u['away_short']}", url=m.get('url'),
                                          ask=m['ask'], fee=m.get('fee'), model_prob=p, market_prob=(m['ask'] + m['bid']) / 2)
        top = max(ours, key=ours.get)
        if top in rows:
            # v0.21.32: over -150, the same club to win by 2 or more is the pick when that costs -150 to +150.
            name = {'home': u['home_short'], 'away': u['away_short']}.get(labels[top])
            by2 = rows.get(f'{name} wins by 2+')
            if rows[top]['ask'] > MAIN_PRICE[1] and by2 and MAIN_PRICE[0] <= by2['ask'] <= MAIN_PRICE[1]:
                out.append(add('model_pick', by2, lean((u['model'].get(labels[top] + '_by') or {}).get('2', (by2['ask'] + by2['bid']) / 2), by2)))
            else:
                out.append(add('model_pick', rows[top], ours[top]))
        lo, hi, floor = SOCCER_PLAY
        plays = []
        for lb, m in rows.items():
            if m.get('model') is None:
                continue
            p, cost = ours[lb] if lb in ours else lean(m['model'], m), m['ask'] + (m.get('fee') or 0)
            if lo <= cost <= hi and p - cost >= floor:
                plays.append((p - cost, m, p))
        if plays:
            _, m, p = max(plays, key=lambda x: x[0])
            out.append(add('best_play', m, p))
    return [c for c in out if c]


def cdl_picks(d: dict, prices: dict) -> list[dict]:
    """The pick on each CDL match card once Kalshi prices the match: the side Kalshi favours (cdl.js ourPick)."""
    def norm(s):
        return ''.join(c for c in str(s or '').lower() if 'a' <= c <= 'z')
    out = []
    for u in d.get('upcoming') or []:
        teams = {norm(u.get('team1')), norm(u.get('team2'))}
        t = parse_time(u.get('date'))
        rows = [r for r in prices.get('cdl_compare') or [] if {norm(r.get('team1')), norm(r.get('team2'))} == teams and r.get('kalshi_mid') is not None]
        if not rows or t is None or other_day(prices.get('date'), t):
            continue
        r = next((x for x in rows if norm(x.get('team')) == norm(u['team1'])), rows[0])
        p1 = r['kalshi_mid'] if norm(r.get('team')) == norm(u['team1']) else 1 - r['kalshi_mid']
        if abs(p1 - 0.5) < 1e-9:
            continue  # the card says dead even: no pick
        fav = u['team1'] if p1 > 0.5 else u['team2']
        mine = next((x for x in rows if norm(x.get('team')) == norm(fav)), None)
        if mine is None:
            continue
        out.append(match_leg('model_pick', 'cdl', f"{t.date().isoformat()}|{'|'.join(sorted(teams))}", u['date'], prices.get('kalshi_retrieved_at'), CDL_FILE,
                             ticker=mine['ticker'], label=f'{fav} to win', game=f"{u['team1']} vs {u['team2']}", url=mine.get('url'),
                             ask=mine['yes_ask'], model_prob=max(p1, 1 - p1), market_prob=mine['kalshi_mid']))
    return [c for c in out if c]


def other_day(day, start: datetime) -> bool:
    """True when the price file's day is not the match's day (either side of midnight UTC): another match of the same teams."""
    return day not in {start.date().isoformat(), site_date(start)}


def match_candidates(root: Path) -> list[dict]:
    """Soccer and CDL picks from the league files (they are not picks files, so picks_files() skips them)."""
    def load(name):
        try:
            return json.loads((root / name).read_text())
        except FileNotFoundError:
            return {}
        except Exception as e:
            print(f'Skipping {name}: {e}', file=sys.stderr)
            return {}
    out = []
    for name in SOCCER_FILES:
        out += soccer_picks(root / name, load(name))
    return out + cdl_picks(load(CDL_FILE), load(CDL_PRICES))


def pick_id(c: dict) -> str:
    if c['category'] == 'parlay':
        body = '|'.join(sorted(f"{x['ticker']}:{x['side']}" for x in c['legs']))
        key = f"{c['date']}|parlay|{c.get('name')}|{body}"
    else:
        key = f"{c['date']}|{c['category']}|{c['ticker']}|{c['side']}"
    return hashlib.sha1(key.encode()).hexdigest()[:12]


def game_of(e: dict):
    """Key for "the same game": date, sport and game name. None when the pick has no game."""
    return (e.get('date'), e.get('sport'), e['game']) if e.get('game') else None


def cap_by_game(ledger: list[dict], e: dict) -> None:
    """v0.21.13: picks on one game share MAX_GAME. Recorded stakes are never changed; a new pick gets what is left."""
    key = game_of(e)
    if key is None:
        return
    same = {}
    for x in ledger:
        if x['category'] != 'parlay' and game_of(x) == key:
            same.setdefault((x['ticker'], x['side']), x.get('stake_share') or 0.0)
    if (e['ticker'], e['side']) in same:  # the same bet already recorded in another list: same stake
        e['stake_share'] = r4(min(e['stake_share'], same[(e['ticker'], e['side'])]))
        return
    room = max(0.0, MAX_GAME - sum(same.values()))
    if e['stake_share'] > room + 1e-9:
        e['stake_uncapped'] = e['stake_share']
        e['stake_share'] = r4(room)
        e['stake_capped_by_game'] = True


def parlay_card(e: dict):
    """Key for "the same parlay card": sport, slate date and card name."""
    return (e.get('sport'), e.get('date'), e.get('name'))


def mark_repeats(ledger: list[dict]) -> int:
    """v0.21.21: the first recorded version of each parlay card counts; later re-picks get repeat_of.
    Derived from recording order alone (recorded_at, shown_at, id), so it never depends on results."""
    first, n = {}, 0
    for e in sorted((x for x in ledger if x['category'] == 'parlay'),
                    key=lambda x: (x.get('recorded_at') or '', x.get('shown_at') or '', x['id'])):
        k = parlay_card(e)
        if k in first:
            e['repeat_of'] = first[k]
            n += 1
        else:
            first[k] = e['id']
            e.pop('repeat_of', None)
    return n


def saved_late(e: dict) -> bool:
    """v0.21.41: saved here at or after the start of its game (a parlay: its first game)."""
    start, saved = parse_time(e.get('starts')), parse_time(e.get('recorded_at'))
    return start is not None and saved is not None and saved >= start


def mark_late(ledger: list[dict]) -> int:
    """Flag the picks saved too late to count. Uses times only, never the result."""
    n = 0
    for e in ledger:
        if saved_late(e):
            e['late'] = True
            n += 1
    return n


def counted(ledger: list[dict]) -> list[dict]:
    """What the record counts: no parlay re-picks, and no pick saved after its game started."""
    return [e for e in ledger if not e.get('repeat_of') and not saved_late(e)]


def luck(xs: list[float]) -> dict:
    """One-sided t-test of the mean, and the sample needed to confirm it: n = (T_CONFIRM * sd / mean)^2."""
    n = len(xs)
    if n < 2:
        return dict(n=n, mean=r4(xs[0]) if xs else None, sd=None, t=None, needed=None, needed_at_ref=None, verdict='too_few')
    mean = sum(xs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1))
    if sd <= 1e-12:
        return dict(n=n, mean=r4(mean), sd=0.0, t=None, needed=None, needed_at_ref=None, verdict='too_few')
    t = mean / (sd / math.sqrt(n))
    needed = math.ceil((T_CONFIRM * sd / mean) ** 2) if mean > 0 else None
    verdict = 'confirmed' if t >= T_CONFIRM else 'losing' if t <= -T_CONFIRM else 'not_yet' if mean > 0 else 'no_edge'
    return dict(n=n, mean=r4(mean), sd=r4(sd), t=round(t, 2), needed=needed,
                needed_at_ref=math.ceil((T_CONFIRM * sd / REFERENCE_EDGE) ** 2), verdict=verdict)


def cfb_market(e: dict):
    """v0.21.30: a college football Model pick's market (one game's winner, spread or total), else None."""
    return e['ticker'].rsplit('-', 1)[0] if e['category'] == 'model_pick' and e.get('sport') == 'cfb' else None


def record(ledger: list[dict], candidates: list[dict], at: datetime) -> int:
    """Append picks not yet in the ledger. Picks whose game has started are not recorded."""
    have = {e['id'] for e in ledger}
    matches = {(e['category'], e['match']) for e in ledger if e.get('match')}
    cfb = {cfb_market(e) for e in ledger} - {None}
    added = 0
    for c in candidates:
        start = parse_time(c.get('starts'))
        shown = parse_time(c.get('shown_at')) or at
        if start is not None and start <= max(shown, at):
            continue  # shown or saved after kickoff: not a pregame pick
        pid = pick_id(c)
        if pid in have or (c.get('match') and (c['category'], c['match']) in matches):
            continue  # already recorded (soccer and CDL: one pick per match, even if the card's pick changes later)
        if cfb_market(c) in cfb:
            continue  # this game's winner, spread or total already has its one pick
        e = dict(c, id=pid, recorded_at=iso(at), result=PENDING, payout=None, settled_at=None)
        e['stake_share'] = r4(suggested_share(e['model_prob'], e['cost'], parlay=e['category'] == 'parlay'))
        if e['category'] != 'parlay':
            cap_by_game(ledger, e)
        ledger.append(e)
        have.add(pid)
        if c.get('match'):
            matches.add((c['category'], c['match']))
        if cfb_market(c):
            cfb.add(cfb_market(c))
        added += 1
    return added


# ----------------------------------------------------------------- grading
def payout_from_market(m: dict, side: str):
    """$ paid per contract on `side`, or None while the market is unsettled."""
    if m.get('status') not in ('finalized', 'settled'):
        return None
    sv = m.get('settlement_value_dollars')
    if sv is not None and sv != '':
        yes = float(sv)
    elif m.get('result') == 'yes':
        yes = 1.0
    elif m.get('result') == 'no':
        yes = 0.0
    else:
        return None
    return round(yes if side == 'yes' else 1 - yes, 4)


def outcome(payout: float, cost: float) -> str:
    if payout >= 0.999:
        return WON
    if payout <= 0.001:
        return LOST
    return VOID  # settled at a partial value (tie, player inactive): money mostly back


def grade(ledger: list[dict], fetch, at: datetime, also=()) -> dict:
    """Fill in results from Kalshi. fetch(ticker) -> market dict, or raises."""
    tickers = set(also)
    for e in ledger:
        if e['result'] != PENDING:
            continue
        for x in e.get('legs') or [e]:
            if x.get('result', PENDING) == PENDING:
                tickers.add(x['ticker'])
    markets, errors = {}, []
    for t in sorted(tickers):
        try:
            markets[t] = fetch(t)
        except Exception as ex:  # keep pending, say so
            errors.append(f'{t}: {ex}'[:200])
    for e in ledger:
        if e['result'] != PENDING:
            continue
        if e['category'] == 'parlay':
            for x in e['legs']:
                if x.get('result', PENDING) == PENDING and x['ticker'] in markets:
                    pay = payout_from_market(markets[x['ticker']], x['side'])
                    if pay is not None:
                        x['payout'] = pay
                        x['result'] = outcome(pay, x['cost'])
            pays = [x.get('payout') for x in e['legs']]
            if any(x['result'] == LOST for x in e['legs']):
                e['payout'], e['result'], e['settled_at'] = 0.0, LOST, iso(at)
            elif all(p is not None for p in pays):
                e['payout'] = round(math.prod(pays), 4)
                e['result'] = outcome(e['payout'], e['cost'])
                e['settled_at'] = iso(at)
        elif e['ticker'] in markets:
            pay = payout_from_market(markets[e['ticker']], e['side'])
            if pay is not None:
                e['payout'], e['result'], e['settled_at'] = pay, outcome(pay, e['cost']), iso(at)
    return dict(markets=markets, errors=errors)


# ----------------------------------------------------------------- summary
def tally(entries: list[dict]) -> dict:
    done = [e for e in entries if e['result'] != PENDING]
    won = sum(e['result'] == WON for e in done)
    lost = sum(e['result'] == LOST for e in done)
    void = sum(e['result'] == VOID for e in done)
    # $1 on every pick: contracts = 1 / cost; profit = payout / cost - 1.
    flat = sum(e['payout'] / e['cost'] - 1 for e in done)
    staked_k = sum(e['stake_share'] * REFERENCE_BANKROLL for e in done)
    kelly = sum(e['stake_share'] * REFERENCE_BANKROLL * (e['payout'] / e['cost'] - 1) for e in done)
    decided = won + lost
    closes = [e['clv'] for e in entries if e.get('clv') is not None]
    beat = sum(c >= CLV_TIE - 1e-9 for c in closes)
    worse = sum(c <= -CLV_TIE + 1e-9 for c in closes)
    clv = dict(clv_picks=len(closes), beat_close=beat, even_close=len(closes) - beat - worse, worse_close=worse,
               beat_close_rate=r4(beat / len(closes)) if closes else None,
               avg_clv=r4(sum(closes) / len(closes)) if closes else None)
    luck_ = dict(profit=luck([e['payout'] / e['cost'] - 1 for e in done]), clv=luck(closes))
    return dict(**clv, luck=luck_, picks=len(entries), settled=len(done), pending=len(entries) - len(done), won=won, lost=lost, void=void,
                win_rate=r4(won / decided) if decided else None,
                expected_win_rate=r4(sum(e['model_prob'] for e in done if e['result'] in (WON, LOST)) / decided) if decided else None,
                avg_price=r4(sum(e['cost'] for e in done) / len(done)) if done else None,
                flat_staked=len(done), flat_profit=r4(flat), flat_roi=r4(flat / len(done)) if done else None,
                kelly_staked=r4(staked_k), kelly_profit=r4(kelly), kelly_roi=r4(kelly / staked_k) if staked_k else None)


def summarise(ledger: list[dict]) -> dict:
    repeats, late = sum(1 for e in ledger if e.get('repeat_of')), sum(1 for e in ledger if saved_late(e))
    ledger = counted(ledger)
    singles = {}
    for e in ledger:
        if e['category'] != 'parlay':
            singles.setdefault((e['date'], e['ticker'], e['side']), e)  # a pick in two lists counts once overall
    out = dict(overall=tally(list(singles.values())), parlays=tally([e for e in ledger if e['category'] == 'parlay']),
               by_sport={}, by_category={}, by_day=[], parlay_repeats=repeats, saved_late=late)
    for s in sorted({e['sport'] for e in ledger}):
        out['by_sport'][s] = {c: tally([e for e in ledger if e['sport'] == s and e['category'] == c])
                              for c in (*SINGLES, 'parlay') if any(e['sport'] == s and e['category'] == c for e in ledger)}
    for c in (*SINGLES, 'parlay'):
        sel = [e for e in ledger if e['category'] == c]
        if sel:
            out['by_category'][c] = tally(sel)
    for d in sorted({e['date'] for e in ledger}, reverse=True):
        out['by_day'].append(dict(date=d, **tally([e for e in singles.values() if e['date'] == d])))
    return out


# ----------------------------------------------------------- line movement
def side_price(m: dict, side: str):
    """Current cost to buy `side` (ask) from a Kalshi market record."""
    def f(k):
        v = m.get(k)
        try:
            return float(v) if v not in (None, '') else None
        except ValueError:
            return None
    ask = f('yes_ask_dollars') if side == 'yes' else f('no_ask_dollars')
    if ask is None and side == 'no' and f('yes_bid_dollars') is not None:
        ask = 1 - f('yes_bid_dollars')
    return ask if ask is not None and 0 < ask < 1 else None


def candle_price(c: dict, side: str):
    try:
        if side == 'yes':
            v = float(c['yes_ask']['close_dollars'])
        else:
            v = 1 - float(c['yes_bid']['close_dollars'])
    except (KeyError, TypeError, ValueError):
        return None
    return v if 0 < v < 1 else None


def move_entry(leg: dict, now_price, day_price, first_price, first_at, at: datetime) -> dict:
    base = first_price if first_price is not None else day_price
    delta = None if now_price is None or base is None else round(now_price - base, 4)
    lean_yes = leg['model_prob'] > (base if base is not None else leg['ask'])
    direction = None
    if delta is not None and abs(delta) >= MOVE_FLAG - 1e-9:
        # The model likes this side when its chance is above the price; a rising
        # price means the market is moving toward the model.
        direction = 'toward' if (delta > 0) == lean_yes else 'away'
    fee = kalshi.fee_per_contract(now_price) if now_price is not None else None
    return dict(ticker=leg['ticker'], side=leg['side'], label=leg.get('label'), game=leg.get('game'), sport=leg.get('sport'),
                model_prob=leg['model_prob'], price_first=r4(first_price), first_at=first_at, price_24h=r4(day_price),
                price_now=r4(now_price), move=r4(delta), since='pick' if first_price is not None else '24h', direction=direction,
                edge_now=r4(leg['model_prob'] - now_price - fee) if now_price is not None else None, checked_at=iso(at))


def line_moves(files: list[tuple[Path, dict]], ledger: list[dict], markets: dict, fetch, candles, at: datetime, more=()) -> list[dict]:
    first = {}
    for e in ledger:
        for x in e.get('legs') or [e]:
            k = (x['ticker'], x['side'])
            if k not in first:
                first[k] = (x['ask'], e['recorded_at'])
    legs = {(f['ticker'], f['side']): f for f in more if parse_time(f['starts']) > at}
    for path, d in files:
        sport = sport_of(path, d)
        pool = list(model_picks(d)) + list(d.get('best_plays') or []) + list((d.get('picks') or [])[:15])
        pool += [g['best_leg'] for g in d.get('games') or [] if g.get('best_leg')]
        for key in ('parlay', 'parlay_alt'):
            pool += list((d.get(key) or {}).get('legs') or [])
        for lg in pool:
            f = leg_fields(lg, sport)
            st = parse_time(f and f.get('starts'))
            if f and (st is None or st > at):
                legs.setdefault((f['ticker'], f['side']), f)
    out = []
    for (t, side), leg in legs.items():
        try:
            m = markets.get(t) or fetch(t)
            markets[t] = m
        except Exception:
            continue
        if m.get('status') not in (None, 'active', 'open', 'initialized'):
            continue
        now_p = side_price(m, side)
        day_p = None
        try:
            cs = candles(t, at - timedelta(hours=26), at) or []
            target = (at - timedelta(hours=24)).timestamp()
            for c in sorted(cs, key=lambda c: c.get('end_period_ts', 0)):
                if c.get('end_period_ts', 0) <= target + 3600:
                    v = candle_price(c, side)
                    if v is not None:
                        day_p = v
                else:
                    break
        except Exception:
            pass
        fp, fa = first.get((t, side), (None, None))
        out.append(move_entry(leg, now_p, day_p, fp, fa, at))
    out.sort(key=lambda x: -abs(x['move'] or 0))
    return out


# ------------------------------------------------------ closing-line value
def close_from_candles(cs: list, side: str, start: datetime):
    """Price to buy `side` in the last candle that ended at or before the start."""
    best = None
    for c in sorted(cs or [], key=lambda c: c.get('end_period_ts', 0)):
        if c.get('end_period_ts', 0) > start.timestamp():
            break
        v = candle_price(c, side)
        if v is not None:
            best = (v, c['end_period_ts'])
    return best


def set_close(e: dict, price: float, at_ts: float | None, source: str) -> None:
    e['close_price'] = r4(price)
    e['close_at'] = iso(datetime.fromtimestamp(at_ts, timezone.utc)) if at_ts else e.get('last_seen_at')
    e['close_source'] = source
    e['clv'] = r4(price - e['ask'])
    e['beat_close'] = 'beat' if e['clv'] >= CLV_TIE - 1e-9 else 'worse' if e['clv'] <= -CLV_TIE + 1e-9 else 'even'


def closing_lines(ledger: list[dict], markets: dict, candles, at: datetime) -> dict:
    """Fill in the closing price of each single pick once its game has started.

    Before the start, each refresh keeps the latest Kalshi price it saw (last_seen_price);
    after the start, the close comes from Kalshi's 1-minute price history. A close, once
    set, is never changed (validate() checks this)."""
    done = snap = failed = 0
    for e in ledger:
        if e['category'] == 'parlay' or e.get('close_price') is not None or e.get('close_source') == 'unavailable':
            continue
        start = parse_time(e.get('starts'))
        if start is None:
            continue
        if start > at:
            m = markets.get(e['ticker'])
            p = side_price(m, e['side']) if m and m.get('status') in (None, 'active', 'open', 'initialized') else None
            if p is not None:
                e['last_seen_price'], e['last_seen_at'] = r4(p), iso(at)
                snap += 1
            continue
        try:
            got = close_from_candles(candles(e['ticker'], start - CLV_LOOKBACK, start, 1), e['side'], start)
        except Exception:
            got, failed = None, failed + 1
        if got:
            set_close(e, got[0], got[1], 'kalshi_1min')
            done += 1
            continue
        seen = parse_time(e.get('last_seen_at'))
        if e.get('last_seen_price') is not None and seen and timedelta(0) <= start - seen <= CLV_SNAPSHOT_MAX:
            set_close(e, e['last_seen_price'], None, 'last_refresh')
            done += 1
        elif at - start > CLV_GIVE_UP:
            e['close_source'] = 'unavailable'
    return dict(closed=done, snapshots=snap, failed=failed)


# ----------------------------------------------------------------- recap
def site_date(t: datetime) -> str:
    return t.astimezone(SITE_TZ).date().isoformat()


def recap_row(e: dict) -> dict:
    row = {k: e.get(k) for k in ('id', 'label', 'game', 'side', 'kind', 'url', 'ask', 'cost', 'model_prob', 'result',
                                 'payout', 'close_price', 'clv', 'beat_close')}
    row['categories'] = [e['category']]
    row['profit'] = r4(e['payout'] / e['cost'] - 1) if e['result'] != PENDING and e.get('payout') is not None else None
    if e['category'] == 'parlay':
        row['legs'] = [dict(label=x.get('label'), result=x.get('result', PENDING)) for x in e.get('legs') or []]
    return row


def recap(ledger: list[dict], at: datetime) -> dict | None:
    """Yesterday's picks (Pacific time), per sport. Falls back to the latest earlier day with picks."""
    today = site_date(at)
    yday = site_date(at - timedelta(days=1))
    days = sorted({e['date'] for e in ledger if e['date'] < today}, reverse=True)
    if not days:
        return None
    day = yday if yday in days else days[0]
    versions = {}
    for e in ledger:
        if e.get('repeat_of'):
            versions[e['repeat_of']] = versions.get(e['repeat_of'], 1) + 1
    ledger = counted(ledger)
    out = dict(date=day, is_yesterday=day == yday, by_sport={})
    every = []
    for sport in sorted({e['sport'] for e in ledger if e['date'] == day}):
        singles, rows = {}, {}
        for e in ledger:
            if e['date'] != day or e['sport'] != sport or e['category'] == 'parlay':
                continue
            k = (e['ticker'], e['side'])
            if k in singles:  # the same bet in two lists: one row, counted once
                rows[k]['categories'].append(e['category'])
                continue
            singles[k], rows[k] = e, recap_row(e)
        parlays = [e for e in ledger if e['date'] == day and e['sport'] == sport and e['category'] == 'parlay']
        every += list(singles.values())
        out['by_sport'][sport] = dict(singles=tally(list(singles.values())), parlays=tally(parlays) if parlays else None,
                                      picks=list(rows.values()),
                                      parlay_picks=[recap_row(e) | dict(versions=versions.get(e['id'], 1)) for e in parlays])
    out['overall'] = tally(every)
    return out


# --------------------------------------------------------------- network
def kalshi_market(ticker: str) -> dict:
    for attempt in range(5):
        try:
            return kalshi._get(f'/markets/{ticker}', {}, retries=2)['market']
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError('unreachable')


def kalshi_candles(ticker: str, start: datetime, end: datetime, minutes: int = 60) -> list:
    series = ticker.split('-')[0]
    time.sleep(0.15)
    d = kalshi._get(f'/series/{series}/markets/{ticker}/candlesticks',
                    dict(start_ts=int(start.timestamp()), end_ts=int(end.timestamp()), period_interval=minutes), retries=3)
    return d.get('candlesticks') or []


def throttled(fn):
    def call(*a):
        time.sleep(0.12)
        return fn(*a)
    return call


# ------------------------------------------------------------------ build
def picks_files(root: Path) -> list[tuple[Path, dict]]:
    out = []
    for p in sorted(root.glob('*picks*_results.json')):
        try:
            d = json.loads(p.read_text())
        except Exception as e:
            print(f'Skipping {p.name}: {e}', file=sys.stderr)
            continue
        if isinstance(d, dict) and d.get('date'):
            out.append((p, d))
    return out


def build(root: Path, old: dict | None, fetch=None, candles=None, at: datetime | None = None, extra: list[Path] = ()) -> dict:
    at = at or now_utc()
    fetch = fetch or throttled(kalshi_market)
    candles = candles or kalshi_candles
    ledger = [dict(e) for e in (old or {}).get('ledger', [])]
    files = picks_files(root)
    try:
        rec = json.loads((root / RECOMMENDATIONS).read_text())
    except FileNotFoundError:
        rec = None
    for p in extra:
        files.append((p, json.loads(p.read_text())))
    added = 0
    for path, d in files:
        added += record(ledger, published(path, d, lists=rec is None), at)
    added += record(ledger, match_candidates(root) if rec is None else recommended(rec), at)
    # Open picks whose game has not started are fetched too, so CLV can keep their latest price.
    g = grade(ledger, fetch, at, also=[e['ticker'] for e in ledger if e['category'] != 'parlay' and e.get('close_price') is None
                                         and (parse_time(e.get('starts')) or at) > at])
    clv = closing_lines(ledger, g['markets'], candles, at)
    current = [(p, d) for p, d in files if p not in extra]
    moves = line_moves(current, ledger, g['markets'], fetch, candles, at, recommended(rec))
    ledger.sort(key=lambda e: (e['date'], e['recorded_at'], e['id']))
    mark_repeats(ledger)
    mark_late(ledger)
    notes = []
    if g['errors']:
        notes.append(f"Kalshi could not be reached for {len(g['errors'])} contracts; they stay pending until the next run.")
    return dict(schema_version=1, generated_at=iso(at), added=added, ledger=ledger, summary=summarise(ledger), line_moves=moves,
                recap=recap(ledger, at), clv_run=clv,
                files=[p.name for p, _ in files], errors=g['errors'][:20], notes=notes,
                settings=dict(kelly_fraction=KELLY_FRACTION, max_single=MAX_SINGLE, parlay_kelly_fraction=PARLAY_KELLY_FRACTION,
                              max_parlay=MAX_PARLAY, max_game=MAX_GAME, t_confirm=T_CONFIRM, reference_edge=REFERENCE_EDGE, reference_bankroll=REFERENCE_BANKROLL, move_flag=MOVE_FLAG,
                              top_model_picks=TOP_MODEL_PICKS, clv_tie=CLV_TIE),
                rules=('A pick is recorded the first time the site shows it before its game starts, at the price shown then, '
                       'and is never edited or removed. Results come from Kalshi\'s settlement of each contract. '
                       'Profit is after Kalshi\'s taker fee. Parlays are graded as the product of their legs at the single-contract '
                       'prices the site showed; Kalshi prices its own combos differently. '
                       'Closing price = Kalshi\'s price to buy the same side in the last minute before the game started; '
                       'a pick beat the close when that price is at least 1\u00a2 above the price recorded. '
                       'Since 18 Dec 2026, suggested stakes on single picks of the same game share one 2% cap. '
                       'The parlay cards re-pick their legs as prices move during the day; every version is kept, '
                       'but only the first version of each card per day counts in the record. '
                       'Since 22 Dec 2026 La Liga, Premier League and CDL match picks are recorded too: one per match, '
                       'at Kalshi\'s price on the first refresh in the last 24 hours before it starts. '
                       'A pick counts only if it was saved here before its game started; later ones are kept but not counted. '
                       'Since 24 Dec 2026 each game gets one call, and the first Best Pick on a game is what is recorded; '
                       'the older Model picks and Best plays lists stay as history.'))


def validate(d: dict, old: dict | None = None) -> None:
    if d.get('schema_version') != 1 or not isinstance(d.get('ledger'), list) or 'summary' not in d:
        raise ValueError('Bad tracker file')
    ids = [e['id'] for e in d['ledger']]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate pick in ledger')
    if old:
        prev = {e['id']: e for e in old.get('ledger', [])}
        missing = set(prev) - set(ids)
        if missing:
            raise ValueError(f'Ledger lost {len(missing)} recorded picks; refusing to publish')
        cur = {e['id']: e for e in d['ledger']}
        for k, e in prev.items():
            for f in ('ask', 'cost', 'model_prob', 'ticker', 'side', 'date'):
                if e.get(f) != cur[k].get(f):
                    raise ValueError(f'Recorded pick {k} changed ({f}); refusing to publish')
            if e['result'] != PENDING and cur[k]['result'] != e['result']:
                raise ValueError(f'Settled pick {k} changed result; refusing to publish')
            if e.get('close_price') is not None and cur[k].get('close_price') != e['close_price']:
                raise ValueError(f'Closing price of pick {k} changed; refusing to publish')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--output', type=Path, default=ROOT / OUTPUT)
    ap.add_argument('--seed', type=Path, action='append', default=[], help='also record picks from an older picks file')
    ap.add_argument('--offline', action='store_true', help='record new picks only; no Kalshi grading or prices')
    a = ap.parse_args()
    old = json.loads(a.output.read_text()) if a.output.exists() else None
    if a.offline:
        def no_net(*_):
            raise RuntimeError('offline')
        out = build(ROOT, old, fetch=no_net, candles=no_net, extra=a.seed)
        out['notes'].append('Offline run: results and prices were not checked.')
    else:
        out = build(ROOT, old, extra=a.seed)
    validate(out, old)
    tmp = a.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, indent=1, allow_nan=False))
    tmp.replace(a.output)
    s = out['summary']['overall']
    print(f"Saved {a.output.name}: {len(out['ledger'])} picks recorded ({out['added']} new), {s['settled']} settled, "
          f"{s['won']}-{s['lost']}" + (f", {s['void']} void" if s['void'] else '') + f", flat profit ${s['flat_profit']:+.2f} on ${s['flat_staked']} staked.")
    flagged = [m for m in out['line_moves'] if m['direction']]
    if flagged:
        print(f'{len(flagged)} open picks moved {MOVE_FLAG*100:.0f}c or more.')
    for n in out['notes']:
        print('Note:', n)


if __name__ == '__main__':
    main()
