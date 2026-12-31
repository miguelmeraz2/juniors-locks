"""Kalshi public market data (read-only, no account or key needed).

Reads open markets for the sports series the site models and normalises them
into one row per binary contract. Prices are dollars per $1 contract.
Fees follow Kalshi's published taker formula:
    fee = round_up(0.07 * C * P * (1 - P))   (multiplier 1 for these series)
We report the per-contract fee for a 10-contract order, rounded up to the cent
for the whole order, so the cost shown is what a small order actually pays.
"""
from __future__ import annotations

import json
import math
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = 'https://api.elections.kalshi.com/trade-api/v2'
UA = 'juniors-locks-local/1.0'
TAKER_RATE = 0.07
FEE_ORDER_SIZE = 10

# series -> (sport, kind, stat)
SERIES = {
    'KXNFLGAME': ('nfl', 'moneyline', None),
    'KXNFLSPREAD': ('nfl', 'spread', None),
    'KXNFLTOTAL': ('nfl', 'total', None),
    'KXNFLPASSYDS': ('nfl', 'prop', 'passing_yards'),
    'KXNFLRSHYDS': ('nfl', 'prop', 'rushing_yards'),
    'KXNFLRECYDS': ('nfl', 'prop', 'receiving_yards'),
    'KXNFLREC': ('nfl', 'prop', 'receptions'),
    'KXCODGAME': ('cdl', 'moneyline', None),
}

# Kalshi team codes that differ from nflverse codes.
NFL_CODE = {'LAR': 'LA', 'JAC': 'JAX', 'WSH': 'WAS', 'LVR': 'LV', 'OAK': 'LV'}


def fee_per_contract(price: float, contracts: int = FEE_ORDER_SIZE, multiplier: float = 1.0) -> float:
    """Kalshi taker fee per contract for an order of `contracts` at `price`."""
    if price is None or not 0 < price < 1:
        return 0.0
    total = math.ceil(round(multiplier * TAKER_RATE * contracts * price * (1 - price) * 100, 6)) / 100
    return total / contracts


def against_pick(leg: dict, *ours) -> bool:
    """v0.21.39: True when a winner or spread leg backs the team we don't pick (ours: our team's code or names)."""
    if not any(ours) or leg.get('kind') not in ('moneyline', 'spread') or not leg.get('team'):
        return False
    return (leg['team'] in ours) != (leg.get('side') == 'yes')


def favourite(win: dict | None) -> str | None:
    """The team Kalshi has more likely to win ({team: chance}), or None when it is even or unknown."""
    team, p = max((win or {}).items(), key=lambda kv: kv[1], default=(None, 0))
    return team if p > 0.5 else None


def quotes(markets: list[dict]) -> dict:
    """v0.21.32: one game's winner prices and spread ladder, for choosing the main pick (game_results.py).
    {winner: {team: quote}, spreads: [quote with team and strike]}. Only markets with a bid and an ask."""
    def quote(m):
        return dict(ticker=m['ticker'], url=m.get('url'), ask=m['yes_ask'], bid=m['yes_bid'], fee=round(fee_per_contract(m['yes_ask']), 4))
    two_sided = [m for m in markets if m.get('team') and m.get('yes_bid') is not None and m.get('yes_ask') is not None]
    return dict(winner={m['team']: quote(m) for m in two_sided if m['kind'] == 'moneyline'},
                spreads=[dict(quote(m), team=m['team'], strike=m['strike']) for m in two_sided
                         if m['kind'] == 'spread' and m.get('strike') is not None and 0.2 <= m['yes_ask'] <= 0.8])


def _get(path: str, params: dict, retries: int = 3) -> dict:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # network or 429; back off and retry
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f'Kalshi request failed: {url}: {last}')


def fetch_series(series: str) -> list[dict]:
    out, cursor = [], None
    while True:
        params = {'series_ticker': series, 'status': 'open', 'limit': 1000}
        if cursor:
            params['cursor'] = cursor
        d = _get('/markets', params)
        out.extend(d.get('markets') or [])
        cursor = d.get('cursor')
        if not cursor:
            return out
        time.sleep(0.25)


