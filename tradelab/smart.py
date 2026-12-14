"""Smart predictor (meta-labeling) for both books.

The setups decide WHEN a trade might be worth taking. This model only answers a second question: of the
signals the setups fire, which ones are likely to end in profit after charges? It never invents trades;
it can only skip them.

Swing:    each signal from the 2-year swing past-data test, described by ~30 numbers known on the signal
          day (trend distances, RSI, ATR, returns, strength vs Nifty, volume, delivery %, F&O open interest
          and basis, Nifty trend, VIX, weekday, days to expiry, time-machine verdict, setup).
Intraday: each signal from the 60-day intraday past-data test: the candle predictor's numbers plus daily
          context known before the open (previous day return, gap, ATR %, trend, delivery %, OI change, VIX).

Honest test, no peeking:
  1. split by date: first 70% train, last 30% test (never touched while choosing anything);
  2. on train only, 5-fold time-series cross-validation picks the model (gradient boosting or logistic
     regression) and the probability threshold;
  3. on test: the kept trades must reach profit factor >= 1.10, at least `min_kept` trades, and beat
     taking every signal. Only then is the model saved and used live (it skips low-probability signals).
"""
from __future__ import annotations

import json
import pickle
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import path
from .indicators import atr, ema, rsi, sma

SWING_SETUPS = ["swing_bb_squeeze", "swing_breakout20", "swing_candle_confluence", "swing_ema20_pullback",
                "swing_ma_cross_5_20", "swing_rsi_regime", "swing_rsi2_dip", "swing_triple_ema_4_9_18"]
SWING_NAMES = (["setup_" + s.removeprefix("swing_") for s in SWING_SETUPS] +
               ["rsi2", "rsi14", "dist_ema20", "dist_sma50", "dist_sma200", "atr_pct", "ret5", "ret21", "ret63",
                "rs21_vs_nifty", "vol_ratio20", "off_52w_high", "stop_pct", "target_r", "deliv_pct",
                "deliv_vs_avg", "oi_chg_pct", "basis_pct", "pcr", "in_fo", "nifty_ret5", "nifty_ret21",
                "nifty_above_sma50", "vix", "weekday", "days_to_expiry", "timemachine", "timemachine_win"])
INTRA_CTX_NAMES = ["prev_ret", "gap_pct", "d_atr_pct", "d_above_sma20", "d_above_sma50", "d_ret5", "prev_deliv",
                   "prev_oi_chg_pct", "vix", "weekday", "quality"]


# ------------------------------------------------------------------ shared market context
@dataclass
class Context:
    con: object
    nifty: pd.Series = field(default=None)
    vix: pd.Series = field(default=None)
    _deliv: dict = field(default_factory=dict)
    _fo: dict = field(default_factory=dict)

    def __post_init__(self):
        def idx(name):
            df = pd.read_sql_query("SELECT date, close FROM index_bars WHERE name=? ORDER BY date", self.con,
                                   params=[name])
            return df.set_index("date")["close"].astype(float)
        self.nifty, self.vix = idx("Nifty 50"), idx("India VIX")

    def deliv(self, sym: str) -> pd.Series:
        if sym not in self._deliv:
            df = pd.read_sql_query("SELECT date, deliv_pct FROM delivery WHERE symbol=? ORDER BY date", self.con,
                                   params=[sym])
            self._deliv[sym] = df.set_index("date")["deliv_pct"].astype(float)
        return self._deliv[sym]

    def fo(self, sym: str) -> pd.DataFrame:
        if sym not in self._fo:
            self._fo[sym] = pd.read_sql_query(
                "SELECT date, fut_oi, fut_chg_oi, basis_pct, pcr, days_to_expiry FROM fo_summary "
                "WHERE underlying=? AND kind='stock' ORDER BY date", self.con, params=[sym]).set_index("date")
        return self._fo[sym]


def _asof(s: pd.Series | pd.DataFrame, d: str, before: bool = False):
    """Last value on or before d (strictly before when before=True); None when nothing."""
    if s is None or len(s) == 0:
        return None
    k = s.index.searchsorted(d, side="left" if before else "right") - 1
    return None if k < 0 else s.iloc[k]


