"""v0.21.13 CDL paper trade: the frozen CDL models against Kalshi's pre-match price, no money placed.

Rules were frozen on 13 Dec 2026 before any forward match (docs/CDL_PAPER_TRADE.md). This file
runs them every day in the full refresh, right after cdl-team has refreshed the Liquipedia cache,
and writes cdl_paper_results.json for the CDL page.

  python model/cdl_paper_trade.py            # Liquipedia cache (offline) + Kalshi settled markets
  python model/cdl_paper_trade.py --since 2026-12-05T00:00:00Z   # dry run on earlier matches (testing)

The ledger is append-only: a match scored once keeps its row, even if Liquipedia later edits a
result, so the record can't be rewritten after the fact. Do not change FREEZE, FROZEN,
STRATEGIES or the scoring rules; a new idea gets its own entry with its own start date.
"""
import argparse, collections, csv, datetime as dt, itertools, json, math, os, pathlib, random, sys, time, urllib.request, urllib.error
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent
OUT = 'cdl_paper_results.json'
FREEZE = '2026-12-13T08:00:00Z'
FROZEN = {
    'v0.21.4': dict(k=12, km=8, regress=0.5, scale=0.7, margin=1),
    'early-boost': dict(k=12, km=4, boost=2, nboost=5, regress=0.25, scale=0.55, margin=0),
}
STRATEGIES = [  # (name, model, min edge after cost, needs pre-match volume >= VOL_MIN)
    ('S1 v0.21.4 any edge', 'v0.21.4', 0.00, False),
    ('S2 early-boost edge>3', 'early-boost', 0.03, False),
]
VOL_MIN = 5000.0   # unused by the frozen strategies; kept for the volume column
PASS_MIN = 50      # pass mark is checked only after this many scored matches
B = 'https://api.elections.kalshi.com/trade-api/v2'
ET = ZoneInfo('America/New_York')
MON = {m: i + 1 for i, m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}
ALIAS = {'Toronto KOI': 'Toronto Ultra', 'KOI': 'Toronto Ultra', 'Houston Empire': 'HOU', 'M80 Boston': 'BM80',
         'Gentle Mates': 'Paris Gentle Mates', 'OpTic Gaming': 'OpTic Texas', 'FaZe Clan': 'FaZe Vegas', 'Cloud9': 'Cloud9 New York',
         'G2 Esports': 'G2 Minnesota', '100 Thieves': 'Los Angeles Thieves', 'Team Heretics': 'Miami Heretics',
         'Team Falcons': 'Riyadh Falcons', 'Project Notorious': 'PN', 'Stallions': 'Stallions Red', 'OMiT': 'OMiT Brooklyn',
         'ROC Esports': 'ROC eSports'}
EPS = 1e-6


