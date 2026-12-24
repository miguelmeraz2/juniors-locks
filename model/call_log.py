"""v0.21.38 Call log: every Best Pick, Lean and Pass the site made, saved before the game starts.

The site makes one call per game (recommend.py writes recommendations_results.json). On every refresh this
saves the first call on each game and prop, and each later change of call or bet, with Kalshi's price and
the time. Then it grades the calls from Kalshi's own settlement.

Rules:
 - A call is saved only while the game has not started, from a file made before the start.
 - Saved calls are never edited or removed; validate() refuses a file that lost or changed one.
 - One call per game counts, at the price when it was first made: the first Best Pick if there was one,
   otherwise the first Lean, otherwise the first Pass that names a bet. Which one counts is settled by
   the order of the calls and is frozen at the start, so it never depends on the result.
 - Nothing is filled in afterwards. A game the site never called before its start is not here.
 - A Pass is not a bet. It is graded only to show whether passing was right.

Forecasts: for every NFL, NBA and college football game it also keeps our own win chance and Kalshi's,
as they stood about 72, 24, 6 and 1 hours before the start (the last refresh before each mark), so we can
see how early our forecast is any good. Marks a refresh missed stay empty.

Reads recommendations_results.json, game_results.json and its own earlier output. Writes call_log_results.json.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import tracker as T

ROOT = Path(__file__).resolve().parent
OUT = 'call_log_results.json'
CALLS = ('best', 'lean', 'pass')      # strongest first
MARKS = (72, 24, 6, 1)           # hours before the start
BET = ('ticker', 'side', 'label', 'kind', 'url', 'ask', 'fee', 'cost', 'model_prob', 'market_prob', 'own_prob')


def rows(d: dict | None) -> list[dict]:
    """Every call in the recommendations file on a game that has not started."""
    out = []
    for group, kind in ((d or {}).get('games'), 'game'), ((d or {}).get('props'), 'prop'):
        for g in group or []:
            p = g.get('pick') or {}
            start = T.parse_time(g.get('start') or p.get('starts'))
            if g.get('call') not in CALLS or g.get('started') or start is None:
                continue
            key = g.get('key') if kind == 'game' else f"{p.get('ticker')}:{p.get('side')}" if p.get('ticker') else None
            if not key:
                continue
            bet = next(iter(T.recommended(dict(games=[g]), calls=CALLS)), None)
            game = f"{g['away']} @ {g['home']}" if g.get('away') and g.get('home') else g.get('game')
            out.append(dict(key=key, type=kind, sport=g['sport'], date=g.get('date') or T.site_date(start), start=T.iso(start), game=game,
                            call=g['call'], reason=g.get('reason'), bet=bet and {k: bet.get(k) for k in BET}))
    return out


def counting(calls: list[dict]) -> dict:
    """The one call that counts: the first of the strongest kind that names a bet."""
    for kind in CALLS:
        for c in calls:
            if c['call'] == kind and c.get('bet'):
                return c
    return calls[0]


def add(log: list[dict], new: list[dict], made_at: str, at: datetime) -> int:
    """Save first calls and changes. Returns how many calls were saved."""
    have = {e['key']: e for e in log}
    saved, made = 0, T.parse_time(made_at)
    for n in new:
        start = T.parse_time(n['start'])
        if made is None or max(made, at) >= start:
            continue
        e = have.get(n['key'])
        if e is None:
            e = {k: n[k] for k in ('key', 'type', 'sport', 'date', 'start', 'game')} | dict(calls=[])
            log.append(e)
            have[n['key']] = e
        elif T.parse_time(e['start']) <= at:
            continue            # the start we saved has passed: frozen
        e['start'], e['date'] = n['start'], n['date']     # a game can be moved before it starts
        last = e['calls'][-1] if e['calls'] else None
        same = lambda b: b and (b['ticker'], b['side'])
        if last and last['call'] == n['call'] and same(last['bet']) == same(n['bet']):
            continue
        e['calls'].append(dict(at=T.iso(at), call=n['call'], reason=n['reason'], bet=n['bet']))
        saved += 1
        c = counting(e['calls'])
        old = e.get('counts') or {}
        if (c['at'], c['call']) != (old.get('at'), old.get('call')):
            # Which call counts can still change before the start. Its price is the one saved with it.
            e['counts'] = dict(at=c['at'], call=c['call'], **(c['bet'] or {}), category='call', starts=e['start'],
                               result=T.PENDING if c['bet'] else None, payout=None, settled_at=None)
        e['counts']['starts'] = e['start']
    return saved


def bets(log: list[dict], call: str | None = None) -> list[dict]:
    """The counting calls that name a bet, in the tracker's own row format."""
    return [dict(e['counts'], sport=e['sport'], date=e['date'], type=e['type'], stake_share=0.0) for e in log
            if e['counts'].get('ticker') and call in (None, e['counts']['call'])]


def mark_room(hours: int) -> float:
    """How far before the mark a refresh may be and still stand for it."""
    return 1 + hours / 8


