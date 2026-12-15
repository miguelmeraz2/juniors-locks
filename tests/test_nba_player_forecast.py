"""v0.21.1 NBA player forecast tests (synthetic data; no network).

Run from the project directory:  .venv/bin/python tests/test_nba_player_forecast.py
Checks: (1) end-to-end build on synthetic logs, (2) no look-ahead in features,
(3) exported linear decomposition equals the fitted sklearn pipeline,
(4) the browser module (Node) matches the Python reference.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'model'))
import nba_player_features as F  # noqa: E402
import nba_player_forecast as M  # noqa: E402

TEAMS = ['ATL', 'BOS', 'BKN', 'CHA', 'CHI', 'CLE', 'DAL', 'DEN', 'DET', 'GSW']


def synthetic(seed=7, seasons=(2024, 2025, 2026, 2027), games_per_team=60, partial=24):
    rng = np.random.default_rng(seed)
    players = {}
    skill = {}
    for t in TEAMS:
        for j in range(9):
            pid = f'{t}{j}'
            players[pid] = dict(id=pid, name=f'Player {pid}', team=t, logs=[])
            skill[pid] = (rng.uniform(.3, .7), rng.uniform(8, 36))   # points per minute, minutes
    gid = 0
    for s in seasons:
        day = pd.Timestamp(f'{s - 1}-10-20')
        n = partial if s == seasons[-1] else games_per_team
        for rnd in range(n):
            order = rng.permutation(TEAMS)
            for i in range(0, len(order), 2):
                home, away = order[i], order[i + 1]
                gid += 1
                for team, opp, sep in ((home, away, 'vs.'), (away, home, '@')):
                    for j in range(9):
                        pid = f'{team}{j}'
                        if rng.random() < .08:
                            continue   # missed game
                        rate, mins = skill[pid]
                        m = max(1, rng.normal(mins, 5))
                        pts = rng.poisson(rate * m)
                        fga = max(pts // 2, rng.poisson(m / 3))
                        fg3a = rng.poisson(m / 10)
                        players[pid]['logs'].append(dict(
                            season=s, date=day.strftime('%Y-%m-%d'), game_id=f'002{gid:07d}', team=team,
                            matchup=f'{team} {sep} {opp}', min=float(round(m)), pts=float(pts),
                            reb=float(rng.poisson(m / 6)), ast=float(rng.poisson(m / 9)), stl=float(rng.poisson(.8)),
                            blk=float(rng.poisson(.5)), fg3m=float(min(fg3a, rng.poisson(m / 25))), fga=float(fga),
                            fta=float(rng.poisson(2)), oreb=float(rng.poisson(1)), tov=float(rng.poisson(1.5)),
                            dreb=0.0, fgm=0.0, fg3a=float(fg3a), ftm=0.0))
            day += pd.Timedelta(days=2)
    return dict(generated_at='synthetic', players=list(players.values()))


def test_no_lookahead(data):
    df = F.load_logs(data)
    a = F.add_structural(F.build_features(df))
    cutoff = df['date'].sort_values().iloc[int(len(df) * .7)]
    changed = df.copy()
    later = changed['date'] > cutoff
    changed.loc[later, ['pts', 'min', 'reb']] = changed.loc[later, ['pts', 'min', 'reb']] * 3 + 11
    for name, parts in F.COMBOS.items():
        changed[name] = changed[list(parts)].sum(axis=1)
    b = F.add_structural(F.build_features(changed))
    key = ['player_id', 'game_id']
    a, b = a.set_index(key).sort_index(), b.set_index(key).sort_index()
    early = a['date'] <= cutoff
    cols = sorted(set(c for k in F.BASE_STATS for c in F.feature_columns(k)))
    diff = (a.loc[early, cols].fillna(-999) - b.loc[early, cols].fillna(-999)).abs().to_numpy().max()
    assert diff < 1e-9, f'features on or before cutoff changed when later games changed: {diff}'
    print('PASS no look-ahead: features up to the cutoff are unchanged by later outcomes')


def test_linear_parity(data, result):
    frame, team_state = M.load_frame(data)
    hist = frame[(~frame.is_next) & (frame.prior_games >= F.MIN_PRIOR_GAMES)]
    nxt = frame[frame.is_next & (frame.prior_games >= F.MIN_PRIOR_GAMES)].copy()
    by_id = {p['id']: p for p in result['players']}
    worst = 0.0
    for k in F.BASE_STATS:
        if result['models'][k]['kind'] != 'Ridge':
            continue
        model, _ = M.fit_ridge(hist, k)
        for i, (idx, row) in enumerate(nxt.head(25).iterrows()):
            opp = TEAMS[i % len(TEAMS)]
            home, rest = float(i % 2), float(1 + i % 4)
            x = nxt.loc[[idx]].copy()
            x['home'], x['rest_days'], x['b2b'] = home, rest, float(rest == 1)
            x['opp_pace_factor'] = team_state[opp]['pace_factor']
            if k != 'min':
                f = team_state[opp][f'allowed_{k}_factor']
                x[f'opp_allowed_{k}_factor'] = f
                x['structural_' + k] = x['min_ewm'] * x[f'{k}_rate_ewm'] * min(1.25, max(.8, f))
            expected = max(0.0, float(model.predict(x[F.feature_columns(k)])[0]))
            got = M.project(result, by_id[row.player_id], k, opp, home, rest)
            worst = max(worst, abs(expected - got))
    assert worst < 1e-3, f'exported decomposition differs from sklearn by {worst}'
    print(f'PASS export parity: browser decomposition matches sklearn (max diff {worst:.2e})')


def test_js_parity(result, tmp):
    node = shutil.which('node')
    if not node:
        print('SKIP JS parity: Node.js not installed')
        return
    cases = []
    for i, p in enumerate(result['players'][:30]):
        for k in result['targets']:
            opp = TEAMS[(i + 3) % len(TEAMS)] if i % 5 else None
            home = None if i % 7 == 0 else float(i % 2)
            rest = None if i % 11 == 0 else float(1 + i % 5)
            pred = M.project(result, p, k, opp, home, rest)
            cases.append(dict(i=i, k=k, opp=opp, home=home, rest=rest, pred=pred,
                              q10=M.quantile_of(result['models'][k]['residuals'], pred, .1),
                              q90=M.quantile_of(result['models'][k]['residuals'], pred, .9),
                              over=M.prob_over(result['models'][k]['residuals'], pred, np.floor(pred) + .5)))
    (tmp / 'result.json').write_text(json.dumps(result))
    (tmp / 'cases.json').write_text(json.dumps(cases))
    script = """
