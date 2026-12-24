"""v0.21.38: Kalshi's current moneyline, spread and total prices for NFL, NBA and college football games,
after Kalshi's fee, for the Kalshi prices panel and page (kalshi_prices.js).

The ESPN scoreboard supplies the schedule; every price comes from Kalshi. Nothing is estimated: a side that
nobody is selling has no price, and a market Kalshi hasn't listed is left out.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import kalshi
from game_results import fetch_json

OUTPUT = 'kalshi_prices_results.json'
ET = ZoneInfo('America/New_York')
DAYS_AHEAD = 7
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/{route}/scoreboard?dates={day}&limit=300{extra}'
KINDS = ('moneyline', 'spread', 'total')
# sport -> ESPN route, extra query, Kalshi series in KINDS order
SPORTS = {
    'NFL': ('football/nfl', '', ('KXNFLGAME', 'KXNFLSPREAD', 'KXNFLTOTAL')),
    'NBA': ('basketball/nba', '', ('KXNBAGAME', 'KXNBASPREAD', 'KXNBATOTAL')),
    'NCAAF': ('football/college-football', '&groups=80', ('KXNCAAFGAME', 'KXNCAAFSPREAD', 'KXNCAAFTOTAL')),
}
LINE_RANGE = (0.10, 0.90)   # a spread or total line is kept when either side's ask is in this range
# Kalshi team codes that differ from ESPN's abbreviation.
CODE = {
    'NFL': {'LA': 'LAR', 'JAC': 'JAX', 'WAS': 'WSH', 'LVR': 'LV', 'ARZ': 'ARI'},
    'NBA': {'GSW': 'GS', 'NYK': 'NY', 'NOP': 'NO', 'SAS': 'SA', 'UTA': 'UTAH', 'WAS': 'WSH', 'BK': 'BKN', 'PHO': 'PHX'},
    'NCAAF': {},
}


def utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='seconds')


def when(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def norm(s) -> str:
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return re.sub(r'[^a-z0-9]', '', ''.join(c for c in s if not unicodedata.combining(c)))


def et_day(start: str) -> str:
    return when(start).astimezone(ET).date().isoformat()


def american(cost: float) -> int | None:
    """American odds for paying `cost` to win back $1."""
    if not 0 < cost < 1:
        return None
    return -round(100 * cost / (1 - cost)) if cost > 0.5 else round(100 * (1 - cost) / cost)


def parse_schedule(payload: dict, sport: str, now: datetime) -> list[dict]:
    games = []
    for e in payload['events']:
        comp = (e.get('competitions') or [{}])[0]
        side = {c.get('homeAway'): c.get('team') or {} for c in comp.get('competitors') or []}
        start = when(e.get('date'))
        state = ((e.get('status') or {}).get('type') or {}).get('state')
        if not side.get('away') or not side.get('home') or not start or start <= now or state != 'pre':
            continue
        away, home = (dict(name=t.get('displayName'), abbr=t.get('abbreviation'), location=t.get('location'))
                      for t in (side['away'], side['home']))
        games.append(dict(id=str(e['id']), sport=sport, start=iso(start), away=away, home=home, markets={}))
    return games


def team_side(g: dict, code: str, label: str) -> str | None:
    """'away' or 'home' for a Kalshi team code or place name; None when it fits neither or both."""
    want, name = CODE[g['sport']].get(code, code), norm(label)
    hits = [s for s in ('away', 'home')
            if want == g[s]['abbr'] or (name and name in (norm(g[s]['location']), norm(g[s]['name'])))]
    return hits[0] if len(hits) == 1 else None


def price(ask: float | None, size: float | None, multiplier: float) -> dict | None:
    """What one side costs now, with Kalshi's taker fee. None when nobody is selling it."""
    if ask is None or not 0 < ask < 1:
        return None
    fee = kalshi.fee_per_contract(ask, multiplier=multiplier)
    odds = american(ask + fee)
    if odds is None:
        return None
    out = dict(ask=round(ask, 4), fee=round(fee, 4), odds=odds, odds_before_fee=american(ask))
    if size is not None and size < kalshi.FEE_ORDER_SIZE:
        out['thin'] = True      # fewer contracts at this price than the order the fee is worked out for
    return out


def both_sides(m: dict, multiplier: float) -> tuple[dict | None, dict | None]:
    f = kalshi._f
    # Buying NO at the ask takes the resting YES bid, so its size is the YES bid's size.
    return (price(f(m.get('yes_ask_dollars')), f(m.get('yes_ask_size_fp')), multiplier),
            price(f(m.get('no_ask_dollars')), f(m.get('yes_bid_size_fp')), multiplier))


def game_key(m: dict) -> str:
    return m['event_ticker'].split('-', 1)[1]


def team_code(m: dict) -> str:
    return re.sub(r'\d+$', '', m['ticker'][len(m['event_ticker']) + 1:])


