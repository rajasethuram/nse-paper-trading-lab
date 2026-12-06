"""Is a result real or luck? Bailey & Lopez de Prado methods from the reference notes, plus Varsity risk stats.

- psr: Probabilistic Sharpe Ratio - chance the true Sharpe beats a benchmark, given skew/kurtosis and length.
- dsr: Deflated Sharpe Ratio - PSR against the best Sharpe you'd expect from N tries of pure noise.
- pbo: Probability of Backtest Overfitting via combinatorially symmetric cross-validation (CSCV).
- var_cvar: historical 95% VaR and CVaR (Varsity module 9).
- kelly: Kelly % = W - (1 - W) / R (use only with a proven edge; we show half-Kelly).
Sharpe here is per period (per trade or per day), not annualised.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, skew

EULER = 0.5772156649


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
    g3, g4 = skew(r), kurtosis(r, fisher=False)
    den = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr * sr))
    return float(norm.cdf((sr - sr_star) * math.sqrt(n - 1) / den))


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """Best Sharpe expected from n_trials of zero-edge strategies whose Sharpes have variance var_sr."""
    if n_trials < 2 or var_sr <= 0:
        return 0.0
    return math.sqrt(var_sr) * ((1 - EULER) * norm.ppf(1 - 1 / n_trials)
                                + EULER * norm.ppf(1 - 1 / (n_trials * math.e)))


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