def _f(x) -> float:
    try:
        v = float(x)
        return v if np.isfinite(v) else np.nan
    except (TypeError, ValueError):
        return np.nan


def _market(ctx: Context, d: str, before: bool = False) -> list[float]:
    n = ctx.nifty[ctx.nifty.index < d] if before else ctx.nifty[ctx.nifty.index <= d]
    if len(n) < 51:
        return [np.nan, np.nan, np.nan, _f(_asof(ctx.vix, d, before))]
    c = n.iloc[-1]
    return [(c / n.iloc[-6] - 1) * 100, (c / n.iloc[-22] - 1) * 100, float(c > n.iloc[-50:].mean()),
            _f(_asof(ctx.vix, d, before))]


# ------------------------------------------------------------------ swing features
def prep(g: pd.DataFrame) -> pd.DataFrame:
    """Add the indicator columns once per symbol (all use only past and current bars)."""
    g = g.copy()
    c = g["close"].astype(float)
    g["_rsi2"], g["_rsi14"] = rsi(c, 2), rsi(c, 14)
    g["_ema20"], g["_sma50"], g["_sma200"] = ema(c, 20), sma(c, 50), sma(c, 200)
    g["_atr14"] = atr(g, 14)
    for n in (5, 21, 63):
        g[f"_ret{n}"] = (c / c.shift(n) - 1) * 100
    g["_vol20"] = g["volume"].astype(float).rolling(20).mean()
    g["_hi252"] = g["high"].astype(float).rolling(252, min_periods=60).max()
    return g


def swing_features(g: pd.DataFrame, i: int, sig, ctx: Context, tc: dict | None = None) -> list[float]:
    """Numbers known at the close of row i (the signal day). g must come from prep()."""
    r = g.iloc[i]
    d = str(r["date"])[:10]
    c = float(r["close"])
    onehot = [float(sig.setup == s) for s in SWING_SETUPS]
    n21 = ctx.nifty[ctx.nifty.index <= d]
    nifty21 = (n21.iloc[-1] / n21.iloc[-22] - 1) * 100 if len(n21) > 22 else np.nan
    dl = ctx.deliv(sig.symbol)
    dl = dl[dl.index <= d]
    fo = ctx.fo(sig.symbol)
    fo_row = fo[fo.index <= d].iloc[-1] if len(fo[fo.index <= d]) else None
    if fo_row is not None and (pd.Timestamp(d) - pd.Timestamp(fo_row.name)).days > 5:
        fo_row = None
    risk = c - sig.stop
    verdict = (tc or {}).get("verdict") or ""
    tm = -1.0 if "unfavourable" in verdict else (1.0 if verdict.endswith("favourable") else 0.0)
    f = onehot + [
        r["_rsi2"], r["_rsi14"], (c / r["_ema20"] - 1) * 100, (c / r["_sma50"] - 1) * 100,
        (c / r["_sma200"] - 1) * 100, r["_atr14"] / c * 100, r["_ret5"], r["_ret21"], r["_ret63"],
        r["_ret21"] - nifty21, r["volume"] / r["_vol20"] if r["_vol20"] else np.nan, (c / r["_hi252"] - 1) * 100,
        risk / c * 100, (sig.target - c) / risk if risk > 0 else np.nan,
        dl.iloc[-1] if len(dl) else np.nan, dl.iloc[-1] / dl.iloc[-20:].mean() if len(dl) >= 5 else np.nan,
        (fo_row["fut_chg_oi"] / fo_row["fut_oi"] * 100) if fo_row is not None and fo_row["fut_oi"] else np.nan,
        fo_row["basis_pct"] if fo_row is not None else np.nan, fo_row["pcr"] if fo_row is not None else np.nan,
        float(fo_row is not None)] + _market(ctx, d)[:3] + [
        _f(_asof(ctx.vix, d)), pd.Timestamp(d).weekday(),
        fo_row["days_to_expiry"] if fo_row is not None else np.nan, tm,
        (tc or {}).get("win_pct_of_decided", np.nan)]
    return [_f(x) for x in f]


