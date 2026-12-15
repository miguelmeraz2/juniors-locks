"""v0.21.12 confidence tiers: the backtest evidence behind Strong / Lean / Pass.

Writes model/confidence.json, which confidence.js reads to tag each game's model
outlook. A tier is only as strong as the backtest behind it:

  Only game bets priced -150 to +400 (Kalshi ask 20c to 60c) count.
  Strong  the best such bet clears Kalshi after
          fees by at least 1c, AND a backtest bucket at that edge size made money with
          its 95% interval above zero on 100+ bets.
  Lean    the bet clears Kalshi after fees by at least 1c, but the backtest at that edge
          size cannot tell it from zero (or there is no backtest yet).
  Pass    nothing priced -150 or better clears Kalshi by 1c after fees, the game is
          flagged, or the backtest at that edge size lost money with its 95% interval
          below zero.

Sources:
  NBA   model/nba_kalshi_backtest.json (read here, so a new backtest updates the tiers).
  NFL   project backtest of Dec 14-15 2026 (model-tuning-2026-12-14/REPORT.md): settled
        Kalshi markets, 2026 weeks 6-14, refit weekly, taker fees, buying at the ask.
  CDL   project backtest of Dec 13 2026 (cdl-backtest/BACKTEST_kalshi_vs_model.md):
        277 matched CDL matches, flat $1 bets at the ask with fees, bootstrap CIs.
  NCAAF no Kalshi backtest yet, so no college football pick can be Strong.

Run: python3 model/confidence.py   (also re-checked by tests/test_confidence.py)
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'confidence.json'

MAX_PRICE = 0.60      # -150 American odds; nothing priced above this gets a tier
MIN_PRICE = 0.20      # +400; long shots are left out: the NFL backtest found the model's
                      # 5-20% tails hit less often than stated, and a 1c tick is a big move there
MIN_EDGE = 0.01       # 1c after fees; smaller gaps are inside a price tick
STRONG_MIN_BETS = 100
Z = 1.96

NFL_TEAM = dict(
    kinds=['spread', 'total', 'moneyline'],
    summary=('2026 weeks 6-14, 4,489 settled Kalshi sides, totals and moneylines: Kalshi was more '
             'accurate than the model (log loss 0.574 vs 0.579). Betting the model-plus-Kalshi '
             'blend, refit weekly, returned between -6% and +1% at every edge size, and every '
             '95% interval included zero.'),
    source='model-tuning-2026-12-14/REPORT.md (Dec 15 follow-up)',
    buckets=[dict(min_edge=0.0, bets=None, roi=None, lo=-0.06, hi=0.01, note='blend, refit weekly')],
)
NFL_PROP = dict(
    kinds=['prop'],
    summary=('2026 weeks 6-14, 11,471 settled receptions and receiving-yards markets: the site\'s '
             'prop picks returned -4% (95% interval -12% to +4%). No edge threshold was profitable.'),
    source='model-tuning-2026-12-14/REPORT.md',
    buckets=[dict(min_edge=0.0, bets=None, roi=-0.04, lo=-0.12, hi=0.04)],
)
CDL = dict(
    kinds=['moneyline'],
    summary=('277 CDL matches vs Kalshi\'s pre-match price: Kalshi was more accurate (log loss 0.545 '
             'vs 0.608). Betting the model\'s edges lost money, and the bigger the disagreement, '
             'the worse: edges over 5 points lost 29% on 139 bets.'),
    source='cdl-backtest/BACKTEST_kalshi_vs_model.md',
    buckets=[
        dict(min_edge=0.0, bets=238, roi=-0.051, lo=-0.28, hi=0.21),
        dict(min_edge=0.03, bets=183, roi=-0.102, lo=-0.37, hi=0.23),
        dict(min_edge=0.05, bets=139, roi=-0.288, lo=-0.51, hi=-0.03),
        dict(min_edge=0.08, bets=108, roi=-0.311, lo=-0.58, hi=0.03),
        dict(min_edge=0.10, bets=90, roi=-0.411, lo=-0.65, hi=-0.12),
    ],
)
CFB = dict(
    kinds=['spread', 'total', 'moneyline'],
    summary=('No Kalshi backtest for college football yet, so a pick here can be Lean at most.'),
    source='model/cfb_picks.py (no line or Kalshi backtest)',
    buckets=[],
)


def nba(path: Path = HERE / 'nba_kalshi_backtest.json') -> dict:
    try:
        b = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(kinds=['spread', 'total', 'moneyline'], buckets=[], source=path.name,
                    summary='NBA backtest file missing, so a pick here can be Lean at most.')
    buckets = []
    for x in b.get('model_alone_bets') or []:
        roi, se = x.get('roi'), x.get('roi_se')
        if roi is None or se is None:
            continue
        buckets.append(dict(min_edge=x['min_edge'], bets=x['bets'], roi=round(roi, 4),
                            lo=round(roi - Z * se, 4), hi=round(roi + Z * se, 4)))
    m, k = b.get('model') or {}, b.get('kalshi') or {}
    first = buckets[0] if buckets else None
    summary = (f"{b.get('games', 0):,} NBA games ({b.get('first')} to {b.get('last')}): Kalshi was more accurate "
               f"(Brier {k.get('brier')} vs {m.get('brier')} for the model), so the site gives the model "
               f"weight {b.get('w', 0)}.")
    if first:
        summary += (f" Betting every model edge returned {first['roi']:+.1%} on {first['bets']} bets "
                    f"(95% interval {first['lo']:+.1%} to {first['hi']:+.1%}).")
    return dict(kinds=['spread', 'total', 'moneyline'], buckets=buckets, summary=summary,
                source='model/nba_kalshi_backtest.json')


def build() -> dict:
    return dict(
        schema_version=1,
        rules=dict(max_price=MAX_PRICE, min_price=MIN_PRICE, min_edge=MIN_EDGE, strong_min_bets=STRONG_MIN_BETS,
                   text=('Only spreads, totals and moneylines priced between -150 and +400 count. Strong: the best one clears Kalshi after fees by 1c or more '
                         'and backtested bets at that edge size made money (95% interval above zero, 100+ bets). '
                         'Lean: it clears Kalshi by 1c or more but the backtest cannot tell it from luck. '
                         'Pass: nothing at -150 or better clears Kalshi, the game is flagged, or backtested '
                         'bets at that edge size lost money.')),
        sports=dict(NFL=[NFL_TEAM, NFL_PROP], NBA=[nba()], NCAAF=[CFB], CDL=[CDL]),
    )


def bucket_for(ev: dict, edge: float):
    best = None
    for b in ev.get('buckets') or []:
        if edge + 1e-9 >= b['min_edge'] and (best is None or b['min_edge'] > best['min_edge']):
            best = b
    return best


def tier(conf: dict, sport: str, kind: str, ask, edge, flagged: bool = False) -> str:
    """Python mirror of confidence.js tier(), used by the tests."""
    r = conf['rules']
    if flagged or ask is None or edge is None or ask > r['max_price'] or ask < r.get('min_price', 0) or edge < r['min_edge']:
        return 'pass'
    ev = next((e for e in conf['sports'].get(sport, []) if kind in e['kinds']), None)
    b = bucket_for(ev, edge) if ev else None
    if b is None:
        return 'lean'
    if b['hi'] < 0:
        return 'pass'
    if b['lo'] > 0 and (b.get('bets') or 0) >= r['strong_min_bets']:
        return 'strong'
    return 'lean'


def main() -> None:
    OUT.write_text(json.dumps(build(), indent=1) + '\n', encoding='utf-8')
    print('wrote', OUT)


if __name__ == '__main__':
    main()
