"""v0.21.4 Call of Duty League team model: map-level mode Elo and exact series probabilities.

Forecasts are statistical estimates, not sportsbook lines and not wagering advice.

Model. Each team has an overall rating and one offset per game mode (Hardpoint,
Search & Destroy, Control/Overload, ...). The probability of winning a map is
  p = 1 / (1 + 10^(-scale * (overall_diff + mode_diff) / 400)).
Series probabilities (win, exact map score, goes the distance, -1.5 maps) are
computed exactly from the map probabilities in the season's mode order, with a
small dynamic program. Ratings update after each match from every map result
(optionally weighted by how dominant the map score was). At the first match of
a new season every rating is shrunk toward zero by `regress`, because CDL titles
and rosters change between seasons.

Protocol (chronological, no shuffling).
  * Every match is forecast from ratings built only on matches with an earlier
    start time; matches that share a start time share the same pre-state.
  * Season-forward nested tuning: for test season Y, each candidate's settings
    are chosen by map log loss over seasons first+1 .. Y-1 (the first season is
    a burn-in and never scored). The test season is never used for tuning.
  * The production candidate is the lowest pooled test-season map log loss. That
    choice uses the same folds, so reported numbers carry a small selection effect.
  * Series formats (mode order, best-of) come from each season's own completed
    full-length series. Formats are announced before a season, so this uses no
    outcome information.
"""
from __future__ import annotations

import argparse
import re
import itertools
import json
import math
import pathlib
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cdl_data as D  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / 'cdl_results.json'
VERSION = 'v0.21.4'
SCHEMA = 1
CANDIDATES = {
    'Team Elo': dict(k=(12, 20, 32, 48), km=(0,), regress=(.25, .5, .75), scale=(.7, 1.0, 1.3), margin=(0,)),
    'Mode Elo': dict(k=(12, 20, 32, 48), km=(8, 16, 24), regress=(.25, .5, .75), scale=(.7, 1.0, 1.3), margin=(0,)),
    'Mode Elo + margin': dict(k=(12, 20, 32, 48), km=(8, 16, 24), regress=(.25, .5, .75), scale=(.7, 1.0, 1.3), margin=(1,)),
}
EPS = 1e-6
MIN_TEST_MATCHES = 20


# ---------------------------------------------------------------- core math (mirrored in cdl_model.js)
def map_prob(params, a, b, mode):
    d = (a['overall'] - b['overall']) + (a['modes'].get(mode, 0.0) - b['modes'].get(mode, 0.0))
    return 1.0 / (1.0 + 10 ** (-params['scale'] * d / 400.0))


def series_dist(probs, best_of):
    """Exact distribution of final series scores. probs[k] = P(team1 wins map k+1)."""
    need = (best_of + 1) // 2
    if len(probs) < best_of:
        probs = list(probs) + [probs[-1]] * (best_of - len(probs))
    dist, frontier = {}, {(0, 0): 1.0}
    while frontier:
        nxt = defaultdict(float)
        for (i, j), pr in frontier.items():
            p = probs[i + j]
            for (ii, jj), q in (((i + 1, j), p), ((i, j + 1), 1 - p)):
                if ii == need or jj == need:
                    dist[(ii, jj)] = dist.get((ii, jj), 0.0) + pr * q
                else:
                    nxt[(ii, jj)] += pr * q
        frontier = nxt
    win = sum(v for (i, j), v in dist.items() if i == need)
    full = sum(v for (i, j), v in dist.items() if i + j == best_of)
    cover = sum(v for (i, j), v in dist.items() if i == need and i - j >= 2)   # team1 -1.5 maps
    return dict(p_win=win, p_full=full, p_cover15=cover,
                scores={f'{i}-{j}': v for (i, j), v in sorted(dist.items(), key=lambda x: (-x[0][0], x[0][1]))})