# ------------------------------------------------------------------ intraday context features
def intraday_context(ctx: Context, symbol: str, d: str, today_open: float | None, quality: float | None) -> list[float]:
    """Daily facts known at 09:15 on day d (everything strictly before d, plus today's open)."""
    df = pd.read_sql_query("SELECT date, open, high, low, close, volume FROM daily_bars WHERE symbol=? AND "
                           "series='EQ' AND date<? ORDER BY date DESC LIMIT 60", ctx.con, params=[symbol, d])
    df = df.iloc[::-1].reset_index(drop=True)
    if len(df) < 21:
        return [np.nan] * len(INTRA_CTX_NAMES)
    c = df["close"].astype(float)
    pc = float(c.iloc[-1])
    a = float(atr(df, 14).iloc[-1])
    fo = ctx.fo(symbol)
    fo_row = fo[fo.index < d].iloc[-1] if len(fo[fo.index < d]) else None
    dl = ctx.deliv(symbol)
    dl = dl[dl.index < d]
    f = [(pc / c.iloc[-2] - 1) * 100, (today_open / pc - 1) * 100 if today_open else np.nan, a / pc * 100,
         float(pc > c.iloc[-20:].mean()), float(pc > c.iloc[-50:].mean()) if len(c) >= 50 else np.nan,
         (pc / c.iloc[-6] - 1) * 100, dl.iloc[-1] if len(dl) else np.nan,
         (fo_row["fut_chg_oi"] / fo_row["fut_oi"] * 100) if fo_row is not None and fo_row["fut_oi"] else np.nan,
         _f(_asof(ctx.vix, d, before=True)), pd.Timestamp(d).weekday(), quality if quality is not None else np.nan]
    return [_f(x) for x in f]


# ------------------------------------------------------------------ train and test
def _pf(p: np.ndarray):
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    if l <= 0:
        return 99.0 if g > 0 else None                 # no losing trade: cap instead of infinity
    return round(float(g / l), 2)


def _models():
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return {
        "gradient boosting": lambda: HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.04, max_iter=250, min_samples_leaf=50, l2_regularization=1.0,
            random_state=7),
        "logistic regression": lambda: make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                                     LogisticRegression(C=0.3, max_iter=2000)),
    }


def _weights(pnl: np.ndarray) -> np.ndarray:
    """Weight each trade by its size in rupees (capped): a big winner or loser teaches more than a scratch.
    Plain win/loss labels let the model favour many small wins and drop the big winners."""
    a = np.abs(pnl)
    cap = np.percentile(a, 95) if len(a) else 1.0
    w = np.clip(a, 1.0, cap)
    return w / w.mean()


def _fit(m, X, y, w):
    if hasattr(m, "steps"):                            # sklearn pipeline: weight goes to the last step
        return m.fit(X, y, **{f"{m.steps[-1][0]}__sample_weight": w})
    return m.fit(X, y, sample_weight=w)


THRESHOLDS = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65)


