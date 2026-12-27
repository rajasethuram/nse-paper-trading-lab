"""Is a result real or luck? Bailey & Lopez de Prado methods from the reference notes, plus Varsity risk stats.

- psr: Probabilistic Sharpe Ratio - chance the true Sharpe beats a benchmark, given skew/kurtosis and length.
- dsr: Deflated Sharpe Ratio - PSR against the best Sharpe you'd expect from N tries of pure noise.
- pbo: Probability of Backtest Overfitting via combinatorially symmetric cross-validation (CSCV).
- var_cvar: historical 95% VaR and CVaR (Varsity module 9).
- kelly: Kelly % = W - (1 - W) / R (use only with a proven edge; we show half-Kelly).
- walk_forward: split a time-ordered result into consecutive folds; an edge should hold in most of them,
  not come from one lucky stretch (idea borrowed from HKUDS/Vibe-Trading's validation suite).
- monte_carlo: reshuffle / resample the trade order many times to see how deep the drawdown and how bad the
  total could have been with the same trades in a different order.
- decay: compare the most recent trades with the earlier ones; flags an edge that is fading.
Sharpe here is per period (per trade or per day), not annualised.
"""
from __future__ import annotations

import itertools
import math
from statistics import NormalDist

import numpy as np
import pandas as pd

EULER = 0.5772156649
norm = NormalDist()                      # no scipy: the phone does not have it


def _skew_kurt(r: np.ndarray) -> tuple[float, float]:
    """Skewness and (non-excess) kurtosis, population form: the same numbers as scipy.stats' defaults."""
    d = r - r.mean()
    m2 = float((d ** 2).mean())
    if m2 <= 0:
        return float("nan"), float("nan")
    return float((d ** 3).mean()) / m2 ** 1.5, float((d ** 4).mean()) / m2 ** 2


def sharpe(r: np.ndarray) -> float:
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    return float(r.mean() / r.std(ddof=1)) if len(r) > 1 and r.std(ddof=1) > 0 else float("nan")


def psr(r: np.ndarray, sr_star: float = 0.0) -> float:
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    n = len(r)
    if n < 3:
        return float("nan")
    sr = sharpe(r)
    g3, g4 = _skew_kurt(r)
    den = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr * sr))
    return float(norm.cdf((sr - sr_star) * math.sqrt(n - 1) / den))


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """Best Sharpe expected from n_trials of zero-edge strategies whose Sharpes have variance var_sr."""
    if n_trials < 2 or var_sr <= 0:
        return 0.0
    return math.sqrt(var_sr) * ((1 - EULER) * norm.inv_cdf(1 - 1 / n_trials)
                                + EULER * norm.inv_cdf(1 - 1 / (n_trials * math.e)))


def dsr(r: np.ndarray, n_trials: int, var_sr: float | None = None) -> dict:
    """Deflated Sharpe. var_sr: variance of the Sharpe ratios of all tried variants (default: 1/n approx)."""
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    if var_sr is None:
        var_sr = 1.0 / max(len(r) - 1, 1)
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return {"sharpe": round(sharpe(r), 4), "n": int(len(r)), "trials": n_trials, "sr0": round(sr0, 4),
            "psr0": round(psr(r, 0.0), 4), "dsr": round(psr(r, sr0), 4),
            "verdict": "likely real (DSR >= 0.95)" if psr(r, sr0) >= 0.95 else "could be luck (DSR < 0.95)"}


