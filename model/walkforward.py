"""Shared pieces of the NFL, NBA and college game models (v0.21.46).

Weighted ridge regression, opponent-adjusted ratings, and a walk-forward loop: every game is forecast
by a model fitted only on games that finished before that game's week started. The research behind the
settings is in the project files (model-features-2026-12-24/PREREG.md).
"""
import time

import numpy as np


def ridge_fit(X, Y, alpha):
    """Ridge on standardized columns. Returns (mean, scale, coefficients, intercept)."""
    mean, scale = X.mean(0), X.std(0)
    scale[scale < 1e-9] = 1
    Z = (X - mean) / scale
    A = Z.T @ Z
    A[np.diag_indices_from(A)] += alpha
    return mean, scale, np.linalg.solve(A, Z.T @ (Y - Y.mean(0))), Y.mean(0)


def ridge_predict(model, X):
    mean, scale, coef, intercept = model
    return (X - mean) / scale @ coef + intercept


def walk(X, Y, day, season, block, alpha, window, first, mask=None, X_new=None):
    """Out-of-sample predictions, refitted for every block (week) from season `first` on.

    day: whole days, season and block: ints, Y: NaN for games not played. A block is trained on games
    finished before its first day, from its own season and the `window` seasons before it.
    X_new: features to predict with, when they differ from the training ones."""
    out = np.full((len(X), Y.shape[1]), np.nan)
    ok = np.isfinite(Y).all(1)
    if mask is not None:
        ok = ok & mask
    X_new = X if X_new is None else X_new
    for b in np.unique(block[season >= first]):
        test = np.flatnonzero(block == b)
        train = np.flatnonzero((day < day[test].min()) & (season >= season[test[0]] - window) & ok)
        if len(train) >= 150:
            out[test] = ridge_predict(ridge_fit(X[train], Y[train], alpha), X_new[test])
    return out


def ratings(rows, teams, when, half_life, span, shrink):
    """Opponent-adjusted offence and defence before time `when`, from a weighted ridge on team-games.

    rows: columns time, team, opponent, home (1 home, -1 away, 0 neutral), value scored by `team`.
    Returns (offence, defence, average); a good defence is negative. None with too few games."""
    r = rows[(rows[:, 0] < when) & (rows[:, 0] >= when - span)]
    if len(r) < 100:
        return None
    w = .5 ** ((when - r[:, 0]) / half_life)
    n = np.arange(len(r))
    Z = np.zeros((len(r), 2 * teams + 1))
    Z[n, r[:, 1].astype(int)] = 1
    Z[n, teams + r[:, 2].astype(int)] = 1
    Z[:, -1] = r[:, 3]
    average = w @ r[:, 4] / w.sum()
    penalty = np.eye(2 * teams + 1) * shrink
    penalty[-1, -1] = .01
    b = np.linalg.solve((Z * w[:, None]).T @ Z + penalty, (Z * w[:, None]).T @ (r[:, 4] - average))
    return b[:teams], b[teams:2 * teams], float(average)


def logistic(x, won):
    """(intercept, slope) of the chance to win on the predicted margin."""
    X = np.c_[np.ones(len(x)), x]
    b = np.zeros(2)
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30)))
        step = np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X + 1e-6 * np.eye(2), X.T @ (won - p))
        b += step
        if abs(step).max() < 1e-8:
            break
    return float(b[0]), float(b[1])


def win_chance(curve, margin):
    return 1 / (1 + np.exp(-np.clip(curve[0] + curve[1] * np.asarray(margin), -30, 30)))


def again(get, tries: int = 4, wait: float = 5):
    """Run a download, and try again when the server is busy: 5, 10 and 15 seconds apart."""
    for attempt in range(1, tries + 1):
        try:
            return get()
        except OSError as e:   # HTTP errors and timeouts included
            if attempt == tries or getattr(e, 'code', None) in (403, 404):
                raise
            print(f'Download failed ({e}); trying again', flush=True)
            time.sleep(wait * attempt)