def train_and_test(rows: list[dict], names: list[str], book: str, split_date: str | None = None,
                   min_kept: int = 60, pf_min: float = 1.10) -> dict:
    """rows: dicts with 'feat', 'pnl', 'date'. Returns the report; saves the model only when it passes."""
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import TimeSeriesSplit
    rows = sorted([r for r in rows if r.get("feat")], key=lambda r: r["date"])
    if len(rows) < 300:
        return {"book": book, "error": f"only {len(rows)} trades with features", "passes": False}
    dates = sorted({r["date"] for r in rows})
    split = split_date or dates[int(len(dates) * 0.7)]
    tr = [r for r in rows if r["date"] < split]
    te = [r for r in rows if r["date"] >= split]
    X, y, pnl = (np.array([r["feat"] for r in tr], float), np.array([r["pnl"] > 0 for r in tr]),
                 np.array([r["pnl"] for r in tr]))
    Xt, yt, pt = (np.array([r["feat"] for r in te], float), np.array([r["pnl"] > 0 for r in te]),
                  np.array([r["pnl"] for r in te]))

    w = _weights(pnl)
    # 1. model + threshold chosen on train only (out-of-fold predictions, time ordered)
    cv = {}
    for name, mk in _models().items():
        oof = np.full(len(y), np.nan)
        for a, b in TimeSeriesSplit(n_splits=5).split(X):
            if y[a].all() or not y[a].any():
                continue
            oof[b] = _fit(mk(), X[a], y[a], w[a]).predict_proba(X[b])[:, 1]
        ok = ~np.isnan(oof)
        auc = float(roc_auc_score(y[ok], oof[ok])) if ok.sum() > 50 and len(set(y[ok])) == 2 else 0.5
        best = None
        for th in THRESHOLDS:
            k = ok & (oof >= th)
            if k.sum() >= max(30, 0.15 * ok.sum()):
                pf = _pf(pnl[k]) or 0
                if best is None or pf > best[1]:
                    best = (th, pf, int(k.sum()))
        cv[name] = {"auc": round(auc, 3), "threshold": best[0] if best else 0.5,
                    "cv_pf": best[1] if best else None, "cv_kept": best[2] if best else 0,
                    "cv_base_pf": _pf(pnl[ok])}
    chosen = max(cv, key=lambda k: (cv[k]["cv_pf"] or 0, cv[k]["auc"]))
    th = cv[chosen]["threshold"]

    # 2. one look at the unseen test
    m = _fit(_models()[chosen](), X, y, w)
    p = m.predict_proba(Xt)[:, 1]
    keep = p >= th
    out = {"book": book, "split_date": split, "train_trades": len(tr), "test_trades": len(te),
           "model": chosen, "cv": cv, "threshold": th,
           "test_auc": round(float(roc_auc_score(yt, p)), 3) if len(set(yt)) == 2 else None,
           "all": {"trades": len(te), "win_pct": round(float(yt.mean() * 100), 1), "pf": _pf(pt),
                   "net": round(float(pt.sum()))},
           "kept": {"trades": int(keep.sum()), "win_pct": round(float(yt[keep].mean() * 100), 1) if keep.any() else None,
                    "pf": _pf(pt[keep]) if keep.any() else None, "net": round(float(pt[keep].sum()))},
           "by_threshold": [{"threshold": t, "kept": int((p >= t).sum()),
                             "win_pct": round(float(yt[p >= t].mean() * 100), 1) if (p >= t).any() else None,
                             "pf": _pf(pt[p >= t]) if (p >= t).any() else None} for t in THRESHOLDS],
           "rule": f"kept test trades: profit factor >= {pf_min}, at least {min_kept} trades, better than all signals"}
    out["top_features"] = _importance(m, Xt, yt, names)
    k = out["kept"]
    out["luck_p"] = _luck_p(pt, int(keep.sum()), k["pf"])
    out["rule"] += "; and random picks of the same size beat it less than 2% of the time"
    out["passes"] = bool(k["pf"] and k["pf"] >= pf_min and k["trades"] >= min_kept
                         and k["pf"] > (out["all"]["pf"] or 0) and out["luck_p"] < 0.02)
    f = path("db").parent / f"smart_{book}.pkl"
    if out["passes"]:                                  # refit on everything for live use
        full = _fit(_models()[chosen](), np.vstack([X, Xt]), np.concatenate([y, yt]), np.concatenate([w, _weights(pt)]))
        f.write_bytes(pickle.dumps({"model": full, "threshold": th, "names": names}))
    elif f.exists():
        f.unlink()                                     # a model that no longer passes is switched off
    _LIVE.pop(book, None)
    return out


def _luck_p(pnl: np.ndarray, k: int, pf) -> float:
    """Share of random same-size picks from the test trades whose profit factor is at least as good."""
    if not pf or k <= 0 or k >= len(pnl):
        return 1.0
    rng = np.random.default_rng(11)
    hits = sum((_pf(pnl[rng.choice(len(pnl), k, replace=False)]) or 0) >= pf for _ in range(2000))
    return round(hits / 2000, 4)