def pregame(state, params, team, season):
    """Rating as seen before a match in `season`; applies the off-season shrink lazily."""
    r = state.get(team)
    if r is None:
        return {'overall': 0.0, 'modes': {}, 'season': season, 'new': True}
    if r['season'] < season:
        f = 1.0 - params['regress']
        return {'overall': r['overall'] * f, 'modes': {m: v * f for m, v in r['modes'].items()}, 'season': season}
    return r


# ---------------------------------------------------------------- formats
def season_formats(matches):
    """{season: {best_of: [mode, ...]}} from completed full-length series."""
    seq = defaultdict(Counter)
    for m in matches:
        if m['finished'] and len(m['maps']) == m['best_of']:
            seq[(m['season'], m['best_of'])][tuple(x['mode'] for x in m['maps'])] += 1
    out = defaultdict(dict)
    for (s, bo), c in seq.items():
        out[s][bo] = list(c.most_common(1)[0][0])
    return dict(out)


def format_for(formats, season, best_of):
    """Season format; else a shorter/longer format of that season extended cyclically; else latest season."""
    for s in [season] + sorted((x for x in formats if x < season), reverse=True) + sorted(x for x in formats if x > season):
        f = formats.get(s, {})
        if best_of in f:
            return f[best_of], s == season
        if f:
            base = f[max(f)]
            return [base[i % len(base)] for i in range(best_of)], False
    return ['Map'] * best_of, False


def match_modes(m, formats):
    fmt, _ = format_for(formats, m['season'], m['best_of'])
    played = [x['mode'] for x in m['maps']]
    return played + fmt[len(played):]


# ---------------------------------------------------------------- one sequential run
def run(matches, params, formats, record=True):
    """Online pass. Returns (final state, per-match pregame predictions)."""
    state, preds = {}, []
    groups = itertools.groupby([m for m in matches if m['finished']], key=lambda m: m['date'])
    for _, group in groups:
        group = list(group)
        updates = []
        for m in group:
            s = m['season']
            a, b = pregame(state, params, m['team1'], s), pregame(state, params, m['team2'], s)
            modes = match_modes(m, formats)
            probs = [map_prob(params, a, b, md) for md in modes]
            if record:
                ser = series_dist(probs, m['best_of'])
                preds.append(dict(m=m, probs=probs[:len(m['maps'])], series=ser,
                                  new=bool(a.get('new') or b.get('new'))))
            delta_o, delta_m = 0.0, defaultdict(float)
            for x, p in zip(m['maps'], probs):
                y = 1.0 if x['winner'] == 1 else 0.0
                w = 1.0
                if params['margin'] and x['score1'] is not None and x['score2'] is not None and max(x['score1'], x['score2']) > 0:
                    w += params['margin'] * abs(x['score1'] - x['score2']) / max(x['score1'], x['score2'])
                delta_o += w * (y - p)
                delta_m[x['mode']] += w * (y - p)
            updates.append((m, a, b, delta_o, delta_m))
        for m, a, b, delta_o, delta_m in updates:
            for team, r, sign in ((m['team1'], a, 1), (m['team2'], b, -1)):
                new = {'overall': r['overall'] + sign * params['k'] * delta_o,
                       'modes': dict(r['modes']), 'season': m['season']}
                for md, dv in delta_m.items():
                    new['modes'][md] = new['modes'].get(md, 0.0) + sign * params['km'] * dv
                new['last_date'] = m['date']
                state[team] = new
    return state, preds


def metrics(preds):
    if not preds:
        return None
    ll = br = acc = n = 0
    for p in preds:
        for x, q in zip(p['m']['maps'], p['probs']):
            y = 1 if x['winner'] == 1 else 0
            q = min(max(q, EPS), 1 - EPS)
            ll -= y * math.log(q) + (1 - y) * math.log(1 - q); br += (q - y) ** 2
            acc += (q > .5) == (y == 1) if q != .5 else .5; n += 1
    sll = sbr = sacc = full_br = 0
    for p in preds:
        y = 1 if p['m']['series1'] > p['m']['series2'] else 0
        q = min(max(p['series']['p_win'], EPS), 1 - EPS)
        sll -= y * math.log(q) + (1 - y) * math.log(1 - q); sbr += (q - y) ** 2
        sacc += (q > .5) == (y == 1) if q != .5 else .5
        full_br += (p['series']['p_full'] - (len(p['m']['maps']) == p['m']['best_of'])) ** 2
    k = len(preds)
    return dict(maps=n, map_log_loss=ll / n, map_brier=br / n, map_accuracy=acc / n,
                series=k, series_log_loss=sll / k, series_brier=sbr / k, series_accuracy=sacc / k,
                full_length_brier=full_br / k)