def _f(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


EVENT_RE = re.compile(r'^(KX[A-Z0-9]+)-(\d{2})([A-Z]{3})(\d{2})(\d{4})?([A-Z]+)$')
MONTHS = {m: i for i, m in enumerate(['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'], 1)}


def parse_event(event_ticker: str) -> dict | None:
    m = EVENT_RE.match(event_ticker)
    if not m:
        return None
    yy, mon, dd, hhmm, teams = m.group(2), m.group(3), m.group(4), m.group(5), m.group(6)
    return dict(date=f'20{yy}-{MONTHS[mon]:02d}-{dd}', teams=teams, time=hhmm)


def normalise(series: str, m: dict) -> dict | None:
    sport, kind, stat = SERIES[series]
    ev = parse_event(m.get('event_ticker', ''))
    if not ev:
        return None
    row = dict(
        ticker=m['ticker'], event=m['event_ticker'], series=series, sport=sport, kind=kind, stat=stat,
        title=m.get('title'), yes_label=m.get('yes_sub_title'), rules=m.get('rules_primary'),
        date=ev['date'], event_teams=ev['teams'], strike=_f(m.get('floor_strike')),
        yes_bid=_f(m.get('yes_bid_dollars')), yes_ask=_f(m.get('yes_ask_dollars')),
        no_bid=_f(m.get('no_bid_dollars')), no_ask=_f(m.get('no_ask_dollars')),
        last=_f(m.get('last_price_dollars')), volume=_f(m.get('volume_fp')),
        open_interest=_f(m.get('open_interest_fp')), occurs=m.get('occurrence_datetime') or m.get('expected_expiration_time'),
        close_time=m.get('close_time'), status=m.get('status'),
    )
    suffix = m['ticker'][len(m['event_ticker']) + 1:]
    if kind in ('moneyline', 'spread'):
        team = re.match(r'^([A-Z]+?)(\d+)?$', suffix)
        code = team.group(1) if team else suffix
        row['team'] = NFL_CODE.get(code, code) if sport == 'nfl' else code
    if kind == 'prop':
        # e.g. TENNSINGLETON32-30 -> team TEN, player name from title.
        pm = re.match(r'^([A-Z]{2,3}?)([A-Z]+?)(\d+)-(\d+)$', suffix)
        title = m.get('title') or ''
        row['player'] = title.split(':')[0].strip()
        row['player_key'] = suffix.rsplit('-', 1)[0]
        tcode = None
        for code in sorted(_teams_in(ev['teams']), key=len, reverse=True):
            if suffix.startswith(code):
                tcode = code
                break
        row['team'] = NFL_CODE.get(tcode, tcode) if tcode else (pm.group(1) if pm else None)
        row['_suffix'] = suffix
    return row


def _teams_in(code: str) -> list[str]:
    """All plausible 2-3 letter splits of an event's concatenated team codes."""
    out = []
    for i in (2, 3, 4):
        if 2 <= i <= len(code) - 2:
            a, b = code[:i], code[i:]
            if 2 <= len(b) <= 4:
                out += [a, b]
    return out


def market_url(r: dict) -> str:
    """Kalshi's public event page. The middle path segment is a display slug that
    Kalshi ignores; series and event tickers identify the page."""
    return f"https://kalshi.com/markets/{r['series'].lower()}/event/{r['event'].lower()}"


def split_teams(code: str, known: set[str]) -> tuple[str, str] | None:
    """Split 'TENDET' into ('TEN','DET') using a set of known Kalshi codes."""
    for i in range(2, len(code) - 1):
        a, b = code[:i], code[i:]
        if a in known and b in known:
            return a, b
    return None


def snapshot(series: list[str] | None = None) -> dict:
    series = series or list(SERIES)
    rows, errors, mults = [], [], {}
    for s in series:
        try:
            info = _get(f'/series/{s}', {}).get('series') or {}
            mults[s] = float(info.get('fee_multiplier') or 1)
            for m in fetch_series(s):
                r = normalise(s, m)
                if r:
                    r['fee_multiplier'] = mults[s]
                    r['url'] = market_url(r)
                    rows.append(r)
        except Exception as e:
            errors.append(dict(series=s, error=str(e)))
    # Assign prop teams using the real team codes seen in game markets.
    known = {}
    for r in rows:
        if r['kind'] == 'moneyline':
            raw = r['ticker'][len(r['event']) + 1:]
            known.setdefault(r['sport'], set()).add(raw)
    for r in rows:
        r['home_away'] = None
        pair = split_teams(r['event_teams'], known.get(r['sport'], set()))
        if pair:
            r['away_code'], r['home_code'] = pair
            r['away'] = NFL_CODE.get(pair[0], pair[0]) if r['sport'] == 'nfl' else pair[0]
            r['home'] = NFL_CODE.get(pair[1], pair[1]) if r['sport'] == 'nfl' else pair[1]
        if r['kind'] == 'prop':
            suf = r.pop('_suffix', '')
            r['team'] = None
            if pair:
                for raw in sorted(pair, key=len, reverse=True):
                    if suf.startswith(raw) and not (len(raw) < 3 and any(suf.startswith(o) for o in pair if len(o) > len(raw))):
                        r['team'] = NFL_CODE.get(raw, raw) if r['sport'] == 'nfl' else raw
                        break
    return dict(retrieved_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), source=API,
                markets=rows, errors=errors, fee_multipliers=mults,
                fee_note=f'Taker fee = round_up(0.07 x contracts x P x (1-P)); shown per contract for a {FEE_ORDER_SIZE}-contract order.')


