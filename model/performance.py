"""v0.21.41 The numbers on the Performance page: how the recorded picks did.

Three kinds of result are kept apart and are never added together:
  recorded   picks the site showed, saved before the game with their price (tracker_results.json)
  calls      every Best Pick, Lean and Pass, saved before the game (call_log_results.json)
  paper      tests of an idea on new games, with no bets shown on the site
  backtests  models scored on past games
This file only counts what those files already hold. It makes no picks and fills nothing in.

A figure without enough behind it is None, and a note says why. Money is 1 unit ($1) on every pick at
the recorded price plus Kalshi's fee. Days are game days in Pacific time, ending today.

Writes performance_results.json.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import tracker as T

ROOT = Path(__file__).resolve().parent
OUT = 'performance_results.json'
SPANS = (('7d', '7 days', 7), ('14d', '2 weeks', 14), ('30d', '30 days', 30), ('90d', '90 days', 90), ('all', 'Lifetime', None))
MARKETS = (('moneyline', 'Winner'), ('spread', 'Spread'), ('total', 'Total'), ('prop', 'Player props'))
RANGES = ((0, .45, 'Under 45%'), (.45, .5, '45–49%'), (.5, .55, '50–54%'), (.55, .6, '55–59%'), (.6, 1.01, '60% or more'))
CALLS = (('best', 'Best Pick'), ('lean', 'Lean'), ('pass', 'Pass'))
FAVORITE = ((.5, .55, '50–54%'), (.55, .6, '55–59%'), (.6, .65, '60–64%'), (.65, .7, '65–69%'), (.7, .8, '70–79%'), (.8, 1.01, '80% or more'))
MARKS = ((72, '3 days'), (24, '1 day'), (6, '6 hours'), (1, '1 hour'))
MIN_CLV = 30        # closed picks before an average closing line value means much
MIN_PICKS = 30      # graded picks before a return is more than a handful of results
MIN_GAMES = 30      # finished games before our model is compared with the market


def read(root: Path, name: str):
    try:
        return json.loads((root / name).read_text())
    except (OSError, ValueError):
        return None


def day(iso_date: str, back: int) -> str:
    return (datetime.fromisoformat(iso_date) - timedelta(days=back)).date().isoformat()


def when(d: str) -> str:
    t = datetime.fromisoformat(d)
    return f'{t:%b} {t.day}'


# ------------------------------------------------------------------ groups
def singles_of(ledger: list[dict]) -> list[dict]:
    """The picks that count, each bet once even when two lists showed it (same rule as the Pick tracker)."""
    out = {}
    for e in T.counted(ledger):
        if e['category'] != 'parlay':
            out.setdefault((e['date'], e['ticker'], e['side']), e)
    return list(out.values())


def likely(hits: int, n: int) -> tuple:
    """95% range for the true rate behind hits out of n (Wilson)."""
    if not n:
        return None, None
    z, p = 1.96, hits / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return tuple(round(min(1, max(0, (mid + s * half) / (1 + z * z / n))), 4) for s in (-1, 1))


def cell(entries: list[dict]) -> dict:
    t = T.tally(entries)
    lo, hi = likely(t['won'], t['won'] + t['lost'])
    return dict(picks=t['picks'], graded=t['settled'], pending=t['pending'], won=t['won'], lost=t['lost'], push=t['void'],
                win_rate=t['win_rate'], low=lo, high=hi, expected=t['expected_win_rate'], units=t['flat_profit'], roi=t['flat_roi'],
                few=t['settled'] < MIN_PICKS)


def clv(entries: list[dict]) -> dict:
    t = T.tally(entries)
    n = t['clv_picks']
    ok = n >= MIN_CLV
    return dict(picks=n, avg=t['avg_clv'], beat_rate=t['beat_close_rate'], few=not ok,
                beat=t['beat_close'], even=t['even_close'], worse=t['worse_close'],
                note=None if ok else f'Needs {MIN_CLV} picks with a closing price. There {"is" if n == 1 else "are"} {n} so far.')


def brier(pairs) -> float | None:
    return round(sum((p - y) ** 2 for p, y in pairs) / len(pairs), 4) if pairs else None


def log_loss(pairs) -> float | None:
    clip = lambda p: min(max(p, 1e-6), 1 - 1e-6)
    return round(-sum(math.log(clip(p) if y else 1 - clip(p)) for p, y in pairs) / len(pairs), 4) if pairs else None


def needs(n: int, least: int, what: str) -> str | None:
    return None if n >= least else f'Needs {least} {what}. There {"is" if n == 1 else "are"} {n} so far.'


def on_picks(entries: list[dict]) -> dict:
    """The chance we showed against the market's, on the picks themselves. Brier score: lower is better."""
    rows = [(e['model_prob'], e['market_prob'], int(e['result'] == T.WON)) for e in entries
            if e['result'] in (T.WON, T.LOST) and e.get('market_prob') is not None]
    note = needs(len(rows), MIN_GAMES, 'graded picks')
    return dict(n=len(rows), ours=None if note else brier([(a, y) for a, _, y in rows]),
                market=None if note else brier([(b, y) for _, b, y in rows]), note=note)