def grid(spec):
    keys = list(spec)
    for vals in itertools.product(*(spec[k] for k in keys)):
        yield dict(zip(keys, vals))


def map_ll_by_season(preds):
    out = defaultdict(lambda: [0.0, 0])
    for p in preds:
        for x, q in zip(p['m']['maps'], p['probs']):
            y = 1 if x['winner'] == 1 else 0
            q = min(max(q, EPS), 1 - EPS)
            out[p['m']['season']][0] -= y * math.log(q) + (1 - y) * math.log(1 - q)
            out[p['m']['season']][1] += 1
    return out


def evaluate(matches, formats, log=print):
    finished = [m for m in matches if m['finished']]
    seasons = sorted({m['season'] for m in finished})
    counts = Counter(m['season'] for m in finished)
    if len(seasons) < 3:
        raise ValueError(f'Need at least 3 seasons of completed matches (burn-in, tuning, test); have {seasons}. '
                         'See the parse summary above; for raw samples run: bash refresh_cdl.command --offline --diagnose')
    burn = seasons[0]
    tests = [s for s in seasons[2:] if counts[s] >= MIN_TEST_MATCHES]
    runs = {}
    for name, spec in CANDIDATES.items():
        for params in grid(spec):
            _, preds = run(matches, params, formats)
            runs[(name, tuple(sorted(params.items())))] = (params, preds, map_ll_by_season(preds))
    log(f'Ran {len(runs)} candidate settings over {len(finished)} matches')

    def choose(name, seasons_used):
        best = None
        for (n, _), (params, preds, ll) in runs.items():
            if n != name:
                continue
            tot = sum(ll[s][0] for s in seasons_used); cnt = sum(ll[s][1] for s in seasons_used)
            score = tot / cnt if cnt else math.inf
            if best is None or score < best[0]:
                best = (score, params, preds)
        return best

    folds, oos = [], defaultdict(list)
    coin = {'k': 0, 'km': 0, 'regress': 0, 'scale': 1, 'margin': 0}
    _, coin_preds = run(matches, coin, formats)
    for y in tests:
        tune = [s for s in seasons if burn < s < y]
        row = {'season': y}
        for name in CANDIDATES:
            _, params, preds = choose(name, tune)
            test = [p for p in preds if p['m']['season'] == y]
            oos[name] += test
            row[name] = dict(metrics(test), params=params, tuned_on=tune)
        test = [p for p in coin_preds if p['m']['season'] == y]
        oos['Coin flip'] += test
        row['Coin flip'] = metrics(test)
        folds.append(row)
    pooled = {name: metrics(v) for name, v in oos.items()}
    elo_names = list(CANDIDATES)
    chosen = min(elo_names, key=lambda n: pooled[n]['map_log_loss'])
    _, prod_params, _ = choose(chosen, [s for s in seasons if s > burn])
    return dict(burn_in=burn, test_seasons=tests, folds=folds, pooled=pooled, chosen=chosen,
                params=prod_params, oos=oos[chosen], tuned_on=[s for s in seasons if s > burn])