if __name__ == '__main__':
    import sys
    snap = snapshot()
    json.dump(snap, sys.stdout if len(sys.argv) < 2 else open(sys.argv[1], 'w'), indent=1)


def model_alone(leg: dict) -> float | None:
    """v0.21.13: the model's own chance for this leg's side, before any blend with Kalshi's price."""
    raw = leg.get('model_raw')
    if raw is None:
        why = leg.get('why') or {}
        raw = why.get('model_raw', why.get('player_model_prob'))
        if raw is not None and leg.get('side') == 'no':  # why.* is for the YES side
            raw = 1 - raw
    return None if raw is None else float(raw)


def model_leans(legs: list[dict], band: tuple[float, float], n: int = 4) -> list[dict]:
    """v0.21.13 fair-price view: up to n unflagged sides or totals priced inside band, one per game,
    where the model on its own likes the bet most relative to cost (ask + fee). These are the
    model's opinions, shown next to Kalshi's price; the season backtests found no proven edge."""
    pool = [lg for lg in legs if lg.get('kind') != 'prop' and not lg.get('flags') and lg.get('ask') is not None
            and band[0] <= lg['ask'] <= band[1] and model_alone(lg) is not None]
    pool.sort(key=lambda lg: -(model_alone(lg) - lg['cost']))
    out, seen = [], set()
    for lg in pool:
        if lg['game_key'] in seen:
            continue
        seen.add(lg['game_key'])
        out.append(dict(lg, model_alone=round(model_alone(lg), 4), lean=round(model_alone(lg) - lg['cost'], 4)))
        if len(out) == n:
            break
    return out


# v0.21.16: the pool of legs the Bet Builder (parlay_builder.js) chooses from.
# Evidence (model-tuning-2026-12-14): Kalshi's price beat every model on NFL, NBA and CFB
# props and game markets, so a leg's chance is the site's blend (Kalshi plus a small
# model weight; 0 for NBA). Kalshi's longshots (YES under ~10c) hit less often than
# priced (props 5-10c: 6.0% vs 7.5%), and the spread is a large share of a cheap
# contract, so legs priced under POOL_PRICE[0] are left out. Near-certain legs ran slightly
# rich (game markets 80-90c won 81.6% vs 84.8% priced) and add little payout: capped at 90c.
# A book wider than 6c, or than a quarter of a cheap leg's ask, is left out.
POOL_PRICE = (0.12, 0.90)
POOL_MAX_SPREAD = 0.06
POOL_BAND = 0.05        # price bands per game, so the pool covers cheap and expensive legs alike
POOL_PER_BAND = 2       # legs kept per game and price band
POOL_KEYS = ('ticker', 'url', 'side', 'label', 'kind', 'stat', 'sport', 'game', 'game_key', 'player', 'team', 'strike',
             'starts', 'occurs', 'ask', 'bid', 'fee', 'cost', 'market_prob', 'model_prob', 'model_raw', 'open_interest')