def add_forecasts(saved: list[dict], games: list[dict], at: datetime) -> None:
    """Keep the newest pregame forecast for each mark that is still ahead. A mark that has passed is frozen."""
    have = {f['key']: f for f in saved}
    for g in games:
        start, made = T.parse_time(g.get('kickoff')), T.parse_time(g.get('snapshot_at'))
        ours, market = (g.get('model') or {}).get('home_win'), (g.get('market') or {}).get('kalshi_home_win')
        if g.get('final') or not start or not made or max(made, at) >= start or ours is None or market is None:
            continue
        before = (start - at).total_seconds() / 3600
        for h in MARKS:
            if h <= before <= h + mark_room(h):
                f = have.get(g['key'])
                if f and str(h) in f['marks'] and at >= T.parse_time(f['start']) - timedelta(hours=h):
                    continue        # the game was moved later after this mark had passed: keep what was saved
                if f is None:
                    f = have[g['key']] = dict(key=g['key'], sport=g['sport'], date=g['date'], marks={})
                    saved.append(f)
                f['start'] = T.iso(start)
                f['marks'][str(h)] = dict(at=T.iso(at), ours=ours, market=market, margin=(g['model']).get('home_margin'),
                                          spread_home=g['market'].get('spread_home'), version=g.get('model_version'))


def build(root: Path, old: dict | None, fetch=None, candles=None, at: datetime | None = None) -> dict:
    at = at or T.now_utc()
    log = json.loads(json.dumps((old or {}).get('log') or []))
    path = root / T.RECOMMENDATIONS
    d = json.loads(path.read_text()) if path.exists() else None
    saved = add(log, rows(d), (d or {}).get('generated_at'), at)
    forecasts = json.loads(json.dumps((old or {}).get('forecasts') or []))
    path = root / 'game_results.json'
    add_forecasts(forecasts, (json.loads(path.read_text()).get('games') or []) if path.exists() else [], at)
    live = [e['counts'] for e in log if e['counts'].get('ticker')]
    open_ = [c['ticker'] for c in live if c.get('close_price') is None and T.parse_time(c['starts']) > at]
    g = T.grade(live, fetch or T.throttled(T.kalshi_market), at, also=open_)
    T.closing_lines(live, g['markets'], candles or T.kalshi_candles, at)
    log.sort(key=lambda e: (e['date'], e['start'], e['key']))
    return dict(schema_version=1, generated_at=T.iso(at), since=min((c['at'] for e in log for c in e['calls']), default=None),
                saved=saved, log=log, forecasts=sorted(forecasts, key=lambda f: (f['date'], f['key'])), errors=g['errors'][:20])


def validate(d: dict, old: dict | None = None) -> None:
    if d.get('schema_version') != 1 or not isinstance(d.get('log'), list):
        raise ValueError('Bad call log')
    now = {e['key']: e for e in d['log']}
    if len(now) != len(d['log']):
        raise ValueError('Duplicate game in the call log')
    for e in d['log']:
        if not e['calls'] or any(T.parse_time(c['at']) >= T.parse_time(e['start']) for c in e['calls']):
            raise ValueError(f"Call saved after the start: {e['key']}")
    kept, made = {f['key']: f for f in d.get('forecasts') or []}, T.parse_time(d['generated_at'])
    for f in (old or {}).get('forecasts') or []:
        for h, m in f['marks'].items():
            passed = made >= T.parse_time(f['start']) - timedelta(hours=int(h))
            if h not in (kept.get(f['key']) or {'marks': {}})['marks'] or (passed and kept[f['key']]['marks'][h] != m):
                raise ValueError(f"Saved forecast lost or changed: {f['key']}; refusing to publish")
    for e in (old or {}).get('log') or []:
        n = now.get(e['key'])
        if n is None or n['calls'][:len(e['calls'])] != e['calls']:
            raise ValueError(f"Saved call lost or changed: {e['key']}; refusing to publish")
        a, b = e['counts'], n['counts']
        if a.get('result') not in (None, T.PENDING) and any(a.get(k) != b.get(k) for k in ('at', 'call', 'ticker', 'cost', 'result', 'payout')):
            raise ValueError(f"Graded call changed: {e['key']}; refusing to publish")
        if a.get('close_price') is not None and (a['at'], a['close_price']) != (b['at'], b.get('close_price')):
            raise ValueError(f"Closing price changed: {e['key']}; refusing to publish")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--output', type=Path, default=ROOT / OUT)
    ap.add_argument('--offline', action='store_true', help='save new calls only; no Kalshi grading or prices')
    a = ap.parse_args()
    old = json.loads(a.output.read_text()) if a.output.exists() else None
    net = {}
    if a.offline:
        def no_net(*_):
            raise RuntimeError('offline')
        net = dict(fetch=no_net, candles=no_net)
    out = build(ROOT, old, **net)
    validate(out, old)
    tmp = a.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, indent=1, allow_nan=False))
    tmp.replace(a.output)
    print(f"Saved {a.output.name}: {len(out['log'])} games and props, {out['saved']} new calls.")


if __name__ == '__main__':
    main()
