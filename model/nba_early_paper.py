"""v0.21.42 NBA player bets 8 hours before tip-off, on paper: our chance against Kalshi's price. No money placed.

Why: on past games the player model (nba_next_forecast.py) lost to Kalshi's last price before tip-off, but bets
8 hours early made a small profit in both seasons. That can still be luck, so this follows it on new games.
Rules were fixed on Dec 24, 2026, before any game here was played (docs/NBA_EARLY_PAPER.md):
  - One look per game: the first refresh 8 to 6 hours before tip-off with both teams on the NBA's official
    injury report. After that look the game is not looked at again.
  - One line per player and stat: the one nearest his recent average, with a bid and ask 10c apart or less.
  - Paper pick: the side where our chance beats Kalshi's ask plus fee by 3c or more.
  - Every pick is graded at what Kalshi pays, including players who end up not playing.
  - Judged once, on the first 600 games: it passes only if the return after fees is above zero and so is the
    low end of its 95% range (resampled by game).
The ledger only grows. A look is never edited or removed; the tip-off price and the payout are filled in once.
Do not change FREEZE or the numbers below. A new idea gets its own file and start date.
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import kalshi

ROOT = Path(__file__).resolve().parent
OUT, PROJECTIONS = 'nba_early_results.json', 'nba_next_results.json'
SERIES = {'KXNBAPTS': 'pts', 'KXNBAREB': 'reb', 'KXNBAAST': 'ast', 'KXNBA3PT': 'fg3m', 'KXNBAPRA': 'pra'}
FREEZE = '2026-12-24T20:00:00+00:00'
FIRST_LOOK, LAST_LOOK = timedelta(hours=8), timedelta(hours=6)
FRESH = timedelta(minutes=45)       # the projections must be at most this old
MAX_GAP = 0.10
MIN_EDGE = 0.03
JUDGE_GAMES = 600
GIVE_UP = timedelta(days=5)         # stop asking Kalshi for a tip-off price it does not have
BATCH = 50
COLUMNS = ('ticker', 'player', 'team', 'stat', 'side', 'line', 'cost', 'chance', 'offered', 'later', 'payout')
C = {k: i for i, k in enumerate(COLUMNS)}
FIXED = len(COLUMNS) - 2            # the last two are filled in later, once


def iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec='seconds')


def when(s):
    return datetime.fromisoformat(str(s).replace('Z', '+00:00'))


def r4(x):
    return None if x is None else round(float(x), 4)


def due(proj: dict, ledger: list[dict], at: datetime) -> list[dict]:
    """Games to look at now."""
    if not proj or at - when(proj['generated_at']) > FRESH:
        return []
    seen = {e['id'] for e in ledger}
    return [g for g in proj['games'] if g['id'] not in seen and LAST_LOOK <= when(g['starts']) - at <= FIRST_LOOK
            and len(g['first_for']) == 2 and all(s == 'NBA' for s in g['injuries'].values())]


def market_rows(series: str, markets: list[dict]) -> list[dict]:
    import nba_picks as N
    out = []
    for m in markets:
        r = N.normalise(series, 'prop', m)
        pair = r and N.split_event(r['event_teams'], set(N.TEAM_NAMES))
        if pair and r['strike'] is not None and m.get('status') in ('active', 'open'):
            out.append(dict(r, stat=SERIES[series], pair=pair, sizes=(kalshi._f(m.get('yes_ask_size_fp')), kalshi._f(m.get('yes_bid_size_fp')))))
    return out


def look(g: dict, players: list[dict], markets: list[dict], at: datetime, report: str | None) -> dict:
    """The one look at a game."""
    from nba_next_features import name_key
    from nba_next_forecast import chance
    lines = {}
    for m in markets:
        b, a = m['yes_bid'], m['yes_ask']
        if m['date'] == g['date'] and m['pair'] == (g['away'], g['home']) and b and a and 0 < b < a < 1 and a - b <= MAX_GAP + 1e-9:
            lines.setdefault((name_key(m['player']), m['stat']), []).append(m)
    picks, looked = [], 0
    for p in players:
        if p['game'] != g['id'] or p['out']:
            continue
        for stat in SERIES.values():
            ms = lines.get((name_key(p['name']), stat))
            if not ms:
                continue
            m = min(ms, key=lambda m: (abs(m['strike'] - p['recent'][stat] + .3), m['strike']))
            looked += 1
            yes = chance(*p['stats'][stat], m['strike'])
            best = None
            for side, c, price, size in (('yes', yes, m['yes_ask'], m['sizes'][0]), ('no', 1 - yes, 1 - m['yes_bid'], m['sizes'][1])):
                cost = price + kalshi.fee_per_contract(price)
                if c - cost >= MIN_EDGE and (best is None or c - cost > best[1] - best[0]):
                    best = (cost, c, side, size)
            if best:
                picks.append([m['ticker'], p['name'], p['team'], stat, best[2], m['strike'], r4(best[0]), r4(best[1]), best[3], None, None])
    return dict(id=g['id'], game=f"{g['away']} @ {g['home']}", date=g['date'], starts=g['starts'], looked_at=iso(at), report=report,
                lines=looked, picks=picks)


def batches(xs):
    return [xs[i:i + BATCH] for i in range(0, len(xs), BATCH)]


def last_mid(candles: list[dict], cut: float) -> float | None:
    """Middle of the last two-sided quote (10c or less) at or before cut."""
    best = None
    for c in sorted(candles or [], key=lambda c: c.get('end_period_ts', 0)):
        if c.get('end_period_ts', 0) > cut:
            break
        b, a = (kalshi._f((c.get(k) or {}).get('close_dollars')) for k in ('yes_bid', 'yes_ask'))
        if b is not None and a is not None and 0 < b < a < 1 and a - b <= MAX_GAP + 1e-9:
            best = (a + b) / 2
    return best


def update(ledger: list[dict], fetch, candles, at: datetime) -> list[str]:
    """Fill in tip-off prices and payouts, once each."""
    errors = []
    for e in ledger:
        start = when(e['starts'])
        if at < start or not e['picks']:
            continue
        try:
            need = [p for p in e['picks'] if p[C['later']] is None]
            if need and not e.get('later_done'):
                for b in batches(need):
                    got = candles([p[0] for p in b], start - timedelta(hours=8), start)
                    for p in b:
                        v = last_mid(got.get(p[0]), start.timestamp())
                        if v is not None:
                            p[C['later']] = r4(v if p[C['side']] == 'yes' else 1 - v)
                if at - start > GIVE_UP or all(p[C['later']] is not None for p in e['picks']):
                    e['later_done'] = True
            need = [p for p in e['picks'] if p[C['payout']] is None]
            for b in batches(need) if at - start > timedelta(hours=2) else []:
                got = fetch([p[0] for p in b])
                for p in b:
                    m = got.get(p[0]) or {}
                    v = kalshi._f(m.get('settlement_value_dollars'))
                    if m.get('status') in ('finalized', 'settled') and v is not None:
                        p[C['payout']] = r4(v if p[C['side']] == 'yes' else 1 - v)
        except Exception as x:  # Kalshi is busy: try again next refresh
            errors.append(f"{e['game']} {e['date']}: {x}"[:200])
    return errors


def ranged(groups: list[tuple[float, float]], n=2000):
    """(ratio, low, high) of sum(a)/sum(b), resampling whole games."""
    if sum(b for _, b in groups) <= 0:
        return None, None, None
    est = sum(a for a, _ in groups) / sum(b for _, b in groups)
    if len(groups) < 10:
        return est, None, None
    rng, xs = random.Random(0), []
    for _ in range(n):
        s = rng.choices(groups, k=len(groups))
        xs.append(sum(a for a, _ in s) / max(sum(b for _, b in s), 1e-9))
    xs.sort()
    return est, xs[int(.025 * n)], xs[int(.975 * n) - 1]


def returns(games: list[dict]):
    done = [[p for p in e['picks'] if p[C['payout']] is not None] for e in games]
    return ranged([(sum(p[C['payout']] - p[C['cost']] for p in ps), sum(p[C['cost']] for p in ps)) for ps in done if ps])


def summary(ledger: list[dict]) -> dict:
    picks = [p for e in ledger for p in e['picks']]
    paid = [p for p in picks if p[C['payout']] is not None]
    ret = returns(ledger)
    moves = [[p for p in e['picks'] if p[C['later']] is not None] for e in ledger]
    gain = ranged([(sum(p[C['later']] - p[C['cost']] for p in ps), len(ps)) for ps in moves if ps])
    order = sorted(ledger, key=lambda e: (e['starts'], e['id']))[:JUDGE_GAMES]
    judged = None
    if len(order) == JUDGE_GAMES and all(p[C['payout']] is not None for e in order for p in e['picks']):
        judged = 'passed' if returns(order)[1] > 0 else 'failed'
    return dict(games=len(ledger), judge_games=JUDGE_GAMES, picks=len(picks), graded=len(paid),
                won=sum(p[C['payout']] == 1 for p in paid), lost=sum(p[C['payout']] == 0 for p in paid),
                void=sum(0 < p[C['payout']] < 1 for p in paid), ret=r4(ret[0]), ret_low=r4(ret[1]), ret_high=r4(ret[2]),
                gain=r4(gain[0]), gain_low=r4(gain[1]), gain_high=r4(gain[2]), verdict=judged)


def validate(d: dict, old: dict | None = None) -> dict:
    """The ledger only grows: refuse a run that drops a look, edits one, or changes a filled-in price or payout."""
    if d.get('schema_version') != 1 or d.get('columns') != list(COLUMNS) or not isinstance(d.get('ledger'), list):
        raise ValueError('Missing NBA 8-hour ledger')
    new = {e['id']: e for e in d['ledger']}
    if len(new) != len(d['ledger']):
        raise ValueError('A game was looked at twice')
    for o in (old or {}).get('ledger', []):
        n = new.get(o['id'])
        if n is None:
            raise ValueError(f"Look removed: {o['id']}")
        if any(n[k] != o[k] for k in ('game', 'date', 'starts', 'looked_at', 'lines')) or [p[:FIXED] for p in n['picks']] != [p[:FIXED] for p in o['picks']]:
            raise ValueError(f"Look edited: {o['id']}")
        if any(b is not None and a != b for x, y in zip(n['picks'], o['picks']) for a, b in zip(x[FIXED:], y[FIXED:])):
            raise ValueError(f"Price or payout changed: {o['id']}")
    s = d['summary']
    return dict(games=s['games'], picks=s['picks'], graded=s['graded'], errors=len(d.get('errors', [])))


def kalshi_markets(tickers):
    return {m['ticker']: m for m in kalshi._get('/markets', dict(tickers=','.join(tickers), limit=1000)).get('markets', [])}


def kalshi_candles(tickers, start, end):
    d = kalshi._get('/markets/candlesticks', dict(market_tickers=','.join(tickers), start_ts=int(start.timestamp()), end_ts=int(end.timestamp()), period_interval=60))
    return {m['market_ticker']: m.get('candlesticks') for m in d.get('markets', [])}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='keep the ledger as it is (Kalshi prices are live data)')
    a = ap.parse_args()
    path, proj = ROOT / OUT, ROOT / PROJECTIONS
    d = json.loads(path.read_text()) if path.exists() else {}
    ledger, errors, at = d.get('ledger', []), [], datetime.now(timezone.utc)
    if not a.offline:
        errors = update(ledger, kalshi_markets, kalshi_candles, at)
        p = json.loads(proj.read_text()) if proj.exists() else None
        games = due(p, ledger, at)
        if games:
            markets = [r for s in SERIES for r in market_rows(s, kalshi.fetch_series(s))]
            for g in games:
                e = look(g, p['players'], markets, at, p['injury_report'])
                if e['lines']:      # no prices up yet: try again next refresh
                    ledger.append(e)
    out = dict(schema_version=1, generated_at=iso(at), frozen=FREEZE, columns=list(COLUMNS), summary=summary(ledger), ledger=ledger, errors=errors,
               rule=dict(first_hours=FIRST_LOOK.total_seconds() / 3600, last_hours=LAST_LOOK.total_seconds() / 3600, max_gap=MAX_GAP, min_edge=MIN_EDGE))
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, separators=(',', ':'), allow_nan=False))
    tmp.replace(path)
    s = out['summary']
    print(f"NBA 8-hour paper test: {s['games']} games, {s['picks']} paper picks, {s['graded']} graded.")


if __name__ == '__main__':
    main()
