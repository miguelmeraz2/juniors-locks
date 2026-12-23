"""v0.21.35 NBA opening prices, on paper: our chance against Kalshi's first price on each game. No money placed.

Why: on past games our model lost money at Kalshi's prices from 3 days before tip-off onwards. Only the
first hours after a game opened (about 4 days out) looked different, so this follows that one case on new games.
Rules were fixed on Dec 23, 2026, before any game here was played (docs/NBA_OPEN_PAPER.md):
  - One look per game: the first refresh that finds both teams' markets quoted (bid and ask, 10c apart or
    less) at least 84 hours before tip-off. Whatever that look says, the game is not looked at again.
  - Paper pick: the side where our chance beats Kalshi's ask plus fee by more than 3c. Otherwise "no pick".
  - Later price: the middle of Kalshi's bid and ask 1 hour before tip-off, minus what the pick cost.
  - Judged after 150 picks with a later price: it passes only if that average is above zero.
The ledger only grows. A look is never edited or removed; the later price and the result are filled in once.
Do not change FREEZE or the numbers below. A new idea gets its own file and start date.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import kalshi

ROOT = Path(__file__).resolve().parent
OUT = 'nba_open_results.json'
SERIES = 'KXNBAGAME'
FREEZE = '2026-12-23T18:00:00+00:00'
MIN_LEAD = timedelta(hours=84)
MAX_GAP = 0.10
MIN_EDGE = 0.03
LATER = timedelta(hours=1)       # the later price is read this long before tip-off
GIVE_UP = timedelta(days=3)      # stop asking Kalshi for a later price it does not have
JUDGE_AFTER = 150
TIP_OFFSET = timedelta(hours=3)  # Kalshi lists the expected end; tip-off is 3 hours earlier (as in nba_picks.py)
FIXED = ('id', 'game', 'date', 'home', 'away', 'looked_at', 'hours_before', 'home_chance', 'quotes', 'data_through', 'pick')


def now_utc():
    return datetime.now(timezone.utc)


def iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec='seconds')


def when(s):
    return datetime.fromisoformat(str(s).replace('Z', '+00:00'))


def r4(x):
    return None if x is None else round(float(x), 4)


def num(m, k):
    try:
        x = float(m.get(k))
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def events(markets, split):
    """{event: dict(date, away, home, start, sides={team: market})}. split(teams) -> (away, home) or None."""
    out = {}
    for m in markets:
        ev = kalshi.parse_event(m.get('event_ticker', ''))
        pair = ev and split(ev['teams'])
        if not pair or not m.get('occurrence_datetime'):
            continue
        e = out.setdefault(m['event_ticker'], dict(date=ev['date'], away=pair[0], home=pair[1], start=when(m['occurrence_datetime']) - TIP_OFFSET, sides={}))
        team = split_team(m['ticker'].rsplit('-', 1)[1], pair)
        if team:
            e['sides'][team] = m
    return out


def split_team(suffix, pair):
    from nba_picks import code
    c = code(suffix)
    return c if c in pair else None


def quote(m):
    """Kalshi's two-sided quote on a team's own market, or None if it is empty or too wide."""
    b, a = num(m, 'yes_bid_dollars'), num(m, 'yes_ask_dollars')
    if m.get('status') not in ('active', 'open') or b is None or a is None or not 0 < b < a < 1 or a - b > MAX_GAP + 1e-9:
        return None
    return dict(ticker=m['ticker'], bid=r4(b), ask=r4(a), offered=num(m, 'yes_ask_size_fp'), traded=num(m, 'volume_fp'))


def ready(evs, ledger, at):
    """Games due their one look now."""
    seen = {e['id'] for e in ledger}
    out = {}
    for k, e in evs.items():
        if k in seen or e['start'] - at < MIN_LEAD or set(e['sides']) != {e['home'], e['away']}:
            continue
        q = {t: quote(m) for t, m in e['sides'].items()}
        if all(q.values()):
            out[k] = dict(e, quotes=q)
    return out


def look(key, e, home_chance, names, at, data_through):
    """The one look at a game: a ledger row, with a paper pick if a side clears the rule."""
    best = None
    for t in (e['home'], e['away']):
        q = e['quotes'][t]
        p = home_chance if t == e['home'] else 1 - home_chance
        cost = q['ask'] + kalshi.fee_per_contract(q['ask'])
        c = dict(team=t, label=f'{names[t]} win', ticker=q['ticker'], url=f'https://kalshi.com/markets/{SERIES.lower()}/event/{key.lower()}',
                 ask=q['ask'], cost=r4(cost), chance=r4(p), edge=r4(p - cost), offered=q['offered'])
        if p - cost > MIN_EDGE and (best is None or c['edge'] > best['edge']):
            best = c
    return dict(id=key, game=f"{e['away']} @ {e['home']}", date=e['date'], home=e['home'], away=e['away'], starts=iso(e['start']),
                looked_at=iso(at), hours_before=round((e['start'] - at).total_seconds() / 3600, 1), home_chance=r4(home_chance),
                quotes=e['quotes'], data_through=data_through, pick=best, later_price=None, gain=None, result='pending' if best else None, payout=None)


def mid_at(candles, cut):
    """Middle of the last two-sided quote (10c or less) at or before cut."""
    best = None
    for c in sorted(candles or [], key=lambda c: c.get('end_period_ts', 0)):
        if c.get('end_period_ts', 0) > cut.timestamp():
            break
        b, a = num(c.get('yes_bid') or {}, 'close_dollars'), num(c.get('yes_ask') or {}, 'close_dollars')
        if b is not None and a is not None and 0 < b < a < 1 and a - b <= MAX_GAP + 1e-9:
            best = (a + b) / 2
    return best


def update(ledger, evs, fetch, candles, at):
    """Fill in the later price and the result of paper picks, once each."""
    errors = []
    for e in ledger:
        k = e['pick']
        if not k:
            continue
        if e['id'] in evs and e['later_price'] is None and at < when(e['starts']):
            e['starts'] = iso(evs[e['id']]['start'])  # Kalshi moves the listed time when a game is rescheduled
        start = when(e['starts'])
        try:
            if e['later_price'] is None and not e.get('later_missing') and at >= start:
                cut = start - LATER
                v = mid_at(candles(k['ticker'], cut - timedelta(hours=12), cut), cut)
                if v is not None:
                    e['later_price'], e['gain'] = r4(v), r4(v - k['cost'])
                elif at - start > GIVE_UP:
                    e['later_missing'] = True
            if e['result'] == 'pending' and at >= start:
                m = fetch(k['ticker'])
                pay = num(m, 'settlement_value_dollars')
                if m.get('status') in ('finalized', 'settled') and pay is not None:
                    e['payout'] = r4(pay)
                    e['result'] = 'won' if pay == 1 else 'lost' if pay == 0 else 'void'
        except Exception as x:  # Kalshi is busy: try again next refresh
            errors.append(f"{k['ticker']}: {x}"[:200])
    return errors


def summary(ledger):
    picks = [e for e in ledger if e['pick']]
    gains = [e['gain'] for e in picks if e['gain'] is not None]
    done = [e for e in picks if e['result'] in ('won', 'lost', 'void')]
    n = len(gains)
    mean = sum(gains) / n if n else None
    half = 1.96 * math.sqrt(sum((g - mean) ** 2 for g in gains) / (n - 1) / n) if n > 1 else None
    offered = sorted(e['pick']['offered'] for e in picks if e['pick']['offered'] is not None)
    profit = sum(e['payout'] / e['pick']['cost'] - 1 for e in done)
    judged = None
    if n >= JUDGE_AFTER:
        first = [e['gain'] for e in sorted((e for e in picks if e['gain'] is not None), key=lambda e: (e['starts'], e['id']))[:JUDGE_AFTER]]
        judged = 'passed' if sum(first) > 0 else 'failed'
    return dict(games=len(ledger), picks=len(picks), priced=n, judge_after=JUDGE_AFTER, avg_gain=r4(mean),
                gain_low=r4(mean - half) if half is not None else None, gain_high=r4(mean + half) if half is not None else None,
                won=sum(e['result'] == 'won' for e in done), lost=sum(e['result'] == 'lost' for e in done), void=sum(e['result'] == 'void' for e in done),
                profit=r4(profit), typical_offered=offered[len(offered) // 2] if offered else None, verdict=judged)


def chances(due, evs):
    """Our home win chance for each due game: the NBA score model on games finished so far (rest from the schedule)."""
    import pandas as pd
    import nba_picks as N
    p = N.load_logs(ROOT / 'cache')
    rows, state = N.features(p)
    m = N.fit(rows)
    out = {}
    for k, e in due.items():
        if e['home'] not in state or e['away'] not in state:
            continue
        day = pd.Timestamp(e['date'])
        rest = {}
        for t in (e['home'], e['away']):
            before = [state[t]['last']] + [pd.Timestamp(x['date']) for x in evs.values() if t in (x['home'], x['away']) and x['date'] < e['date']]
            rest[t] = (day - max(before)).days
        x = N.team_vector(state[e['home']], day, rest[e['home']]) + N.team_vector(state[e['away']], day, rest[e['away']])
        out[k] = N.predict(m, x)['home_win']
    return out, p.date.max().strftime('%Y-%m-%d')


def validate(d, old=None):
    """The ledger only grows: refuse a run that drops a look, edits one, or changes a filled-in price or result."""
    if d.get('schema_version') != 1 or not isinstance(d.get('ledger'), list):
        raise ValueError('Missing NBA opening-price ledger')
    new = {e['id']: e for e in d['ledger']}
    if len(new) != len(d['ledger']):
        raise ValueError('A game was looked at twice')
    for o in (old or {}).get('ledger', []):
        n = new.get(o['id'])
        if n is None:
            raise ValueError(f"Look removed: {o['id']}")
        if any(n.get(f) != o.get(f) for f in FIXED):
            raise ValueError(f"Look edited: {o['id']}")
        if any(o.get(f) is not None and n.get(f) != o[f] for f in ('later_price', 'gain', 'payout')) or (o['result'] not in (None, 'pending') and n['result'] != o['result']):
            raise ValueError(f"Later price or result changed: {o['id']}")
    s = d['summary']
    return {'games': s['games'], 'picks': s['picks'], 'priced': s['priced'], 'errors': len(d.get('errors', []))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='keep the ledger as it is (Kalshi prices are live data)')
    a = ap.parse_args()
    path = ROOT / OUT
    d = json.loads(path.read_text()) if path.exists() else {}
    ledger, errors, at = d.get('ledger', []), [], now_utc()
    if not a.offline:
        import nba_picks as N
        known = set(N.TEAM_NAMES)
        evs = events(kalshi.fetch_series(SERIES), lambda t: N.split_event(t, known))
        errors = update(ledger, evs, lambda t: kalshi._get(f'/markets/{t}', {})['market'],
                        lambda t, s, e: kalshi._get(f'/series/{SERIES}/markets/{t}/candlesticks', dict(start_ts=int(s.timestamp()), end_ts=int(e.timestamp()), period_interval=60)).get('candlesticks'), at)
        due = ready(evs, ledger, at)
        if due:  # the model is only fitted when a new game has opened
            home, through = chances(due, evs)
            ledger += [look(k, due[k], home[k], N.TEAM_NAMES, at, through) for k in sorted(home)]
    out = dict(schema_version=1, generated_at=iso(at), frozen=FREEZE, summary=summary(ledger), ledger=ledger, errors=errors,
               rule=dict(min_hours=MIN_LEAD.total_seconds() / 3600, max_gap=MAX_GAP, min_edge=MIN_EDGE, later_hours=LATER.total_seconds() / 3600, judge_after=JUDGE_AFTER))
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, indent=1, allow_nan=False))
    tmp.replace(path)
    s = out['summary']
    print(f"NBA opening prices: {s['games']} games looked at, {s['picks']} paper picks, {s['priced']} with a later price.")


if __name__ == '__main__':
    main()