def pbo(perf: pd.DataFrame, n_splits: int = 16) -> dict:
    """CSCV. perf: rows = periods (e.g. days), columns = strategy variants, values = returns.

    For every half/half split of the blocks: pick the best variant in-sample, see where it ranks out of sample.
    PBO = share of splits where the in-sample winner lands in the bottom half out of sample.
    """
    m = perf.dropna(how="all").fillna(0.0).to_numpy()
    t, k = m.shape
    if k < 2 or t < n_splits * 2:
        return {"error": f"need >= 2 variants and >= {n_splits * 2} periods (have {k}, {t})"}
    blocks = np.array_split(np.arange(t), n_splits)
    lambdas = []
    for is_idx in itertools.combinations(range(n_splits), n_splits // 2):
        ins = np.concatenate([blocks[i] for i in is_idx])
        oos = np.concatenate([blocks[i] for i in range(n_splits) if i not in is_idx])
        sr_is = m[ins].mean(0) / (m[ins].std(0, ddof=1) + 1e-12)
        sr_oos = m[oos].mean(0) / (m[oos].std(0, ddof=1) + 1e-12)
        best = int(np.argmax(sr_is))
        rank = (sr_oos < sr_oos[best]).sum() + 0.5 * ((sr_oos == sr_oos[best]).sum() - 1)
        w = (rank + 1) / (k + 1)
        lambdas.append(math.log(w / (1 - w)))
    lam = np.array(lambdas)
    p = float((lam <= 0).mean())
    return {"pbo": round(p, 4), "splits": len(lam), "variants": k, "periods": t,
            "verdict": "low overfitting risk (PBO < 0.2)" if p < 0.2 else
            ("moderate (0.2-0.5)" if p < 0.5 else "likely overfit (PBO >= 0.5)")}


def var_cvar(returns: np.ndarray, level: float = 0.95) -> dict:
    r = np.sort(np.asarray(returns, dtype=float)[~np.isnan(returns)])
    if len(r) < 20:
        return {"var": None, "cvar": None, "n": len(r)}
    cut = int(math.floor((1 - level) * len(r)))
    return {"var": round(float(r[cut]), 5), "cvar": round(float(r[:max(cut, 1)].mean()), 5), "n": len(r)}


def kelly(win_rate: float, avg_win: float, avg_loss: float) -> dict:
    if not avg_loss or avg_loss <= 0 or win_rate is None:
        return {"kelly": None, "half_kelly": None}
    rr = avg_win / avg_loss
    k = win_rate - (1 - win_rate) / rr if rr > 0 else -1
    return {"kelly": round(k, 4), "half_kelly": round(max(k, 0) / 2, 4),
            "note": "no edge: do not size up" if k <= 0 else "use half or less, only after 30+ trades"}


def walk_forward(r: np.ndarray, n_folds: int = 5, min_per_fold: int = 5) -> dict:
    """Consecutive, non-overlapping folds of a time-ordered return series (per trade or per period).

    Reports each fold's mean and Sharpe and the share of folds with a positive mean. A real edge is positive
    in most folds; a lucky one is carried by one or two.
    """
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    n_folds = min(n_folds, len(r) // max(min_per_fold, 1))
    if n_folds < 2:
        return {"error": f"need >= {2 * min_per_fold} values (have {len(r)})"}
    folds = []
    for i, f in enumerate(np.array_split(r, n_folds)):
        folds.append({"fold": i + 1, "n": int(len(f)), "mean": round(float(f.mean()), 5),
                      "sharpe": round(sharpe(f), 4) if len(f) > 1 else None})
    pos = sum(f["mean"] > 0 for f in folds) / n_folds
    return {"folds": folds, "n_folds": n_folds, "positive_share": round(pos, 3),
            "worst_fold_mean": min(f["mean"] for f in folds),
            "verdict": "consistent (>= 80% of folds positive)" if pos >= 0.8 else
            ("mixed (50-80%)" if pos >= 0.5 else "inconsistent (< 50% of folds positive)")}


def max_drawdown(r: np.ndarray) -> float:
    """Deepest fall of the running sum (additive: R units or simple returns), as a negative number or 0."""
    eq = np.cumsum(np.asarray(r, dtype=float))
    if not len(eq):
        return 0.0
    peak = np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:]   # the start (0) counts as a peak
    return float(min(0.0, (eq - peak).min()))


def monte_carlo(r: np.ndarray, n_sims: int = 2000, seed: int = 7) -> dict:
    """Same trades, different luck.

    shuffle   : every permutation keeps the total but changes the path -> range of possible max drawdowns.
    bootstrap : draw with replacement -> range of possible totals (and chance the total is below zero).
    Values are additive (R per trade, or simple per-period returns).
    """
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    n = len(r)
    if n < 10:
        return {"error": f"need >= 10 values (have {n})"}
    rng = np.random.default_rng(seed)
    dds = np.array([max_drawdown(rng.permutation(r)) for _ in range(n_sims)])
    tots = rng.choice(r, size=(n_sims, n), replace=True).sum(axis=1)
    return {"n": n, "sims": n_sims, "total": round(float(r.sum()), 4), "actual_max_dd": round(max_drawdown(r), 4),
            "dd_median": round(float(np.median(dds)), 4), "dd_p95": round(float(np.percentile(dds, 5)), 4),
            "total_p5": round(float(np.percentile(tots, 5)), 4), "total_p95": round(float(np.percentile(tots, 95)), 4),
            "p_total_below_zero": round(float((tots < 0).mean()), 4)}


def decay(r: np.ndarray, recent: int = 20, min_earlier: int = 30) -> dict:
    """Is the edge fading? Recent `recent` values vs everything before them (Welch t-test on the means).

    'losing'  : the recent mean is below zero.
    'falling' : the recent mean is clearly below the earlier mean (t <= -2), though still >= 0.
    ''        : no sign of decay, or not enough history to tell.
    """
    r = np.asarray(r, dtype=float)
    r = r[~np.isnan(r)]
    if len(r) < recent + min_earlier:
        return {"flag": "", "recent_mean": None, "earlier_mean": None, "t": None,
                "note": f"needs {recent + min_earlier}+ values (have {len(r)})"}
    a, b = r[:-recent], r[-recent:]
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    t = (b.mean() - a.mean()) / se if se > 0 else 0.0
    flag = "losing" if b.mean() < 0 else ("falling" if t <= -2.0 else "")
    return {"flag": flag, "recent_mean": round(float(b.mean()), 4), "earlier_mean": round(float(a.mean()), 4),
            "t": round(float(t), 2), "note": ""}