def finished(games: list[dict]) -> list[dict]:
    """Saved games with a winner, our own win chance and Kalshi's."""
    out = []
    for g in games:
        f, m, k = g.get('final'), g.get('model') or {}, g.get('market') or {}
        if f and m.get('home_win') is not None and k.get('kalshi_home_win') is not None and f['home'] != f['away']:
            out.append(dict(sport=g['sport'], key=g['key'], ours=m['home_win'], market=k['kalshi_home_win'], home=int(f['home'] > f['away']),
                            margin=f['home'] - f['away'], our_margin=m.get('home_margin'), line=k.get('spread_home')))
    return out


def benchmarks(rows: list[dict]) -> dict:
    """Our team model and the market on the same games, bet or not."""
    n = len(rows)
    note = needs(n, MIN_GAMES, 'finished games')
    if note:
        return dict(n=n, rows=[], note=note)
    lined = [r for r in rows if r['our_margin'] is not None and r['line'] is not None]
    mae = lambda f: round(sum(abs(f(r) - r['margin']) for r in lined) / len(lined), 2) if len(lined) >= MIN_GAMES else None
    def row(name, k, margin):
        pairs = [(r[k], r['home']) for r in rows]
        called = [.5 if p == .5 else float((p > .5) == (y == 1)) for p, y in pairs]   # dead even counts as half right
        return dict(name=name, right=round(sum(called) / n, 4), brier=brier(pairs), log_loss=log_loss(pairs), margin=margin)
    ours = row("Junior’s Locks model", 'ours', mae(lambda r: r['our_margin']))
    kalshi = row('Kalshi', 'market', None)
    return dict(n=n, lined=len(lined), note=None, rows=[
        ours, kalshi, dict(name='Always the favorite', right=kalshi['right'], brier=None, log_loss=None, margin=None),
        dict(name='Point spread', right=None, brier=None, log_loss=None, margin=mae(lambda r: -r['line']))])


def calibration(rows: list[dict]) -> list[dict]:
    """Our model's favorite in each saved game: the chance it gave, and how often that team won."""
    fav = [(max(r['ours'], 1 - r['ours']), int((r['ours'] >= .5) == (r['home'] == 1))) for r in rows]
    out = []
    for lo, hi, name in FAVORITE:
        xs = [x for x in fav if lo <= round(x[0], 2) < hi]
        hits = sum(y for _, y in xs)
        low, high = likely(hits, len(xs))
        out.append(dict(name=name, n=len(xs), hits=hits, expected=round(sum(p for p, _ in xs) / len(xs), 4) if xs else None,
                        actual=round(hits / len(xs), 4) if xs else None, low=low, high=high))
    return out


def timing(forecasts: list[dict], games: list[dict]) -> list[dict]:
    """How good our forecast and Kalshi's price were at each time before the start."""
    won = {r['key']: r['home'] for r in finished(games)}
    out = []
    for h, name in MARKS:
        xs = [(f['marks'][str(h)], won[f['key']]) for f in forecasts if str(h) in f['marks'] and f['key'] in won]
        note = needs(len(xs), MIN_GAMES, 'finished games')
        out.append(dict(name=name, hours=h, n=len(xs), ours=None if note else brier([(m['ours'], y) for m, y in xs]),
                        market=None if note else brier([(m['market'], y) for m, y in xs]), note=note))
    return out