# v0.21.52: every open leg, for "Rate my bet" in the Bet Builder, where the user picks their own
# legs. The pool above keeps only 2 legs per game and price band, so most players' lines are not
# in it. The menu keeps both sides of every contract priced MENU_PRICE, flagged ones too (thin
# books, model far from Kalshi, injuries...) with the reason, because a user may want that bet:
# the page warns about them rather than hiding them, and never suggests them. Started games are
# left out. It is written to its
# own file (e.g. model/nba_menu_results.json) as rows, not objects, so the page loads it only when
# the user opens Rate my bet and the picks file stays the same size.
MENU_PRICE = (0.03, 0.97)
MENU_FIELDS = ('ticker', 'side', 'label', 'kind', 'game', 'ask', 'bid', 'fee', 'market_prob', 'model_prob', 'url', 'player', 'model_alone', 'flag', 'team')
FLAG_WORDS = {'thin': 'Thin market: few contracts open.', 'wide': 'Wide gap between the buy and sell price.'}


def bet_menu(legs: list[dict], sport: str, generated_at: str, min_open_interest: int = 0,
             price: tuple[float, float] = MENU_PRICE) -> dict:
    """{schema, sport, generated_at, fields, games: [[game_key, game, starts]], urls, legs: rows}.
    A row follows `fields`; game and url are indexes into games and urls; kind is 1 for a prop;
    flag is why the site left the leg out of its own picks (None for a clean leg)."""
    games, urls, rows, seen = {}, {}, [], set()
    for lg in legs:
        flags = [FLAG_WORDS.get(f, f) for f in lg.get('flags') or []]
        if any(f == 'started' or 'started' in f.lower() for f in lg.get('flags') or []):
            continue
        if lg.get('ask') is None or lg.get('bid') is None or lg.get('model_prob') is None or not price[0] <= lg['ask'] <= price[1]:
            continue
        if (lg.get('open_interest') or 0) < min_open_interest and not any(f.lower().startswith('thin') for f in flags):
            flags.append(FLAG_WORDS['thin'])
        key = (lg['ticker'], lg.get('side') or 'yes')
        if key in seen:
            continue
        seen.add(key)
        gk = lg.get('game_key') or lg.get('game')
        if gk not in games:
            games[gk] = (len(games), [gk, lg.get('game'), lg.get('starts')])
        url = lg.get('url') or ''
        if url not in urls:
            urls[url] = len(urls)
        rows.append([lg['ticker'], key[1], lg.get('label'), 1 if lg.get('kind') == 'prop' else 0, games[gk][0],
                     lg['ask'], lg['bid'], lg.get('fee') or 0, lg.get('market_prob'), lg['model_prob'], urls[url],
                     lg.get('player'), _alone(lg), ' '.join(dict.fromkeys(flags)) or None, lg.get('team')])
    rows.sort(key=lambda r: (r[4], r[3], r[2] or ''))
    return dict(schema=1, sport=sport, generated_at=generated_at, fields=list(MENU_FIELDS),
                games=[g for _, g in sorted(games.values())], urls=list(urls), legs=rows)


def _alone(lg: dict):
    """The model's own chance, or None where there is no model (NBA props: Kalshi's price)."""
    a = model_alone(lg)
    if a is None or (lg.get('market_prob') is not None and abs(a - lg['market_prob']) < 1e-9):
        return None
    return round(a, 4)


def menu_dates(snap: dict, target: str, days: int) -> list[str]:
    """v0.21.53: later dates in the Kalshi snapshot, up to `days` after target, whose bets also go
    in the Rate my bet menu (a Sunday file still lists Monday night's game)."""
    from datetime import date, timedelta
    last = (date.fromisoformat(target) + timedelta(days=days)).isoformat()
    return sorted({m['date'] for m in snap.get('markets', []) if m.get('date') and target < m['date'] <= last})


