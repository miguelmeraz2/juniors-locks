"""v0.21.55 Today's parlay from any of today's games, and the soccer and CDL parlays of the day.

Runs after game_results.py and the picks files, and reads what they saved. The NFL, NBA and college football
parlays are made in their own picks files; the search is the same one (parlay.py): the set of legs with similar
odds most likely to hit that pays about 2x, with as many legs as it takes, one per game.

Today: every sport and every kind of bet on games that start today (Pacific time), none started yet, compared
together: our picks to win that our own model agrees with, and any spread, total, player prop or soccer bet
Kalshi and our number both favour. Until v0.21.54 only our picks to win were looked at on most days. That left
out every spread, total and prop, and since the NBA has the most games it was nearly always an NBA parlay.
  chance  Kalshi's own chance for each leg, moved at most MOST_EDGE towards ours. On past games every kind of leg
          hit about as often as Kalshi's price said, and none of our larger edges on them has a winning record.
  mix     sets within MIX of the most likely one are as good as tied (prices are whole cents), so the one from
          the most sports is taken.
On past games since August 2025 (our picks to win from three sports, NFL main spreads and NFL props): 54 of 103
hit, 50% expected, -2.4 units after fees. The rule before it: 46 of 89, 53% expected, -8.2 units. The difference
is well inside luck. NBA and college spreads, totals and props were not in that test.

Soccer: the next match day's bets, or the next few days' when one day can't make 2x. The chance is Kalshi's
price nudged a tenth of the way to the goals model, as in the Bet Builder.
CDL: the team Kalshi favours in each match, once Kalshi has prices. The CDL model isn't used: Kalshi beat it.

A parlay stays for the day, at the price it had when it was picked, so what the page shows is what the
Pick tracker records and grades. Later runs only update today's price and say when our pick on a leg has changed.
One made by an older rule is made again if none of its games has started; Today's has another name, so the
tracker counts both.

Reads  game_results.json, the picks files, the soccer and CDL files, mixed_picks_results.json (its own last file)
Writes mixed_picks_results.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import kalshi
import parlay as search

ROOT = Path(__file__).resolve().parent
OUTPUT = 'mixed_picks_results.json'
SITE_TZ = ZoneInfo('America/Los_Angeles')
SPORTS = ('nfl', 'nba', 'cfb')      # the sports in game_results.json with a pick to win
LEG_PRICE = (0.50, 0.92)
LEG_GAP = 0.05                      # widest bid-ask gap for a leg
FRESH = timedelta(hours=3)          # a price older than this is not used
LEAST_OWN = 0.50                    # our own model has to agree with every winner leg, even on a weak day
RULE = 'all'                        # the step saved with a parlay; older ones are usual, legs, any, payout and thin
MOST_EDGE = 0.01                    # most our number can move a leg's chance away from Kalshi's when legs are ranked
MIX = 0.01                          # sets this close in chance count as tied: the most sports wins
ANY_MIN_OI = 100                    # contracts open, for the legs that aren't our pick to win
SOCCER_WEIGHT = 0.1                 # as MODEL_WEIGHT in soccer_lines.js
SOCCER = {'epl': 'Premier League', 'laliga': 'La Liga'}
PICKS = {'nfl': 'daily_picks_results.json', 'nba': 'nba_picks_results.json', 'cfb': 'cfb_picks_results.json'}
NAME = 'Today’s parlay (all bets)'
NONE = 'No parlay right now. It needs bets from at least two of today’s games that haven’t started and with similar odds that pay about 2x together.'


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


def leg_for(rec: dict, now: datetime) -> dict | None:
    """Our pick to win as a parlay leg, or None when it does not pass the rule."""
    win, start = our_winner(rec), parse_time(rec.get('kickoff'))
    if rec['sport'] not in SPORTS or not win or not start or start <= now or start.astimezone(SITE_TZ).date() != now.astimezone(SITE_TZ).date():
        return None
    seen = parse_time((rec.get('market') or {}).get('lines_at') or rec.get('snapshot_at'))
    quote = (rec.get('winner_quotes') or {}).get(win['side'])
    home_win = (rec.get('model') or {}).get('home_win')
    if not quote or not seen or now - seen > FRESH or home_win is None or win.get('model_prob') is None:
        return None
    own = home_win if win['side'] == 'home' else 1 - home_win
    # Whole percents, as recommend.py compares them.
    if round(own * 100) < round(LEAST_OWN * 100) or not LEG_PRICE[0] <= quote['ask'] <= LEG_PRICE[1] or quote['ask'] - quote['bid'] > LEG_GAP + 1e-9:
        return None
    team = rec.get(win['side'] + '_name') or rec[win['side']]
    fee = quote.get('fee') if quote.get('fee') is not None else kalshi.fee_per_contract(quote['ask'])
    return dict(ticker=quote['ticker'], url=quote.get('url'), side='yes', kind='moneyline', label=team + ' to win', sport=rec['sport'],
                game=f"{rec['away']} @ {rec['home']}", key=rec['key'], team=rec[win['side']], starts=rec['kickoff'],
                ask=r4(quote['ask']), fee=r4(fee), cost=r4(quote['ask'] + fee), model_prob=r4(win['model_prob']),
                market_prob=r4((quote['ask'] + quote['bid']) / 2), own=r4(own))


def is_today(start: datetime | None, now: datetime) -> bool:
    return bool(start and start > now and start.astimezone(SITE_TZ).date() == now.astimezone(SITE_TZ).date())


def fresh(at, now: datetime) -> bool:
    t = parse_time(at)
    return bool(t and now - t <= FRESH)


def usable(x: dict) -> bool:
    """A price a leg can use: 50c to 92c with a small gap between bid and ask."""
    return bool(x.get('bid')) and LEG_PRICE[0] <= x['ask'] <= LEG_PRICE[1] and x['ask'] - x['bid'] <= LEG_GAP + 1e-9


def pool_legs(files: dict, results: dict, now: datetime) -> list[dict]:
    """Every clean NFL, NBA and college football bet in the picks files that Kalshi and our number both favour."""
    out, games = [], {}
    for r in results.get('games') or []:
        t = parse_time(r.get('kickoff'))
        if t and t > now:
            games.setdefault((r['sport'], f"{r['away']} @ {r['home']}"), r)
    for sport in PICKS:
        d = files.get(sport) or {}
        if not fresh(d.get('kalshi_retrieved_at'), now):
            continue
        for x in d.get('parlay_pool') or []:
            rec = games.get((sport, x['game']))
            # Winners come from leg_for, which also asks our own model.
            if not rec or x['kind'] == 'moneyline' or (x.get('model_raw') or 1) < LEAST_OWN or not usable(x) or x['model_prob'] < 0.5 or (x.get('open_interest') or 0) < ANY_MIN_OI:
                continue
            win = our_winner(rec)
            if win and kalshi.against_pick(x, rec[win['side']], rec.get(win['side'] + '_name')):
                continue
            out.append(dict({k: x.get(k) for k in ('ticker', 'url', 'side', 'kind', 'label', 'game', 'player', 'team', 'model_prob', 'market_prob', 'ask', 'bid', 'fee', 'cost')},
                            sport=sport, key=rec['key'], starts=rec['kickoff']))
    return out


def soccer_no(label: str) -> str:
    """The other side of a soccer bet, worded as in parlay_builder.js."""
    if label == 'Draw':
        return 'No draw'
    if label.lower() == 'both teams score':
        return 'Not both teams score'
    if label.startswith('Over '):
        return 'Under ' + label[5:]
    if label.endswith(' wins'):
        return label[:-5] + ' does not win'
    return label.replace(' wins by ', ' does not win by ') if ' wins by ' in label else 'No: ' + label


def soccer_legs(league: str, d: dict | None, now: datetime) -> list[dict]:
    """Both sides of every priced bet on matches still to start."""
    out = []
    if not d or not fresh(d.get('generated_at'), now):
        return out
    for u in d.get('upcoming') or []:
        start = parse_time(u.get('kickoff'))
        if u.get('started') or not start or start <= now or not u.get('event_ticker'):
            continue
        for m in u.get('markets') or []:
            if not m.get('ask') or not m.get('bid') or m.get('model') is None:
                continue
            for side in ('yes', 'no'):
                yes = side == 'yes'
                ask, bid = (m['ask'], m['bid']) if yes else (round(1 - m['bid'], 4), round(1 - m['ask'], 4))
                mid, own = (ask + bid) / 2, m['model'] if yes else 1 - m['model']
                fee = kalshi.fee_per_contract(ask)
                x = dict(ticker=m['ticker'], url=m.get('url'), side=side, kind='match', label=m['label'] if yes else soccer_no(m['label']), sport=league,
                         game=f"{u['home_short']} vs {u['away_short']}", key=u['event_ticker'], starts=u['kickoff'], ask=r4(ask), bid=r4(bid), fee=r4(fee),
                         cost=r4(ask + fee), model_prob=r4(mid + SOCCER_WEIGHT * (own - mid)), market_prob=r4(mid))
                if usable(x):
                    out.append(x)
    return out


def cdl_legs(cdl: dict | None, prices: dict | None, now: datetime) -> list[dict]:
    """The team Kalshi favours in each CDL match it has priced."""
    out = []
    if not cdl or not prices or not fresh(prices.get('kalshi_retrieved_at'), now):
        return out
    for r in prices.get('cdl_compare') or []:
        match = next((u for u in cdl.get('upcoming') or [] if (u.get('team1'), u.get('team2')) == (r.get('team1'), r.get('team2'))
                      and prices.get('date') in (str(u.get('date'))[:10], (parse_time(u.get('date')) or now).astimezone(SITE_TZ).date().isoformat())), None)
        start = parse_time(match and match.get('date'))
        if not start or start <= now or not r.get('yes_ask') or not r.get('yes_bid') or r['kalshi_mid'] <= 0.5:
            continue
        fee = kalshi.fee_per_contract(r['yes_ask'])
        x = dict(ticker=r['ticker'], url=r.get('url'), side='yes', kind='moneyline', label=f"{r['team']} to win", sport='cdl', team=r['team'],
                 game=f"{r['team1']} vs {r['team2']}", key=f"{r['team1']}|{r['team2']}", starts=match['date'], ask=r4(r['yes_ask']), bid=r4(r['yes_bid']), fee=r4(fee),
                 cost=r4(r['yes_ask'] + fee), model_prob=r['kalshi_mid'], market_prob=r['kalshi_mid'])
        if usable(x):
            out.append(x)
    return out


def order(legs: list[dict]) -> list[dict]:
    return sorted(legs, key=lambda x: (x['starts'], x['ticker']))


def chance(x: dict) -> float:
    """A leg's chance for ranking: Kalshi's, moved at most MOST_EDGE towards ours."""
    return x['market_prob'] + max(-MOST_EDGE, min(MOST_EDGE, x['model_prob'] - x['market_prob']))


def choose(legs: list[dict]) -> list[dict] | None:
    best = search.choose([dict(x, model_prob=chance(x), full=x) for x in legs], mix=MIX)
    return best and order([x['full'] for x in best])


def make(legs: list[dict], pool: list[dict], at: str) -> dict:
    """The parlay as saved, with how many bets from each sport it was chosen from."""
    return dict(name=NAME, step=RULE, legs=legs, picked_at=at, considered=dict(Counter(x['sport'] for x in pool)), **search.numbers(legs))


def refresh(parlay: dict, games: dict, now: datetime, quotes: dict | None = None) -> dict:
    """The same bet, with its price now and any leg whose pick on the card has since changed."""
    out = dict(parlay, price_now=None, changed=[])
    asks = []
    for x in parlay['legs']:
        rec = games.get(x['key']) or {}
        win = our_winner(rec)
        # game_results.py names teams one way; a leg from a picks file can use another code for the same team.
        if win and kalshi.against_pick(x, rec[win['side']], rec.get(win['side'] + '_name')):
            out['changed'].append(x['label'])
        side = next((s for s in ('home', 'away') if x.get('kind') == 'moneyline' and x['side'] == 'yes' and x.get('team') and rec.get(s) == x['team']), None)
        asks.append(((rec.get('winner_quotes') or {}).get(side) or {}).get('ask') if side else (quotes or {}).get((x['ticker'], x['side'])))
    if all(asks) and all(parse_time(x['starts']) > now for x in parlay['legs']):
        out['price_now'] = r4(math.prod(asks))
    return out


def waiting(parlay: dict, now: datetime) -> bool:
    return all(parse_time(x['starts']) > now for x in parlay['legs'])


def section(name: str, legs: list[dict], old: dict | None, note: str, now: datetime) -> dict:
    """One soccer league's or the CDL's parlay: kept until its first game's day is over."""
    day = lambda s: parse_time(s).astimezone(SITE_TZ).date().isoformat()
    parlay = (old or {}).get('parlay')
    over = parlay and day(parlay['legs'][0]['starts']) < now.astimezone(SITE_TZ).date().isoformat()
    older = parlay and parlay.get('step') != RULE and waiting(parlay, now)   # made before legs had to have similar odds
    if not parlay or over or older:
        best = search.widen([legs], lambda x: day(x['starts']))
        best = best and order(best)
        parlay = best and dict(name=name, step=RULE, legs=best, date=day(best[0]['starts']), picked_at=now.isoformat(timespec='seconds'), **search.numbers(best))
    if parlay:
        parlay = refresh(parlay, {}, now, {(x['ticker'], x['side']): x['ask'] for x in legs})
    return dict(parlay=parlay or None, parlay_note=None if parlay else note)