def days(entries: list[dict]) -> list[dict]:
    out, total = [], 0.0
    for d in sorted({e['date'] for e in entries}):
        c = cell([e for e in entries if e['date'] == d])
        if c['graded']:
            total += c['units']
            out.append(dict(date=d, units=c['units'], total=round(total, 4), won=c['won'], lost=c['lost'], push=c['push']))
    return out


def view(singles, parlays, games, calls, forecasts) -> dict:
    """Everything the page shows for one sport and one time span."""
    group = lambda pick: cell([e for e in singles if pick(e)])
    done = finished(games)
    return dict(
        singles=cell(singles), parlays=cell(parlays), clv=clv(singles),
        markets=[dict(name=n, **group(lambda e: e.get('kind') == k), clv=clv([e for e in singles if e.get('kind') == k])) for k, n in MARKETS],
        ranges=[dict(name=n, **group(lambda e: lo <= round(e['model_prob'], 2) < hi)) for lo, hi, n in RANGES],
        on_picks=on_picks(singles), benchmarks=benchmarks(done), calibration=calibration(done), timing=timing(forecasts, games), days=days(singles),
        calls=[dict(name=n, call=k, made=sum(e['counts']['call'] == k for e in calls),
                    **cell([b for b in calls_bets(calls) if b['call'] == k])) for k, n in CALLS])


def calls_bets(log: list[dict]) -> list[dict]:
    return [dict(e['counts'], stake_share=0.0) for e in log if e['counts'].get('ticker')]


# ------------------------------------------------------------------ paper tests and backtests
def paper(root: Path) -> list[dict]:
    out = []
    d = read(root, 'nba_open_results.json')
    if d and d.get('summary'):
        s = d['summary']
        n = s['won'] + s['lost'] + s['void']
        out.append(dict(name='NBA opening prices', since=d['frozen'][:10], picks=s['picks'], won=s['won'], lost=s['lost'], push=s['void'],
                        units=s['profit'] if n else None, roi=T.r4(s['profit'] / n) if n else None,
                        status={'passed': 'Passed', 'failed': 'Failed'}.get(s['verdict'], f"Decided after {s['judge_after']} picks")))
    d = read(root, 'nba_early_results.json')
    if d and d.get('summary'):
        s = d['summary']
        out.append(dict(name='NBA player bets, 8 hours early', since=d['frozen'][:10], picks=s['picks'], won=s['won'], lost=s['lost'], push=s['void'],
                        units=None, roi=s['ret'],
                        status={'passed': 'Passed', 'failed': 'Failed'}.get(s['verdict'], f"Decided after {s['judge_games']} games ({s['games']} so far)")))
    d = read(root, 'cdl_paper_results.json')
    if d and d.get('summary'):
        s = d['summary']
        for x in s['strategies']:
            out.append(dict(name='CDL: ' + ('newer ratings, edge over 3¢' if x['min_edge'] else 'site ratings, any edge'), since=d['since'][:10],
                            picks=x['bets'], won=x['won'], lost=x['bets'] - x['won'], push=0, units=x['units'] if x['bets'] else None,
                            roi=x['roi'] if x['bets'] else None,
                            status=('Passed' if x['passes'] else 'Failed') if s['ready'] else f"Decided after {s['needed']} matches ({s['scored']} so far)"))
    return out


def backtests(root: Path) -> list[dict]:
    """Our models on past games. `right`: how often the side it favoured won."""
    out = []
    def row(name, period, n, right, ours, market=None):
        if n and right is not None:
            out.append(dict(name=name, period=period, games=n, right=T.r4(right), ours=T.r4(ours), market=T.r4(market)))
    d = read(root, 'nfl_results.json') or {}
    m = d.get('model') or {}
    row('NFL winners', f"{d.get('test_season')} season", d.get('test_games'), m.get('winner_accuracy'), m.get('brier'))
    d = read(root, 'nba_kalshi_backtest.json')
    if d:
        row('NBA winners', f"{d['first'][:4]} to {when(d['last'])}, {d['last'][:4]}", d['games'], d['model']['hit_rate'], d['model']['brier'], d['kalshi']['brier'])
    d = ((read(root, 'cfb_results.json') or {}).get('research_v151') or {}).get('aggregate') or []
    m = next((x for x in d if x.get('model') == 'Ridge 100'), None)
    if m:
        row('College football winners', 'Earlier seasons', m.get('games'), m.get('winner_accuracy'), m.get('brier'))
    return out