def merge_menus(menus: list[dict]) -> dict | None:
    """One menu from several (the target day's and the days after it), keeping the first copy of a leg."""
    menus = [m for m in menus if m]
    if not menus:
        return None
    out = dict(menus[0], games=[], urls=[], legs=[])
    gix, uix, seen = {}, {}, set()
    for m in menus:
        for r in m['legs']:
            key = (r[0], r[1])
            if key in seen:
                continue
            seen.add(key)
            g = m['games'][r[4]]
            if g[0] not in gix:
                gix[g[0]] = len(out['games']); out['games'].append(g)
            u = m['urls'][r[10]]
            if u not in uix:
                uix[u] = len(out['urls']); out['urls'].append(u)
            r = list(r); r[4] = gix[g[0]]; r[10] = uix[u]
            out['legs'].append(r)
    out['dates'] = sorted({g[0].split(':')[1] for g in out['games'] if g[0] and g[0].count(':') >= 2})
    return out


def write_menu(out: dict, path) -> None:
    """Moves out['bet_menu'] (if any) to its own compact file at `path`."""
    menu = out.pop('bet_menu', None)
    if menu is None:
        return
    from pathlib import Path
    path = Path(path)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(menu, separators=(',', ':'), ensure_ascii=False, allow_nan=False))
    tmp.replace(path)


def parlay_pool(legs: list[dict], min_open_interest: int = 0, price: tuple[float, float] = POOL_PRICE,
                max_spread: float = POOL_MAX_SPREAD, per_band: int = POOL_PER_BAND) -> list[dict]:
    """Clean legs for the parlay builder: no flags, priced inside `price`, a book no wider than
    `max_spread`, enough contracts open, and one side per contract (the side whose chance is
    highest per cent of price; both sides when the chance is Kalshi's own price). Per game and 5c price band, the `per_band` legs with the most
    chance per cent of price are kept (any +100 to +1000 parlay needs some band of prices, and
    within a band the builder always prefers those). Only the fields the builder reads are kept."""
    best = {}
    for lg in legs:
        if lg.get('flags') or lg.get('ask') is None or lg.get('model_prob') is None:
            continue
        ask, bid = lg['ask'], lg.get('bid')
        if not price[0] <= ask <= price[1]:
            continue
        if bid is None or bid <= 0 or ask - bid > min(max_spread, max(0.02, 0.25 * ask)) + 1e-9:
            continue
        if (lg.get('open_interest') or 0) < min_open_interest:
            continue
        value = lg['model_prob'] / lg.get('cost', ask)
        # v0.21.35: when a leg's chance is just Kalshi's price (NBA, where the model's weight is 0,
        # and NBA player props), "most chance per cent" always picks the favourite side of a
        # contract, because the fee and spread are a smaller share of a dearer contract. That left
        # no legs under 50c, so +200 singles and player-only parlays couldn't be built. Those
        # contracts keep both sides; the per-band cap below still limits the pool's size.
        market_only = lg.get('market_prob') is not None and abs(lg['model_prob'] - lg['market_prob']) < 1e-9
        key = (lg['ticker'], lg.get('side')) if market_only else lg['ticker']
        cur = best.get(key)
        if cur is None or value > cur[0]:
            best[key] = (value, lg)
    bands = {}
    for value, lg in best.values():
        # v0.21.35: player props and game bets get their own bands, so a "player props only" bet
        # always has props to choose from.
        bands.setdefault((lg.get('game_key') or lg.get('game'), lg.get('kind') == 'prop', int(lg['ask'] / POOL_BAND)), []).append((value, lg))
    keep = [x for v in bands.values() for x in sorted(v, key=lambda x: -x[0])[:per_band]]
    keep.sort(key=lambda x: -x[0])
    return [{k: lg.get(k) for k in POOL_KEYS if lg.get(k) is not None} for _, lg in keep]