def calibration(preds, bins=(.5, .55, .6, .65, .7, .75, .8, .9, 1.0001)):
    rows = []
    for lo, hi in zip(bins, bins[1:]):
        sel = []
        for p in preds:
            q = p['series']['p_win']; y = p['m']['series1'] > p['m']['series2']
            fav_q, fav_y = (q, y) if q >= .5 else (1 - q, not y)
            if lo <= fav_q < hi:
                sel.append((fav_q, fav_y))
        if sel:
            rows.append(dict(bin=f'{round(lo * 100)}–{min(100, round(hi * 100))}%', n=len(sel),
                             predicted=sum(q for q, _ in sel) / len(sel), observed=sum(y for _, y in sel) / len(sel)))
    return rows


def forecast(state, params, formats, team1, team2, season, best_of=5, modes=None):
    a, b = pregame(state, params, team1, season), pregame(state, params, team2, season)
    if modes is None:
        modes, _ = format_for(formats, season, best_of)
    probs = [map_prob(params, a, b, md) for md in modes]
    return dict(map_probs=probs, modes=modes, **series_dist(probs, best_of))


def r4(x):
    return round(x, 4) if isinstance(x, float) else x


def build(matches, log=print):
    finished = [m for m in matches if m['finished']]
    if not finished:
        raise ValueError('No completed CDL matches with map results')
    formats = season_formats(matches)
    ev = evaluate(matches, formats, log)
    params = ev['params']
    state, preds = run(matches, params, formats)
    through = max(m['date'] for m in finished)
    latest = max(m['season'] for m in finished)
    upcoming = []
    for m in matches:
        if m['finished'] or m['date'] <= through:
            continue
        f = forecast(state, params, formats, m['team1'], m['team2'], m['season'], m['best_of'])
        upcoming.append(dict(match_id=m['match_id'], date=m['date'], season=m['season'], event=m['event'],
                             team1=m['team1'], team2=m['team2'], best_of=m['best_of'],
                             format_from_season=format_for(formats, m['season'], m['best_of'])[1],
                             new_team=[t for t in (m['team1'], m['team2']) if t not in state],
                             python_forecast={k: (r4(v) if not isinstance(v, (list, dict)) else v) for k, v in f.items()}))
    # Team table: this season's record and current ratings.
    rec = defaultdict(lambda: dict(series_w=0, series_l=0, modes=defaultdict(lambda: [0, 0])))
    for m in finished:
        if m['season'] != latest:
            continue
        w1 = m['series1'] > m['series2']
        rec[m['team1']]['series_w' if w1 else 'series_l'] += 1
        rec[m['team2']]['series_l' if w1 else 'series_w'] += 1
        for x in m['maps']:
            rec[m['team1']]['modes'][x['mode']][0 if x['winner'] == 1 else 1] += 1
            rec[m['team2']]['modes'][x['mode']][0 if x['winner'] == 2 else 1] += 1
    fmt_latest, _ = format_for(formats, latest, 5)
    avg = {'overall': 0.0, 'modes': {}, 'season': latest}
    # League franchises: teams in league-stage matches (not invitationals, minors or challenger brackets). Other teams keep their ratings for forecasts but are left out of the power table.
    league_re = re.compile(r'/Season_\d+/(Stage_\d+|Regular_Season|Playoffs)#')
    league = set()
    for season in (latest, latest - 1):  # the current season's league teams once it has league matches
        league = {t for m in matches if m['season'] == season and league_re.search(m.get('match_id', ''))
                  for t in (m['team1'], m['team2'])}
        if league:
            break
    teams = []
    for t, r in sorted(state.items()):
        if r['season'] < latest - 1 or (league and t not in league):
            continue
        cur = pregame(state, params, t, latest)
        probs = [map_prob(params, cur, avg, md) for md in fmt_latest]
        teams.append(dict(team=t, overall=r4(r['overall']), modes={k: r4(v) for k, v in r['modes'].items()},
                          season=r['season'], last_date=r['last_date'], active=r['season'] == latest,
                          vs_average_bo5=r4(series_dist(probs, 5)['p_win']),
                          record={'series': [rec[t]['series_w'], rec[t]['series_l']],
                                  'maps': {k: v for k, v in rec[t]['modes'].items()}}))
    recent = []
    for p in sorted(ev['oos'] + [q for q in preds if q['m']['season'] not in ev['test_seasons']], key=lambda p: p['m']['date'])[-60:]:
        m = p['m']
        recent.append(dict(date=m['date'], event=m['event'], team1=m['team1'], team2=m['team2'], best_of=m['best_of'],
                           score=[m['series1'], m['series2']], p_win1=r4(p['series']['p_win']),
                           out_of_sample=m['season'] in ev['test_seasons'],
                           maps=[dict(mode=x['mode'], map=x['map'], score=[x['score1'], x['score2']], winner=x['winner'], p1=r4(q))
                                 for x, q in zip(m['maps'], p['probs'])]))
    seasons = sorted({m['season'] for m in matches})
    coverage = [dict(season=s, matches=sum(1 for m in finished if m['season'] == s),
                     maps=sum(len(m['maps']) for m in finished if m['season'] == s),
                     upcoming=sum(1 for m in matches if not m['finished'] and m['season'] == s),
                     latest_date=max((m['date'] for m in finished if m['season'] == s), default=None)) for s in seasons]
    return dict(
        schema_version=SCHEMA, version=VERSION, generated_at=datetime.now(timezone.utc).isoformat(),
        source='Liquipedia Call of Duty wiki (CC-BY-SA 3.0) via the MediaWiki API, or a user-supplied CSV',
        note='Team model only. Forecasts assume the listed teams play; roster changes, substitutes and map vetoes are not modelled.',
        data_through=through, latest_season=latest, matches=len(finished), maps=sum(len(m['maps']) for m in finished),
        modes=sorted({x['mode'] for m in finished for x in m['maps']}), formats={str(k): {str(b): f for b, f in v.items()} for k, v in formats.items()},
        params=params, model=ev['chosen'], coverage=coverage, teams=teams, upcoming=upcoming, recent=recent,
        ratings={t: dict(overall=r['overall'], modes=r['modes'], season=r['season']) for t, r in state.items()},
        evaluation=dict(protocol='season-forward nested tuning; first season is burn-in; map log loss selects settings',
                        burn_in=ev['burn_in'], test_seasons=ev['test_seasons'], chosen=ev['chosen'],
                        pooled={k: {kk: r4(vv) for kk, vv in v.items()} for k, v in ev['pooled'].items()},
                        folds=[{k: ({kk: (r4(vv) if not isinstance(vv, (dict, list)) else vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
                                for k, v in f.items()} for f in ev['folds']],
                        calibration=[{k: r4(v) for k, v in c.items()} for c in calibration(ev['oos'])]),
    )


def write(result, path=OUT):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, allow_nan=False, separators=(',', ':')))
    tmp.replace(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--offline', action='store_true', help='use cached Liquipedia pages only')
    ap.add_argument('--refresh', action='store_true', help='re-download past seasons too')
    ap.add_argument('--season', type=int, nargs='+', help='season end years (default: current season and five before)')
    ap.add_argument('--csv', help='use a map-level CSV instead of Liquipedia (see README for columns)')
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--diagnose', action='store_true', help='also print one raw wikitext sample per skip reason')
    a = ap.parse_args(argv)
    if a.csv:
        matches = D.read_csv(a.csv)
    else:
        cur = D.current_season()
        seasons = a.season or list(range(cur - 5, cur + 1))
        report = {}
        matches = D.matches_from_pages(D.fetch(seasons, offline=a.offline, refresh=a.refresh), report=report)
        print(D.summary(report, samples=a.diagnose))
    result = build(matches)
    write(result, pathlib.Path(a.out))
    e = result['evaluation']
    print(f'CDL: {result["matches"]} matches / {result["maps"]} maps through {result["data_through"]}; '
          f'model {e["chosen"]}; pooled map log loss {e["pooled"][e["chosen"]]["map_log_loss"]} '
          f'(coin flip {e["pooled"]["Coin flip"]["map_log_loss"]}); {len(result["upcoming"])} upcoming')


if __name__ == '__main__':
    main()