def _importance(m, X, y, names, top: int = 8) -> list[dict]:
    try:
        from sklearn.inspection import permutation_importance
        r = permutation_importance(m, X, y, scoring="roc_auc", n_repeats=5, random_state=7)
        order = np.argsort(r.importances_mean)[::-1][:top]
        return [{"feature": names[i], "auc_drop": round(float(r.importances_mean[i]), 4)} for i in order]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ live use
_LIVE: dict = {}


def load(book: str) -> dict | None:
    if book not in _LIVE:
        f = path("db").parent / f"smart_{book}.pkl"
        _LIVE[book] = pickle.loads(f.read_bytes()) if f.exists() else None
    return _LIVE[book]


def probability(book: str, feat: list[float] | None) -> tuple[float, float] | None:
    """(chance of profit, threshold) or None when no passing model exists."""
    m = load(book)
    if m is None or feat is None:
        return None
    return float(m["model"].predict_proba(np.array([feat], float))[0, 1]), float(m["threshold"])


# ------------------------------------------------------------------ weekly jobs
def run_swing(con, n_symbols: int = 120, sessions: int = 500, step: int = 1, progress=None) -> dict:
    # step=1: test every trading day. Every 3rd day (step=3) gave results that flipped from profit to loss when
    # a few new days shifted which third was sampled (14 Dec 2026: PF 1.20 -> 0.74 on the same code).
    from . import backtest_swing
    from .db import kv_set
    res = backtest_swing.run(con, n_symbols=n_symbols, sessions=sessions, step=step, progress=progress,
                             collect=True)
    if "error" in res:
        return res
    rows = [r for r in res["_rows"] if r["setup"] not in _disabled_swing()]
    out = train_and_test(rows, SWING_NAMES, "swing", split_date=res["split_date"])
    out["run_at"] = pd.Timestamp.now().isoformat(timespec="seconds")
    kv_set(con, "smart_swing", json.dumps(out, default=_np))
    return out


def run_intraday(con, trades: list[dict], split_date: str) -> dict:
    """trades: backtest_intraday.run(...)['_trades'] (candle features already attached)."""
    from .db import kv_set
    ctx = Context(con)
    opens: dict = {}
    rows = []
    for t in trades:
        if not t.get("feat"):
            continue
        key = (t["symbol"], t["date"])
        if key not in opens:
            r = con.execute("SELECT open FROM daily_bars WHERE symbol=? AND series='EQ' AND date=?", key).fetchone()
            opens[key] = intraday_context(ctx, t["symbol"], t["date"], r[0] if r else None, None)
        cx = list(opens[key])
        cx[-1] = _f(t.get("quality"))
        rows.append({**t, "feat": list(t["feat"]) + cx})
    from .candle_model import N_BARS
    names = ([f"{k}{j}" for k in ("body", "upper", "lower", "ret", "vol") for j in range(N_BARS)] +
             ["dist_vwap", "in_or", "since_open", "stop_pct", "nifty_ret", "minutes", "setup"] + INTRA_CTX_NAMES)
    out = train_and_test(rows, names, "intraday", split_date=split_date, min_kept=60)
    out["run_at"] = pd.Timestamp.now().isoformat(timespec="seconds")
    kv_set(con, "smart_intraday", json.dumps(out, default=_np))
    return out


def _disabled_swing() -> set:
    from .config import settings
    return set(settings().get("swing", {}).get("disabled_setups", []))


def _np(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


def swing_live_prob(con, s, panel_sym: pd.DataFrame, ctx: Context | None = None) -> tuple[float, float] | None:
    """Live swing: features of today's signal from the symbol's own daily history."""
    if load("swing") is None:
        return None
    g = prep(panel_sym.sort_values("date").reset_index(drop=True))
    return probability("swing", swing_features(g, len(g) - 1, s, ctx or Context(con), (s.plan or {}).get("tradecheck")))