# ------------------------------------------------------------------ build
def build(root: Path, at: datetime | None = None) -> dict:
    at = at or T.now_utc()
    today = T.site_date(at)
    tracker = read(root, T.OUTPUT) or {}
    ledger = tracker.get('ledger') or []
    log = (read(root, 'call_log_results.json') or {})
    calls, forecasts, games = log.get('log') or [], log.get('forecasts') or [], (read(root, 'game_results.json') or {}).get('games') or []
    singles, parlays = singles_of(ledger), [e for e in T.counted(ledger) if e['category'] == 'parlay']
    since = min((e['date'] for e in singles + parlays), default=None)
    spans = []
    for key, label, n in SPANS:
        start = day(today, n - 1) if n else since
        short = bool(n and since and start < since)
        spans.append(dict(key=key, label=label, days=n, since=start, note=f'We started recording on {when(since)}, so this does not cover the full {n} days yet.' if short else None))
    sports = sorted({e['sport'] for e in singles + parlays} | {g['sport'] for g in games} | {e['sport'] for e in calls})
    views = {}
    for sport in ['all', *sports]:
        views[sport] = {}
        for sp in spans:
            keep = lambda xs: [x for x in xs if sport in ('all', x['sport']) and (sp['since'] is None or x['date'] >= sp['since'])]
            views[sport][sp['key']] = view(keep(singles), keep(parlays), keep(games), keep(calls), keep(forecasts))
    top = views['all']['all']
    s, best = top['singles'], {c['call']: c for c in top['calls']}
    short = lambda c: dict(won=c['won'], lost=c['lost'], push=c['push'], pending=c['pending'])
    notes = []
    if s['few']:
        notes.append(f"Only {s['graded']} picks are graded so far, too few to judge a return.")
    if top['clv']['note']:
        notes.append('Closing line value: ' + top['clv']['note'])
    if not best['best']['graded']:
        notes.append('No Best Pick has been graded yet. Those are recorded from ' + (when(T.site_date(T.parse_time(log['since']))) if log.get('since') else 'the next refresh') + ' on.')
    return dict(schema_version=1, generated_at=T.iso(at), through=today, since=since, spans=spans, sports=sports, views=views,
                calls_since=T.site_date(T.parse_time(log['since'])) if log.get('since') else None,
                saved_late=sum(T.saved_late(e) for e in ledger), paper=paper(root), backtests=backtests(root), past=read(root, 'benchmarks.json'),
                headline=dict(since=since, through=today, record=short(s), units=s['units'] if s['graded'] else None, roi=None if s['few'] else s['roi'],
                              clv={k: None if top['clv']['few'] and k != 'picks' else top['clv'][k] for k in ('picks', 'avg', 'beat_rate')},
                              calls={k: short(best[k]) for k in ('best', 'lean')}, note=' '.join(notes) or None))


def validate(d: dict) -> None:
    if d.get('schema_version') != 1 or not isinstance(d.get('views'), dict) or 'all' not in d['views'] or not d.get('headline'):
        raise ValueError('Bad performance file')
    for sport, spans in d['views'].items():
        for key, v in spans.items():
            for part in ('markets', 'ranges'):
                if sum(c['picks'] for c in v[part]) != v['singles']['picks']:
                    raise ValueError(f'{sport} {key}: {part} do not add up to the record')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--output', type=Path, default=ROOT / OUT)
    ap.add_argument('--offline', action='store_true', help='accepted for refresh_all; this never uses the network')
    a = ap.parse_args()
    out = build(ROOT)
    validate(out)
    tmp = a.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, separators=(',', ':'), allow_nan=False))
    tmp.replace(a.output)
    s = out['views']['all']['all']['singles']
    print(f"Saved {a.output.name}: {s['won']}-{s['lost']} on {s['graded']} graded picks since {out['since']}.")


if __name__ == '__main__':
    main()