def match_games(games: list[dict], raw: dict[str, list]) -> tuple[dict, list[str]]:
    """{Kalshi game: (our game, {code: side})}. Both teams and the date must fit exactly one game."""
    teams: dict[str, dict] = {}
    for kind in ('moneyline', 'spread'):
        for m in raw.get(kind, []):
            label = re.split(r'\s+wins\b', m.get('yes_sub_title') or '')[0].strip()
            teams.setdefault(game_key(m), {})[team_code(m)] = label
    out, unmatched = {}, []
    last = max((et_day(g['start']) for g in games), default='')
    for k, codes in teams.items():
        ev = kalshi.parse_event('KXX-' + k)
        if not ev or len(codes) != 2:
            continue
        found = []
        for g in games:
            if et_day(g['start']) == ev['date']:
                sides = {c: team_side(g, c, label) for c, label in codes.items()}
                if set(sides.values()) == {'away', 'home'}:
                    found.append((g, sides))
        if len(found) == 1:
            out[k] = found[0]
        elif ev['date'] <= last:
            unmatched.append(k)
    return out, unmatched


def attach(games: list[dict], raw: dict[str, list], mult: dict[str, float], at: dict[str, str]) -> list[str]:
    """Put Kalshi's prices on the games. Returns Kalshi games that fit none of ours."""
    match, unmatched = match_games(games, raw)
    for kind, markets in raw.items():
        for m in markets:
            hit = match.get(game_key(m))
            if not hit or m.get('status') not in ('active', 'open'):
                continue
            g, side_of = hit
            yes, no = both_sides(m, mult[kind])
            strike = kalshi._f(m.get('floor_strike'))
            if kind == 'moneyline':
                row = {side_of[team_code(m)]: yes}
            elif strike is None or not any(p and LINE_RANGE[0] <= p['ask'] <= LINE_RANGE[1] for p in (yes, no)):
                continue
            elif kind == 'spread':
                side = side_of[team_code(m)]
                other = 'home' if side == 'away' else 'away'
                row = {'line': -strike if side == 'home' else strike, side: yes, other: no}    # the home team's line
            else:
                row = dict(line=strike, over=yes, under=no)
            box = g['markets'].setdefault(kind, dict(
                source='Kalshi', retrieved_at=at[kind], rows=[],
                url=kalshi.market_url(dict(series=m['event_ticker'].split('-')[0], event=m['event_ticker']))))
            if kind == 'moneyline' and box['rows']:
                box['rows'][0].update(row)
            else:
                box['rows'].append(row)
    for g in games:
        for kind in ('spread', 'total'):
            if kind in g['markets']:
                g['markets'][kind]['rows'].sort(key=lambda r: r['line'])
    return unmatched


def build() -> dict:
    now, games, errors, unmatched, answered = utc(), [], [], [], 0
    first = now.astimezone(ET).date()
    for sport, (route, extra, series) in SPORTS.items():
        mine = {}
        for i in range(DAYS_AHEAD + 1):
            day = (first + timedelta(days=i)).strftime('%Y%m%d')
            try:
                for g in parse_schedule(fetch_json(ESPN.format(route=route, day=day, extra=extra)), sport, now):
                    mine[g['id']] = g
            except Exception as e:
                errors.append(f'{sport} schedule {day}: {type(e).__name__}')
        mine = list(mine.values())
        games += mine
        if not mine:
            continue
        raw, mult, at = {}, {}, {}
        for kind, s in zip(KINDS, series):
            try:
                info = kalshi._get(f'/series/{s}', {}).get('series') or {}
                raw[kind] = kalshi.fetch_series(s)
                mult[kind], at[kind] = float(info.get('fee_multiplier') or 1), iso(utc())
                answered += 1
            except Exception as e:
                errors.append(f'Kalshi {s}: {type(e).__name__}')
        unmatched += [f'{sport} {k}' for k in attach(mine, raw, mult, at)]
    if games and not answered:
        raise SystemExit('Kalshi could not be read; keeping the last file')
    if not games and errors:
        raise SystemExit('The schedule could not be read; keeping the last file')
    games.sort(key=lambda g: (g['start'], g['id']))
    return dict(schema_version=1, generated_at=iso(utc()), fee_order_size=kalshi.FEE_ORDER_SIZE,
                games=games, errors=errors, unmatched=unmatched)


def validate(d: dict) -> dict:
    if d.get('schema_version') != 1 or not when(d.get('generated_at')) or not isinstance(d.get('games'), list):
        raise ValueError('Missing Kalshi price metadata')
    prices = 0
    for g in d['games']:
        for kind, box in g['markets'].items():
            if kind not in KINDS or box.get('source') != 'Kalshi' or not when(box.get('retrieved_at')):
                raise ValueError(f"{g['id']}: price without a source or time")
            for row in box['rows']:
                for side in ('away', 'home', 'over', 'under'):
                    p = row.get(side)
                    if p is None:
                        continue
                    if not 0 < p['ask'] < 1 or p['fee'] < 0 or abs(p['odds']) < 100:
                        raise ValueError(f"{g['id']}: bad {kind} price")
                    prices += 1
    return dict(games=len(d['games']), with_prices=sum(bool(g['markets']) for g in d['games']), prices=prices,
                errors=len(d['errors']), unmatched=len(d['unmatched']))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--output', default=str(Path(__file__).with_name(OUTPUT)))
    a = ap.parse_args()
    if a.offline:
        raise SystemExit('Current prices need a connection; keeping the last file')
    d = build()
    print(json.dumps(validate(d)))
    for e in d['errors'] + d['unmatched']:
        print('note:', e)
    Path(a.output).write_text(json.dumps(d, separators=(',', ':'), allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