const M=require(process.argv[2]),fs=require('fs');
const d=JSON.parse(fs.readFileSync(process.argv[3])),cs=JSON.parse(fs.readFileSync(process.argv[4]));
let worst=0;
for(const c of cs){const p=d.players[c.i];const v=M.project(d,p,c.k,{opp:c.opp,home:c.home,restDays:c.rest});
 const got=[v,M.quantile(d,c.k,v,.1),M.quantile(d,c.k,v,.9),M.probOver(d,c.k,v,Math.floor(v)+.5)];
 const exp=[c.pred,c.q10,c.q90,c.over];got.forEach((g,j)=>{worst=Math.max(worst,Math.abs(g-exp[j]))})}
console.log(worst);"""
    (tmp / 'parity.js').write_text(script)
    out = subprocess.run([node, str(tmp / 'parity.js'), str(ROOT / 'nba_player_model.js'), str(tmp / 'result.json'),
                          str(tmp / 'cases.json')], capture_output=True, text=True, check=True)
    worst = float(out.stdout.strip())
    assert worst < 1e-6, f'JS and Python differ by {worst}'
    print(f'PASS JS parity: {len(cases)} projections/quantiles/probabilities match Python (max diff {worst:.2e})')


def main():
    import tempfile
    data = synthetic()
    test_no_lookahead(data)
    result = M.build(data, gbm=False)
    M.check(result)
    assert result['players'] and set(result['models']) == set(F.TARGETS)
    print(f"PASS build: {len(result['players'])} synthetic active players, models {result['evaluation']['chosen']}")
    test_linear_parity(data, result)
    with tempfile.TemporaryDirectory() as tmp:
        test_js_parity(result, Path(tmp))
    print('All NBA player forecast tests passed (synthetic data).')


if __name__ == '__main__':
    main()
