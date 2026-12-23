"""v0.21.37 Today's parlay: the best parlay from all of today's games, from one sport or several.

Runs after game_results.py and reads the games it saved, so a leg is always our own pick to win
on the game card. Today's NFL, NBA and college football games only (Pacific time), none started
yet, 2 to 4 legs priced from 50c to 92c with a small gap between bid and ask. The first step that
finds a parlay is used, and within a step the set most likely to hit:
  usual    our own model at or above the sport's "Take it" cutoff for a pick to win on every leg
           (confidence.json), and all legs together cost 44c to 54c, so it pays about 2x
  payout   the same strong legs, but together they cost 36c to 70c
  legs     any of our picks our own model agrees with (50% or higher), at 44c to 54c together
  thin     the same picks at 25c to 75c together: whatever the day has
Everything after "usual" is marked as below our usual standard. TESTED is how each step did on past
games since August 2025 (scripts in the project's mixed-parlay folder). Until v0.21.36 a parlay had
to mix two sports. CDL and soccer are left out: they were not in the test.

A parlay stays for the day, at the price it had when it was picked, so what the page shows is what the
Pick tracker records and grades. One exception: a below-standard parlay gives way to a usual one that
turns up before its first game starts. The two have different names, so the tracker counts both.
Later runs only update today's price and say when our pick on a leg has changed.

Reads  game_results.json, confidence.json, mixed_picks_results.json (its own last file)
Writes mixed_picks_results.json
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import kalshi

ROOT = Path(__file__).resolve().parent
OUTPUT = 'mixed_picks_results.json'
SITE_TZ = ZoneInfo('America/Los_Angeles')
SPORTS = {'nfl': 'NFL', 'nba': 'NBA', 'cfb': 'NCAAF'}   # game_results.json name -> confidence.json name
LEG_PRICE = (0.50, 0.92)
LEG_GAP = 0.05                      # widest bid-ask gap for a leg
MAX_LEGS = 4
POOL = 14                           # most likely legs tried, as in the test
FRESH = timedelta(hours=3)          # a price older than this is not used
LEAST_OWN = 0.50                    # our own model has to agree with every leg, even on a weak day
# (step, strong legs only, lowest and highest price of all legs together)
STEPS = (('usual', True, 0.44, 0.54), ('payout', True, 0.36, 0.70), ('legs', False, 0.44, 0.54), ('thin', False, 0.25, 0.75))
TESTED = {'usual': dict(parlays=85, hits=48), 'payout': dict(parlays=11, hits=7), 'legs': dict(parlays=16, hits=8), 'thin': dict(parlays=18, hits=3)}
NAME, WEAK_NAME = 'Today’s parlay', 'Today’s parlay (below our usual standard)'
NONE = 'No parlay right now. It needs at least two of today’s games with a Kalshi price and a pick our own data agrees with.'


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(s):
    try:
        t = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def read(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def r4(x):
    return None if x is None else round(float(x), 4)


def our_winner(rec: dict) -> dict | None:
    return next((p for p in rec.get('predictions') or [] if p['market'] == 'winner'), None)


def leg_for(rec: dict, conf: dict, now: datetime) -> dict | None:
    """Our pick to win as a parlay leg, or None when it does not pass the rule."""
    win, start = our_winner(rec), parse_time(rec.get('kickoff'))
    if rec['sport'] not in SPORTS or not win or not start or start <= now or start.astimezone(SITE_TZ).date() != now.astimezone(SITE_TZ).date():
        return None
    seen = parse_time((rec.get('market') or {}).get('lines_at') or rec.get('snapshot_at'))
    quote = (rec.get('winner_quotes') or {}).get(win['side'])
    home_win = (rec.get('model') or {}).get('home_win')
    cutoff = ((conf.get('sports') or {}).get(SPORTS[rec['sport']]) or {}).get('take_at')
    if not quote or not seen or now - seen > FRESH or home_win is None or cutoff is None or win.get('model_prob') is None:
        return None
    own = home_win if win['side'] == 'home' else 1 - home_win
    # Whole percents, as confidence.js compares them.
    if round(own * 100) < round(LEAST_OWN * 100) or not LEG_PRICE[0] <= quote['ask'] <= LEG_PRICE[1] or quote['ask'] - quote['bid'] > LEG_GAP + 1e-9:
        return None
    team = rec.get(win['side'] + '_name') or rec[win['side']]
    fee = quote.get('fee') if quote.get('fee') is not None else kalshi.fee_per_contract(quote['ask'])
    return dict(ticker=quote['ticker'], url=quote.get('url'), side='yes', kind='moneyline', label=team + ' to win', sport=rec['sport'],
                game=f"{rec['away']} @ {rec['home']}", key=rec['key'], team=rec[win['side']], starts=rec['kickoff'],
                ask=r4(quote['ask']), fee=r4(fee), cost=r4(quote['ask'] + fee), model_prob=r4(win['model_prob']),
                market_prob=r4((quote['ask'] + quote['bid']) / 2), own=r4(own), strong=round(own * 100) >= round(cutoff * 100))


def choose(legs: list[dict]) -> tuple[str, list[dict]] | None:
    """The first step that finds a parlay, and its set most likely to hit (highest price)."""
    for step, strong, low, high in STEPS:
        pool = sorted((x for x in legs if x['strong'] or not strong), key=lambda x: (-x['ask'], x['ticker']))[:POOL]
        best = None
        for n in range(2, MAX_LEGS + 1):
            for c in itertools.combinations(pool, n):
                price = math.prod(x['ask'] for x in c)
                if low - 1e-9 <= price <= high + 1e-9 and (best is None or price > best[0]):
                    best = (price, c)
        if best:
            return step, sorted(best[1], key=lambda x: (x['starts'], x['ticker']))
    return None


def make(step: str, legs: list[dict], at: str) -> dict:
    price, cost = math.prod(x['ask'] for x in legs), math.prod(x['cost'] for x in legs)
    prob = math.prod(x['model_prob'] for x in legs)
    return dict(name=NAME if step == 'usual' else WEAK_NAME, step=step, legs=legs, picked_at=at, tested=TESTED[step],
                combined_model_prob=r4(prob), combined_market_prob=r4(math.prod(x['market_prob'] for x in legs)),
                price_product=r4(price), price_with_fees=r4(cost), payout_multiple=r4(1 / price), ev_per_dollar=r4(prob / cost - 1))


def refresh(parlay: dict, games: dict, now: datetime) -> dict:
    """The same bet, with its price now and any leg whose pick on the card has since changed."""
    out = dict(parlay, price_now=None, changed=[])
    asks = []
    for x in parlay['legs']:
        rec = games.get(x['key']) or {}
        win = our_winner(rec)
        if win and rec[win['side']] != x['team']:
            out['changed'].append(x['label'])
        side = 'home' if rec.get('home') == x['team'] else 'away'
        asks.append(((rec.get('winner_quotes') or {}).get(side) or {}).get('ask'))
    if all(asks) and all(parse_time(x['starts']) > now for x in parlay['legs']):
        out['price_now'] = r4(math.prod(asks))
    return out


def build(results: dict, conf: dict, old: dict | None, now: datetime | None = None) -> dict:
    now = now or now_utc()
    date, at = now.astimezone(SITE_TZ).date().isoformat(), now.isoformat(timespec='seconds')
    games = {r['key']: r for r in results.get('games') or []}
    legs = [x for x in (leg_for(r, conf, now) for r in games.values()) if x]
    parlay = old['parlay'] if old and old.get('date') == date and old.get('parlay') else None
    if parlay and 'step' not in parlay:   # saved by v0.21.36 or older, which only made usual ones
        parlay = dict(parlay, step='usual', tested=TESTED['usual'])
    waiting = parlay and parlay['step'] != 'usual' and all(parse_time(x['starts']) > now for x in parlay['legs'])
    if not parlay or waiting:
        best = choose(legs)
        if best and (not parlay or best[0] == 'usual'):
            parlay = make(*best, at)
    return dict(schema_version=1, sport='mixed', generated_at=at, kalshi_retrieved_at=at, date=date, markets_seen=len(games), picks=[], top_picks=[],
                eligible=sum(x['strong'] for x in legs), parlay=refresh(parlay, games, now) if parlay else None, parlay_note=None if parlay else NONE)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='accepted for the refresh; this script downloads nothing')
    ap.parse_args(argv)
    results, conf = read(ROOT / 'game_results.json'), read(ROOT / 'confidence.json')
    if not results or not conf:
        print('game_results.json or confidence.json is missing', file=sys.stderr)
        return 1
    d = build(results, conf, read(ROOT / OUTPUT))
    (ROOT / OUTPUT).write_text(json.dumps(d, indent=1))
    p = d['parlay']
    print(f"Today's parlay {d['date']}: {d['eligible']} strong picks; " + (', '.join(x['label'] for x in p['legs']) + f" pays about {p['payout_multiple']:.2f}x ({p['step']})" if p else 'none today'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