def ts(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def fee(p): return 0.07 * p * (1 - p)
def ll(q, y): q = min(max(q, EPS), 1 - EPS); return -(y * math.log(q) + (1 - y) * math.log(1 - q))
def num(v): return None if v in (None, '') else float(v)


def get(url):
    for i in range(10):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.load(r)
        except Exception as e:  # 429s are common; back off
            time.sleep(1.5 * (i + 1))
    raise RuntimeError('Kalshi request failed: ' + url)


def is_lan(ev):
    e = ev.lower()
    return ('major' in e and 'qualif' not in e) or any(w in e for w in ('playoff', 'champ', 'kickoff', 'launch', 'minor'))


def run_model(C, FIN, FMT, P):
    st, preds = {}, {}
    def pre(t, s):
        r = st.get(t)
        if r is None: return {'o': 0., 'm': {}, 's': s, 'n': 0}
        if r['s'] < s:
            f = 1 - P['regress']; return {'o': r['o'] * f, 'm': {k: v * f for k, v in r['m'].items()}, 's': s, 'n': 0}
        return r
    for _, g in itertools.groupby(FIN, key=lambda m: m['date']):
        ups = []
        for m in g:
            a, b = pre(m['team1'], m['season']), pre(m['team2'], m['season'])
            modes = C.match_modes(m, FMT)
            probs = [1 / (1 + 10 ** (-P['scale'] * ((a['o'] - b['o']) + a['m'].get(md, 0) - b['m'].get(md, 0)) / 400)) for md in modes]
            preds[m['match_id']] = C.series_dist(probs, m['best_of'])['p_win']
            do, dm = 0., collections.defaultdict(float)
            for x, p in zip(m['maps'], probs):
                y = 1. if x['winner'] == 1 else 0.; w = 1.
                if P['margin'] and x['score1'] is not None and x['score2'] is not None and max(x['score1'], x['score2']) > 0:
                    w += P['margin'] * abs(x['score1'] - x['score2']) / max(x['score1'], x['score2'])
                do += w * (y - p); dm[x['mode']] += w * (y - p)
            ups.append((m, a, b, do, dm))
        for m, a, b, do, dm in ups:
            for t, r, sg in ((m['team1'], a, 1), (m['team2'], b, -1)):
                bo = P.get('boost', 1.) if r['n'] < P.get('nboost', 0) else 1.
                new = {'o': r['o'] + sg * P['k'] * bo * do, 'm': dict(r['m']), 's': m['season'], 'n': r['n'] + 1}
                for k, v in dm.items(): new['m'][k] = new['m'].get(k, 0) + sg * P['km'] * bo * v
                st[t] = new
    return preds


def start_of(ticker, fallback):
    s = ticker.split('-')[1]
    if not s[5:11].isdigit(): return fallback
    return int(dt.datetime(2000 + int(s[:2]), MON[s[2:5]], int(s[5:7]), int(s[7:9]), int(s[9:11]), tzinfo=ET).timestamp())


def quote(ticker, cut):
    d = get(f'{B}/series/KXCODGAME/markets/{ticker}/candlesticks?start_ts={int(cut) - 6 * 3600}&end_ts={int(cut)}&period_interval=1')
    best, vol = None, 0.
    for k in d.get('candlesticks') or []:
        if k['end_period_ts'] > cut: continue
        vol += num(k.get('volume_fp', k.get('volume'))) or 0
        bid, ask = [num(k[s].get('close_dollars', k[s].get('close'))) for s in ('yes_bid', 'yes_ask')]
        if bid and ask and 0 < bid and ask < 1: best = (k['end_period_ts'], bid, ask)
    time.sleep(0.3)
    return best, vol


def start_of(ticker, fallback):
    s = ticker.split('-')[1]
    if not s[5:11].isdigit(): return fallback
    return int(dt.datetime(2000 + int(s[:2]), MON[s[2:5]], int(s[5:7]), int(s[7:9]), int(s[9:11]), tzinfo=ET).timestamp())


def quote(ticker, cut):
    d = get(f'{B}/series/KXCODGAME/markets/{ticker}/candlesticks?start_ts={int(cut) - 6 * 3600}&end_ts={int(cut)}&period_interval=1')
    best, vol = None, 0.
    for k in d.get('candlesticks') or []:
        if k['end_period_ts'] > cut: continue
        vol += num(k.get('volume_fp', k.get('volume'))) or 0
        bid, ask = [num(k[s].get('close_dollars', k[s].get('close'))) for s in ('yes_bid', 'yes_ask')]
        if bid and ask and 0 < bid and ask < 1: best = (k['end_period_ts'], bid, ask)
    time.sleep(0.3)
    return best, vol


def score(markets, FIN, preds, since, done, quote=quote):
    """Frozen matching and pricing rules (PREREG). Events already in `done` are not re-scored."""
    recent = [m for m in FIN if ts(m['date']) >= since - 36 * 3600]
    events = collections.defaultdict(dict)
    for x in markets:
        if 'Esports World Cup' in x.get('rules_primary', ''): continue
        events[x['event_ticker']][ALIAS.get(x['yes_sub_title'], x['yes_sub_title'])] = x
    rows, skipped = [], []
    for e, sides in sorted(events.items()):
        if len(sides) != 2 or e in done: continue
        teams = list(sides)
        cands = []
        for m in recent:
            names = {m['team1'], m['team2']}
            alt = {('Minnesota ROKKR' if t == 'G2 Minnesota' else t) for t in teams}
            if names in (set(teams), alt): cands.append(m)
        st0 = start_of(next(iter(sides.values()))['ticker'], None)
        if st0 is not None and st0 < since: continue
        if st0 is not None: cands = [m for m in cands if abs(ts(m['date']) - st0) < 30 * 3600]
        if len(cands) != 1: skipped.append(dict(kalshi_event=e, reason=f'{len(cands)} Liquipedia matches')); continue
        m = cands[0]
        st = st0 if st0 is not None else ts(m['date'])
        if st < since: continue
        cut = min(st, ts(m['date'])) - 300
        side = {('Minnesota ROKKR' if k == 'G2 Minnesota' and 'Minnesota ROKKR' in (m['team1'], m['team2']) else k): v for k, v in sides.items()}
        x1, x2 = side[m['team1']], side[m['team2']]
        (q1, v1), (q2, v2) = quote(x1['ticker'], cut), quote(x2['ticker'], cut)
        ok = lambda q: q and cut - q[0] <= 2 * 3600 and q[2] - q[1] <= 0.10
        if not ok(q1) and not ok(q2): skipped.append(dict(kalshi_event=e, reason='no usable pre-match quote')); continue
        est, b1, b2 = [], [], []
        if ok(q1): est.append((q1[1] + q1[2]) / 2); b1.append(q1[2]); b2.append(1 - q1[1])
        if ok(q2): est.append(1 - (q2[1] + q2[2]) / 2); b2.append(q2[2]); b1.append(1 - q2[1])
        y = 1 if m['series1'] > m['series2'] else 0
        if (x1['result'] == 'yes') != (y == 1): skipped.append(dict(kalshi_event=e, reason='Kalshi and Liquipedia disagree on winner')); continue
        rows.append(dict(kalshi_event=e, start_utc=dt.datetime.fromtimestamp(st, dt.timezone.utc).isoformat(), event=m['event'],
                         team1=m['team1'], team2=m['team2'], score=[m['series1'], m['series2']],
                         market_p1=round(sum(est) / len(est), 4), ask1=round(min(b1), 2), ask2=round(min(b2), 2),
                         prematch_volume=round(v1 + v2), team1_won=y, **{f'model_{k}': round(v[m['match_id']], 4) for k, v in preds.items()}))
    return rows, skipped


def bets_for(rows):
    bets = []
    for r in rows:
        for name, model, th, liquid in STRATEGIES:
            if liquid and r['prematch_volume'] < VOL_MIN: continue
            p = r[f'model_{model}']
            for s, pp, price in ((1, p, r['ask1']), (2, 1 - p, r['ask2'])):
                c = price + fee(price)
                if pp - c > th:
                    win = (r['team1_won'] == 1) == (s == 1)
                    bets.append(dict(strategy=name, kalshi_event=r['kalshi_event'], start_utc=r['start_utc'], pick=r['team1'] if s == 1 else r['team2'],
                                     model_p=round(pp, 4), cost=round(c, 4), edge=round(pp - c, 4), won=int(win), profit_per_1=round((1 / c if win else 0) - 1, 4)))
    return bets


def boot_ci(xs, n=4000, seed=13):
    """95% bootstrap CI of the mean (ROI per $1). None with fewer than 2 bets."""
    if len(xs) < 2: return None
    rng = random.Random(seed); k = len(xs)
    means = sorted(sum(rng.choice(xs) for _ in range(k)) / k for _ in range(n))
    return [round(means[int(0.025 * n)], 4), round(means[int(0.975 * n) - 1], 4)]


def summarize(rows, bets):
    n = len(rows)
    fc = {}
    for k in ['kalshi'] + list(FROZEN):
        col = 'market_p1' if k == 'kalshi' else f'model_{k}'
        fc[k] = dict(log_loss=round(sum(ll(r[col], r['team1_won']) for r in rows) / n, 4) if n else None,
                     brier=round(sum((r[col] - r['team1_won']) ** 2 for r in rows) / n, 4) if n else None,
                     fav_hits=sum((r[col] > 0.5) == (r['team1_won'] == 1) for r in rows if r[col] != 0.5))
    strat = []
    for name, model, th, _ in STRATEGIES:
        b = [x for x in bets if x['strategy'] == name]
        u = sum(x['profit_per_1'] for x in b)
        ci = boot_ci([x['profit_per_1'] for x in b])
        strat.append(dict(name=name, model=model, min_edge=th, bets=len(b), won=sum(x['won'] for x in b), units=round(u, 2),
                          roi=round(u / len(b), 4) if b else None, roi_ci95=ci,
                          passes=bool(n >= PASS_MIN and b and u > 0 and ci and ci[0] > 0)))
    models = {k: dict(beats_kalshi=bool(n and fc[k]['log_loss'] < fc['kalshi']['log_loss']),
                      passes=bool(n >= PASS_MIN and fc[k]['log_loss'] < fc['kalshi']['log_loss'])) for k in FROZEN}
    return dict(scored=n, needed=PASS_MIN, ready=n >= PASS_MIN, forecasts=fc, strategies=strat, models=models,
                verdict=('pass' if n >= PASS_MIN and any(s['passes'] for s in strat) and any(m['passes'] for m in models.values())
                         else 'fail' if n >= PASS_MIN else 'waiting'))


def validate(d, old=None):
    """refresh_all check: well formed, and no scored match lost or edited since the last run."""
    if d.get('schema_version') != 1 or d.get('freeze') != FREEZE: raise ValueError('CDL paper trade: wrong schema or freeze date')
    for r in d['matches']:
        for k in ['market_p1'] + [f'model_{m}' for m in FROZEN]:
            if not 0 < r[k] < 1: raise ValueError('CDL paper trade: probability out of range')
    if old:
        new = {r['kalshi_event']: r for r in d['matches']}
        for r in old.get('matches', []):
            if new.get(r['kalshi_event']) != r: raise ValueError('CDL paper trade: a scored match was lost or changed: ' + r['kalshi_event'])
    s = d['summary']
    return dict(scored=s['scored'], skipped=len(d['skipped']), verdict=s['verdict'], bets=sum(x['bets'] for x in s['strategies']))


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument('--since', default=FREEZE)
    ap.add_argument('--offline', action='store_true', help='keep the last ledger (Kalshi is needed to score)')
    ap.add_argument('--out', default=str(ROOT / OUT)); ap.add_argument('--csv', help='also write matches.csv and bets.csv here')
    a = ap.parse_args(argv)
    out = pathlib.Path(a.out)
    if a.since != FREEZE and out == ROOT / OUT: raise SystemExit('--since is for testing: pass --out to a scratch file')
    old = json.loads(out.read_text()) if out.exists() else None
    if a.offline:
        if old is None: raise SystemExit('Offline: no earlier CDL paper trade to keep')
        print('Offline: kept the last ledger'); return 0
    sys.path.insert(0, str(ROOT))
    import cdl_data as D, cdl as C
    cache = ROOT / 'cache'
    seasons = sorted(int(f.name[15:19]) for f in cache.glob('cdl_liquipedia_*.json')) if cache.exists() else []
    if not seasons: raise SystemExit('No Liquipedia CDL cache; run the cdl-team refresh first')
    MS = D.matches_from_pages(D.fetch(seasons, offline=True, log=lambda *x: None))
    FIN = [m for m in MS if m['finished']]; FMT = C.season_formats(MS)
    preds = {name: run_model(C, FIN, FMT, P) for name, P in FROZEN.items()}
    markets, cur = [], ''
    while True:
        d = get(f'{B}/markets?series_ticker=KXCODGAME&status=settled&limit=1000' + (f'&cursor={cur}' if cur else ''))
        markets += d['markets']; cur = d.get('cursor')
        if not cur or not d['markets']: break
    keep = [r for r in (old or {}).get('matches', []) if a.since == FREEZE]
    new, skipped = score(markets, FIN, preds, ts(a.since), {r['kalshi_event'] for r in keep})
    rows = sorted(keep + new, key=lambda r: (r['start_utc'], r['kalshi_event']))
    bets = bets_for(rows)
    latest = max((m['date'] for m in FIN), default=None)
    res = dict(schema_version=1, generated_at=dt.datetime.now(dt.timezone.utc).isoformat(), freeze=FREEZE, since=a.since,
               liquipedia_through=latest, kalshi_settled_markets=len(markets), added=len(new),
               note='Paper trade only: no money is placed. Rules were frozen on 13 Dec 2026, before any forward match.',
               rules=dict(models=FROZEN, strategies=[dict(name=s[0], model=s[1], min_edge=s[2]) for s in STRATEGIES],
                          price='Kalshi bid/ask midpoint, last 1-minute candle at least 5 minutes before the start; quote at most 2 hours old, spread at most 10 cents',
                          cost="best ask plus Kalshi's taker fee 0.07*p*(1-p); $1 flat per bet",
                          pass_mark=f'After at least {PASS_MIN} scored matches: a model beats Kalshi on log loss, and a strategy has positive ROI with a bootstrap 95% CI above 0.'),
               matches=rows, bets=bets, skipped=skipped, summary=summarize(rows, bets))
    if a.since == FREEZE: validate(res, old)
    tmp = out.with_suffix('.tmp'); tmp.write_text(json.dumps(res, indent=1)); tmp.replace(out)
    if a.csv:
        os.makedirs(a.csv, exist_ok=True)
        for fn, data in (('matches.csv', rows), ('bets.csv', bets)):
            with open(os.path.join(a.csv, fn), 'w', newline='') as f:
                if data:
                    w = csv.DictWriter(f, fieldnames=list(data[0])); w.writeheader(); w.writerows(data)
    s = res['summary']
    print(f"CDL paper trade: {s['scored']} scored ({len(new)} new), {len(skipped)} skipped, verdict {s['verdict']}")
    for k, v in s['forecasts'].items(): print(f"  {k}: log loss {v['log_loss']}, Brier {v['brier']}")
    for x in s['strategies']: print(f"  {x['name']}: {x['bets']} bets, {x['won']} won, {x['units']:+} units, ROI {x['roi']}, CI {x['roi_ci95']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
