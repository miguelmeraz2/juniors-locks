"""v0.21.1 NBA individual player forecasting.

Forecasts are conditional on the player recording an appearance.  They are
statistical estimates, not sportsbook lines and not wagering advice.

Protocol (all chronological, no shuffling):
  * Point accuracy: for each test season Y, models are fit on seasons < Y and
    scored on every eligible Y appearance (>= 5 prior recorded appearances).
  * Ridge alpha is chosen inside each fold using the last training season as
    validation; the test season is never used for tuning.
  * Intervals: for each test season Y, fit on seasons < Y-1, estimate residual
    quantiles on Y-1, and check coverage on Y.
  * The production model for each base statistic is the lowest pooled MAE of
    three browser-computable candidates (EWMA, minutes x rate x opponent,
    Ridge).  This choice uses the same historical folds, so reported numbers
    carry a small selection effect.
  * Combination statistics (PRA etc.) are sums of base-statistic forecasts.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nba_player_features as F  # noqa: E402

ROOT = Path(__file__).resolve().parent
VERSION = 'v0.21.1'
PROTOCOL = 'season-forward; >=5 prior appearances; alpha tuned on last training season'
ALPHAS = (1.0, 10.0, 100.0, 1000.0)
CONTEXT = ['home', 'rest_days', 'b2b', 'opp_pace_factor']   # supplied per game by the browser
PRODUCTION_CANDIDATES = ('EWMA', 'Minutes x rate x opponent', 'Ridge')
Q_LEVELS = [round(x, 2) for x in np.arange(.05, .96, .05)]
N_BINS = 8
ROTATION_MINUTES = 20
ACTIVE_DAYS = 30


def ctx_cols(k: str) -> list[str]:
    cols = list(CONTEXT)
    if k != 'min':
        cols += [f'opp_allowed_{k}_factor', 'structural_' + k]
    return cols


def ridge(alpha: float):
    return make_pipeline(SimpleImputer(strategy='mean'), StandardScaler(), Ridge(alpha=alpha))


def fit_ridge(train: pd.DataFrame, k: str):
    """Pick alpha on the last training season, then refit on all training rows."""
    cols = F.feature_columns(k)
    seasons = sorted(train.season.unique())
    alpha = 10.0
    if len(seasons) >= 2:
        inner_tr, inner_va = train[train.season < seasons[-1]], train[train.season == seasons[-1]]
        if len(inner_tr) > 1000 and len(inner_va) > 500:
            scores = {a: np.mean(np.abs(ridge(a).fit(inner_tr[cols], inner_tr[k]).predict(inner_va[cols]) - inner_va[k]))
                      for a in ALPHAS}
            alpha = min(scores, key=scores.get)
    return ridge(alpha).fit(train[cols], train[k]), alpha


def base_predictions(train: pd.DataFrame, test: pd.DataFrame, gbm: bool) -> tuple[dict, dict]:
    """Candidate predictions for each base statistic on the test rows."""
    preds, alphas = {}, {}
    for k in F.BASE_STATS:
        p = {'Last 5': test[f'{k}_l5'].to_numpy(), 'Last 10': test[f'{k}_l10'].to_numpy(),
             'Season (L10 early)': test[f'{k}_season'].where(test.season_games >= 5, test[f'{k}_l10']).to_numpy(),
             'EWMA': test[f'{k}_ewm'].to_numpy()}
        p['Minutes x rate x opponent'] = test[f'structural_{k}'].to_numpy() if k != 'min' else p['EWMA']
        model, alphas[k] = fit_ridge(train, k)
        p['Ridge'] = model.predict(test[F.feature_columns(k)])
        if gbm:
            cols = F.feature_columns(k)
            h = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=100,
                                              l2_regularization=1, random_state=0).fit(train[cols], train[k])
            p['Gradient boosting'] = h.predict(test[cols])
        preds[k] = {n: np.clip(np.asarray(v, float), 0, None) for n, v in p.items()}
    return preds, alphas


def with_combos(preds: dict, test: pd.DataFrame, chooser) -> dict:
    """Combination forecasts: candidate baselines of the combo, plus sums of chosen base forecasts."""
    out = dict(preds)
    for c, parts in F.COMBOS.items():
        out[c] = {'Last 5': test[f'{c}_l5'].to_numpy(), 'Last 10': test[f'{c}_l10'].to_numpy(),
                  'Season (L10 early)': test[f'{c}_season'].where(test.season_games >= 5, test[f'{c}_l10']).to_numpy(),
                  'EWMA': test[f'{c}_ewm'].to_numpy(),
                  'Production (sum of components)': sum(preds[k][chooser(k)] for k in parts)}
    return out


def metrics(pred: np.ndarray, actual: np.ndarray, rotation: np.ndarray) -> dict:
    e = pred - actual
    ok = np.isfinite(e)
    rot = ok & rotation
    return dict(n=int(ok.sum()), mae=float(np.mean(np.abs(e[ok]))), rmse=float(np.sqrt(np.mean(e[ok] ** 2))),
                bias=float(np.mean(e[ok])), rotation_n=int(rot.sum()),
                rotation_mae=float(np.mean(np.abs(e[rot]))) if rot.any() else None)


def residual_table(pred: np.ndarray, actual: np.ndarray) -> dict:
    """Residual quantiles within prediction-quantile bins (heteroscedastic counts)."""
    ok = np.isfinite(pred) & np.isfinite(actual)
    pred, actual = pred[ok], actual[ok]
    edges = np.unique(np.quantile(pred, np.linspace(0, 1, N_BINS + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (pred >= lo) & (pred < hi)
        if m.sum() < 50:
            continue
        rows.append(dict(upper=None if not np.isfinite(hi) else float(hi), n=int(m.sum()),
                         q=[float(v) for v in np.quantile(actual[m] - pred[m], Q_LEVELS)]))
    return dict(levels=Q_LEVELS, bins=rows)


def quantile_of(table: dict, pred: float, level: float) -> float:
    for b in table['bins']:
        if b['upper'] is None or pred < b['upper']:
            return max(0.0, pred + float(np.interp(level, table['levels'], b['q'])))
    b = table['bins'][-1]
    return max(0.0, pred + float(np.interp(level, table['levels'], b['q'])))


def prob_over(table: dict, pred: float, line: float) -> float:
    """P(actual > line) from the binned residual quantile function (clamped to 2.5%-97.5%)."""
    b = next((b for b in table['bins'] if b['upper'] is None or pred < b['upper']), table['bins'][-1])
    q = np.asarray(b['q']) + pred
    if line < q[0]:
        return .975
    if line > q[-1]:
        return .025
    # np.interp needs increasing xp; quantiles are non-decreasing so drop flat steps.
    xs, idx = np.unique(q, return_index=True)
    cdf = float(np.interp(line, xs, np.asarray(table['levels'])[idx]))
    return float(min(.975, max(.025, 1 - cdf)))


def line_calibration(table: dict, pred: np.ndarray, actual: np.ndarray) -> dict:
    """Calibration of P(over) for a half-point line nearest each forecast (not a market line)."""
    ok = np.isfinite(pred) & np.isfinite(actual)
    pred, actual = pred[ok], actual[ok]
    line = np.floor(pred) + .5
    p = np.array([prob_over(table, a, b) for a, b in zip(pred, line)])
    y = (actual > line).astype(float)
    bins = []
    for lo in np.arange(0, 1, .1):
        m = (p >= lo) & (p < lo + .1)
        if m.sum() >= 30:
            bins.append(dict(range=f'{lo:.0%}-{lo + .1:.0%}', n=int(m.sum()), predicted=float(p[m].mean()), observed=float(y[m].mean())))
    base = float(np.mean((y.mean() - y) ** 2))
    return dict(n=int(len(y)), brier=float(np.mean((p - y) ** 2)), climatology_brier=base, bins=bins)


def coverage(table: dict, pred: np.ndarray, actual: np.ndarray) -> dict:
    ok = np.isfinite(pred) & np.isfinite(actual)
    lo80 = np.array([quantile_of(table, p, .10) for p in pred[ok]])
    hi80 = np.array([quantile_of(table, p, .90) for p in pred[ok]])
    lo50 = np.array([quantile_of(table, p, .25) for p in pred[ok]])
    hi50 = np.array([quantile_of(table, p, .75) for p in pred[ok]])
    a = actual[ok]
    return dict(n=int(ok.sum()), coverage_80=float(np.mean((a >= lo80) & (a <= hi80))),
                coverage_50=float(np.mean((a >= lo50) & (a <= hi50))), mean_width_80=float(np.mean(hi80 - lo80)))


def load_frame(players_result: dict) -> tuple[pd.DataFrame, dict]:
    logs = F.load_logs(players_result)
    latest = logs['date'].max()
    current = int(logs['season'].max())
    recent = logs[(logs.season == current) & (logs.date >= latest - pd.Timedelta(days=ACTIVE_DAYS))]
    team_state = F.current_team_state(logs)
    frame = F.append_next_rows(logs, sorted(recent.player_id.unique()))
    frame = F.add_structural(F.build_features(frame, team_state))
    return frame, team_state


def evaluate(hist: pd.DataFrame, gbm: bool = True) -> dict:
    seasons = sorted(hist.season.unique())
    folds, alphas_used, pooled = [], [], {}
    store = {}   # (season) -> (preds, test)
    for y in seasons[1:]:
        train, test = hist[hist.season < y], hist[hist.season == y]
        if len(train) < 2000 or len(test) < 500:
            continue
        preds, alphas = base_predictions(train, test, gbm)
        alphas_used.append(dict(season=int(y), **{k: a for k, a in alphas.items()}))
        store[y] = (preds, test)
        print(f'Evaluated season {y} ({len(test)} appearances)', flush=True)
    if not store:
        raise ValueError('Not enough seasons for chronological evaluation')
    # Choose the production model per base statistic on pooled MAE.
    chosen = {}
    for k in F.BASE_STATS:
        err = {n: [] for n in PRODUCTION_CANDIDATES}
        for preds, test in store.values():
            for n in PRODUCTION_CANDIDATES:
                e = np.abs(preds[k][n] - test[k].to_numpy())
                err[n].append(e[np.isfinite(e)])
        chosen[k] = min(err, key=lambda n: np.mean(np.concatenate(err[n])))
    for y, (preds, test) in store.items():
        full = with_combos(preds, test, chosen.get)
        rot = (test['min_l10'] >= ROTATION_MINUTES).to_numpy()
        for k, cand in full.items():
            for n, p in cand.items():
                m = metrics(p, test[k].to_numpy(float), rot)
                folds.append(dict(target=k, season=int(y), model=n, **m))
                pooled.setdefault((k, n), []).append(m)
    aggregate = []
    for (k, n), ms in pooled.items():
        nn = sum(m['n'] for m in ms)
        rn = sum(m['rotation_n'] for m in ms)
        aggregate.append(dict(target=k, model=n, n=nn,
                              mae=sum(m['mae'] * m['n'] for m in ms) / nn,
                              rmse=math.sqrt(sum(m['rmse'] ** 2 * m['n'] for m in ms) / nn),
                              bias=sum(m['bias'] * m['n'] for m in ms) / nn,
                              rotation_mae=(sum(m['rotation_mae'] * m['rotation_n'] for m in ms if m['rotation_n']) / rn) if rn else None))
    return dict(folds=folds, aggregate=aggregate, chosen=chosen, alphas=alphas_used, seasons=[int(s) for s in store])


def production_pred(train: pd.DataFrame, test: pd.DataFrame, chosen: dict) -> dict:
    preds, _ = base_predictions(train, test, gbm=False)
    out = {k: preds[k][chosen[k]] for k in F.BASE_STATS}
    for c, parts in F.COMBOS.items():
        out[c] = sum(out[k] for k in parts)
    return out


def interval_study(hist: pd.DataFrame, chosen: dict) -> tuple[list, dict]:
    """Nested: train < Y-1, residuals on Y-1, coverage on Y.  Also returns final residual tables."""
    seasons = sorted(hist.season.unique())
    report, latest_tables = [], None
    for y in seasons[2:]:
        tr, ca, te = hist[hist.season < y - 1], hist[hist.season == y - 1], hist[hist.season == y]
        if len(tr) < 2000 or len(ca) < 2000 or len(te) < 500:
            continue
        pc, pt = production_pred(tr, ca, chosen), production_pred(tr, te, chosen)
        for k in F.TARGETS:
            table = residual_table(pc[k], ca[k].to_numpy(float))
            report.append(dict(target=k, season=int(y), calibration_season=int(y - 1), **coverage(table, pt[k], te[k].to_numpy(float)),
                               line_calibration=line_calibration(table, pt[k], te[k].to_numpy(float))))
    # Production tables: out-of-sample residuals of the two most recent folds (train < Y, test Y).
    pieces = {k: ([], []) for k in F.TARGETS}
    for y in seasons[-2:]:
        tr, te = hist[hist.season < y], hist[hist.season == y]
        if len(tr) < 2000 or len(te) < 500:
            continue
        p = production_pred(tr, te, chosen)
        for k in F.TARGETS:
            pieces[k][0].append(p[k]); pieces[k][1].append(te[k].to_numpy(float))
    latest_tables = {k: residual_table(np.concatenate(a), np.concatenate(b)) for k, (a, b) in pieces.items() if a}
    return report, latest_tables


def export_linear(model, cols: list[str], ctx: list[str]) -> dict:
    imp, sc, rg = model.steps[0][1], model.steps[1][1], model.steps[2][1]
    idx = [cols.index(c) for c in ctx]
    return dict(kind='Ridge', alpha=float(rg.alpha), intercept=float(rg.intercept_),
                context=dict(names=ctx, fill=[float(imp.statistics_[i]) for i in idx], mean=[float(sc.mean_[i]) for i in idx],
                             scale=[float(sc.scale_[i]) for i in idx], coef=[float(rg.coef_[i]) for i in idx]))


def player_base(model, cols: list[str], ctx: list[str], row: pd.DataFrame) -> float:
    """Ridge prediction excluding the game-context terms (added in the browser)."""
    imp, sc, rg = model.steps[0][1], model.steps[1][1], model.steps[2][1]
    x = imp.transform(row[cols])[0]
    z = (x - sc.mean_) / sc.scale_
    keep = np.array([c not in ctx for c in cols])
    return float(np.dot(rg.coef_[keep], z[keep]))   # intercept exported separately


def project(result: dict, player: dict, k: str, opp: str | None, home: float | None, rest_days: float | None) -> float:
    """Reference implementation of the browser projection (used by parity tests)."""
    m = result['models'][k]
    if m['kind'] == 'Sum of components':
        return sum(project(result, player, part, opp, home, rest_days) for part in m['parts'])
    team = result['teams'].get(opp) if opp else None
    factor = team.get(f'allowed_{k}_factor') if team else None
    clipped = min(1.25, max(.8, factor)) if factor is not None else 1.0
    if m['kind'] == 'EWMA':
        return max(0.0, player['ewm'][k])
    struct = player['struct'].get(k)
    if m['kind'] == 'Minutes x rate x opponent':
        return max(0.0, (struct if struct is not None else player['ewm'][k]) * (clipped if struct is not None else 1.0))
    rest = None if rest_days is None else min(10.0, float(rest_days))
    values = {'home': home, 'rest_days': rest, 'b2b': None if rest is None else float(rest == 1),
              'opp_pace_factor': team.get('pace_factor') if team else None, f'opp_allowed_{k}_factor': factor,
              'structural_' + k: struct * clipped if struct is not None else None}
    c = m['context']
    total = m['intercept'] + player['base'][k]
    for name, fill, mean, scale, coef in zip(c['names'], c['fill'], c['mean'], c['scale'], c['coef']):
        v = values.get(name)
        total += coef * ((fill if v is None else v) - mean) / scale
    return max(0.0, total)


def fnum(v, nd=3):
    return None if v is None or not np.isfinite(v) else round(float(v), nd)


def build(players_result: dict, gbm: bool = True) -> dict:
    frame, team_state = load_frame(players_result)
    hist = frame[(~frame.is_next) & (frame.prior_games >= F.MIN_PRIOR_GAMES)].copy()
    nxt = frame[frame.is_next & (frame.prior_games >= F.MIN_PRIOR_GAMES)].copy()
    evaluation = evaluate(hist, gbm)
    chosen = evaluation['chosen']
    intervals, tables = interval_study(hist, chosen)
    models = {}
    for k in F.BASE_STATS:
        kind = chosen[k]
        entry = dict(kind=kind, label=F.LABELS[k])
        if kind == 'Ridge':
            model, _ = fit_ridge(hist, k)
            ctx = ctx_cols(k)
            entry.update(export_linear(model, F.feature_columns(k), ctx))
            nxt['base_' + k] = [player_base(model, F.feature_columns(k), ctx, nxt.loc[[i]]) for i in nxt.index]
        entry['residuals'] = tables.get(k)
        models[k] = entry
    for c, parts in F.COMBOS.items():
        models[c] = dict(kind='Sum of components', parts=list(parts), label=F.LABELS[c], residuals=tables.get(c))
    latest = frame.loc[~frame.is_next, 'date'].max()
    players = []
    for r in nxt.itertuples():
        p = dict(id=r.player_id, name=r.name, team=r.team, season=int(r.season), prior_games=int(r.prior_games),
                 season_games=int(r.season_games), games_missed=int(r.games_missed), min_ewm=fnum(r.min_ewm, 2),
                 recent={}, base={}, struct={}, ewm={})
        for k in F.TARGETS:
            p['recent'][k] = [fnum(getattr(r, f'{k}_l5'), 2), fnum(getattr(r, f'{k}_l10'), 2), fnum(getattr(r, f'{k}_season'), 2)]
            p['ewm'][k] = fnum(getattr(r, f'{k}_ewm'), 4)
        for k in F.BASE_STATS:
            if chosen[k] == 'Ridge':
                p['base'][k] = fnum(getattr(r, 'base_' + k), 5)
            if k != 'min':
                p['struct'][k] = fnum(r.min_ewm * getattr(r, f'{k}_rate_ewm'), 5)
        players.append(p)
    last_seen = frame[~frame.is_next].groupby('player_id')['date'].max().dt.strftime('%Y-%m-%d').to_dict()
    for p in players:
        p['last_date'] = last_seen.get(p['id'])
    teams = {t: {kk: (round(v, 5) if isinstance(v, float) else v) for kk, v in s.items()} for t, s in team_state.items()}
    return dict(schema_version=1, model_version=VERSION, generated_at=datetime.now(timezone.utc).isoformat(),
                source_generated_at=players_result.get('generated_at'), data_through=latest.strftime('%Y-%m-%d'),
                current_season=int(frame.season.max()), protocol=PROTOCOL, targets=F.TARGETS, labels=F.LABELS,
                min_prior_games=F.MIN_PRIOR_GAMES, rotation_minutes=ROTATION_MINUTES, active_days=ACTIVE_DAYS,
                evaluation=evaluation, intervals=intervals, models=models, teams=teams,
                players=sorted(players, key=lambda p: p['name'].casefold()),
                note=('Statistical estimates conditional on the player recording an appearance; availability, injuries and '
                      'lineups are not modelled. Last recorded team is not a confirmed roster. Season-forward historical '
                      'evaluation is not prospective validation. Not sportsbook lines or wagering advice.'))


def check(result: dict) -> None:
    """Fail loudly instead of publishing malformed output."""
    if not result['players']:
        raise ValueError('No active players to forecast')
    for k, m in result['models'].items():
        if not m.get('residuals') or not m['residuals']['bins']:
            raise ValueError(f'Missing residual table for {k}')
    json.dumps(result, allow_nan=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--input', type=Path, default=ROOT / 'nba_players_results.json')
    ap.add_argument('--output', type=Path, default=ROOT / 'nba_player_forecast_results.json')
    ap.add_argument('--no-gbm', action='store_true', help='skip the gradient boosting comparison (faster)')
    ap.add_argument('--offline', action='store_true', help='accepted for refresh_all compatibility; no downloads occur')
    a = ap.parse_args()
    if not a.input.exists():
        raise SystemExit(f'{a.input} not found. Run: bash refresh_all.command --only nba-players')
    result = build(json.loads(a.input.read_text()), gbm=not a.no_gbm)
    check(result)
    tmp = a.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, allow_nan=False, separators=(',', ':')))
    tmp.replace(a.output)
    print(f'Saved {a.output} ({len(result["players"])} active players; data through {result["data_through"]})')
    for row in sorted(result['evaluation']['aggregate'], key=lambda r: (r['target'], r['mae'])):
        print(f"{row['target']:5s} {row['model']:32s} MAE {row['mae']:.3f}  n={row['n']}")


if __name__ == '__main__':
    main()