def build(results: dict, old: dict | None, now: datetime | None = None, files: dict | None = None) -> dict:
    now, files = now or now_utc(), files or {}
    date, at = now.astimezone(SITE_TZ).date().isoformat(), now.isoformat(timespec='seconds')
    games = {r['key']: r for r in results.get('games') or []}
    legs = [x for x in (leg_for(r, now) for r in games.values()) if x]
    soccer = {k: soccer_legs(k, files.get(k), now) for k in SOCCER}
    others = pool_legs(files, results, now) + [x for v in soccer.values() for x in v]
    parlay = old['parlay'] if old and old.get('date') == date and old.get('parlay') else None
    if not parlay or (parlay.get('step') != RULE and waiting(parlay, now)):
        everything = legs + [x for x in others if is_today(parse_time(x['starts']), now)]
        best = choose(everything)
        if best:
            parlay = make(best, everything, at)
    was = (old or {}).get('sections') or {}
    sections = {k: section(f'{label} parlay of the day', soccer[k], was.get(k),
                           f'No {label} parlay right now. It needs Kalshi prices on at least two upcoming matches that pay about 2x together.', now)
                for k, label in SOCCER.items()}
    sections['cdl'] = section('CDL parlay of the day', cdl_legs(files.get('cdl'), files.get('nfl'), now), was.get('cdl'),
                              'No CDL parlay right now. It appears once Kalshi has prices on at least two matches the same day.', now)
    quotes = {(x['ticker'], x['side']): x['ask'] for x in others}
    return dict(schema_version=1, sport='mixed', generated_at=at, kalshi_retrieved_at=at, date=date, markets_seen=len(games), picks=[], top_picks=[],
                eligible=len(legs), parlay=refresh(parlay, games, now, quotes) if parlay else None, parlay_note=None if parlay else NONE,
                sections=sections)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='accepted for the refresh; this script downloads nothing')
    ap.parse_args(argv)
    results = read(ROOT / 'game_results.json')
    if not results:
        print('game_results.json is missing', file=sys.stderr)
        return 1
    files = {k: read(ROOT / f) for k, f in {**PICKS, 'epl': 'epl_results.json', 'laliga': 'laliga_results.json', 'cdl': 'cdl_results.json'}.items()}
    d = build(results, read(ROOT / OUTPUT), files=files)
    (ROOT / OUTPUT).write_text(json.dumps(d, indent=1))
    p = d['parlay']
    print(f"Today's parlay {d['date']}: " + (', '.join(x['label'] for x in p['legs']) + f" pays about {p['payout_multiple']:.2f}x, from {sum((p.get('considered') or {}).values())} bets" if p else 'none today'))
    for k, v in d['sections'].items():
        print(f"{k}: " + (', '.join(x['label'] for x in v['parlay']['legs']) if v['parlay'] else v['parlay_note']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
