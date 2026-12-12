"""Candle predictor: from the last few 5-minute candles at the moment a setup fires, estimate the chance the
trade ends in profit (after charges). Few candles on purpose: the last 5 bars, plus where price sits against
VWAP and the opening range, the time of day and what Nifty is doing.

Trained and judged only on the intraday past-data test (Yahoo 5-minute bars, about 60 days), split by date:
the model learns on the first 70% of days and is scored on the last 30% it never saw. It is used live only
if, on those unseen days, the trades it keeps have a profit factor >= 1.10 and beat taking every trade.
Decision time is a few milliseconds per signal; our data arrives once a minute.
"""
from __future__ import annotations

import json
import pickle

import numpy as np
import pandas as pd

from .config import path
from .indicators import resample_minutes, vwap

N_BARS = 5
SETUP_ID = {"intra_orb15": 0, "intra_vwap_pb": 1, "intra_candle_sr": 2}


def features(sig, bars1: pd.DataFrame, nifty1: pd.DataFrame) -> list[float] | None:
    """Numbers describing the last N_BARS completed 5-minute candles before the signal bar closed."""
    end = pd.Timestamp((sig.plan or {}).get("signal_bar_end"))
    b5 = resample_minutes(bars1, 5)
    b5 = b5[b5["dt"] + pd.Timedelta(minutes=5) <= end].reset_index(drop=True)
    if len(b5) < N_BARS + 1:
        return None
    vw = vwap(b5)
    last = b5.tail(N_BARS)
    c0 = float(b5["close"].iloc[-1])
    rng = (last["high"] - last["low"]).replace(0, np.nan)
    body = (last["close"] - last["open"]) / rng
    upper = (last["high"] - last[["open", "close"]].max(axis=1)) / rng
    lower = (last[["open", "close"]].min(axis=1) - last["low"]) / rng
    ret = last["close"].pct_change().fillna((last["close"].iloc[0] / b5["close"].iloc[-N_BARS - 1]) - 1) * 100
    vol_avg = b5["volume"].iloc[:-1].mean() or 1.0
    vol = last["volume"] / vol_avg
    orh = b5[b5["dt"].dt.time < pd.Timestamp("09:30").time()]
    hi, lo = (float(orh["high"].max()), float(orh["low"].min())) if len(orh) else (c0, c0)
    n5 = resample_minutes(nifty1[nifty1["dt"] < end], 5) if len(nifty1) else pd.DataFrame()
    nifty_ret = (float(n5["close"].iloc[-1] / n5["open"].iloc[0]) - 1) * 100 if len(n5) else 0.0
    mins = (end.hour * 60 + end.minute) - (9 * 60 + 15)
    f = (list(body.fillna(0)) + list(upper.fillna(0)) + list(lower.fillna(0)) + list(ret) + list(vol.fillna(1)) +
         [(c0 / float(vw.iloc[-1]) - 1) * 100,                    # distance from VWAP %
          (c0 - lo) / (hi - lo) if hi > lo else 0.5,                # position in the opening range
          (c0 / float(b5["open"].iloc[0]) - 1) * 100,              # move since the open %
          (sig.ref_price - sig.stop) / sig.ref_price * 100,         # stop distance %
          nifty_ret, mins, SETUP_ID.get(sig.setup, -1)])
    return [float(x) for x in f]


def _pf(pnl: np.ndarray) -> float | None:
    g, l = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    return round(float(g / l), 2) if l > 0 else None


def train_and_test(trades: list[dict], split_date: str, threshold: float = 0.5) -> dict:
    """trades: rows from the past-data test with 'feat', 'pnl', 'date'. Chronological split, no peeking."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score
    rows = [t for t in trades if t.get("feat")]
    if len(rows) < 200:
        return {"error": f"only {len(rows)} trades with features"}
    tr = [t for t in rows if t["date"] < split_date]
    te = [t for t in rows if t["date"] >= split_date]
    X, y = np.array([t["feat"] for t in tr]), np.array([t["pnl"] > 0 for t in tr])
    Xt, yt = np.array([t["feat"] for t in te]), np.array([t["pnl"] > 0 for t in te])
    m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40,
                                       l2_regularization=1.0, random_state=7).fit(X, y)
    p = m.predict_proba(Xt)[:, 1]
    pnl = np.array([t["pnl"] for t in te])
    out = {"train_trades": len(tr), "test_trades": len(te), "auc": round(float(roc_auc_score(yt, p)), 3),
           "base_win_pct": round(float(yt.mean() * 100), 1), "all": {"trades": len(te), "pf": _pf(pnl),
                                                                    "net": round(float(pnl.sum()))},
           "by_threshold": []}
    for th in (0.4, 0.45, 0.5, 0.55, 0.6):
        k = p >= th
        out["by_threshold"].append({"threshold": th, "kept": int(k.sum()),
                                    "win_pct": round(float(yt[k].mean() * 100), 1) if k.any() else None,
                                    "pf": _pf(pnl[k]) if k.any() else None, "net": round(float(pnl[k].sum()))})
    best = next((b for b in out["by_threshold"] if b["threshold"] == threshold), None)
    out["threshold"] = threshold
    out["passes"] = bool(best and best["pf"] and best["pf"] >= 1.10 and best["kept"] >= 30
                         and (out["all"]["pf"] or 0) < best["pf"])
    if out["passes"]:                                   # refit on all days for live use
        m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=40,
                                           l2_regularization=1.0, random_state=7).fit(
            np.array([t["feat"] for t in rows]), np.array([t["pnl"] > 0 for t in rows]))
        (path("db").parent / "candle_model.pkl").write_bytes(pickle.dumps(m))
    return out


_MODEL = {"m": None, "loaded": False}


def probability(sig, bars1: pd.DataFrame, nifty1: pd.DataFrame) -> float | None:
    """Live: chance of profit for this signal, or None when no passing model exists."""
    if not _MODEL["loaded"]:
        f = path("db").parent / "candle_model.pkl"
        _MODEL["m"] = pickle.loads(f.read_bytes()) if f.exists() else None
        _MODEL["loaded"] = True
    if _MODEL["m"] is None:
        return None
    x = features(sig, bars1, nifty1)
    return None if x is None else float(_MODEL["m"].predict_proba(np.array([x]))[0, 1])
