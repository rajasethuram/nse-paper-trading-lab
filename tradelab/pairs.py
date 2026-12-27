"""Varsity pair trading, regression method (Module 10, chapters 8-14).

1. Two F&O stocks in the same sub-sector; last 200 sessions of split/bonus-adjusted closes.
2. Regress both ways (y = beta x + c). Error ratio = SE(intercept) / SE(residuals); the lower one fixes X and Y.
3. ADF test on that direction's residuals; track only if p <= 0.05.
4. Reject when the intercept is large (|c| > 50% of mean Y: the model explains too little of the price).
5. z = today's residual / SE(residuals). Long pair (buy Y, sell X) at z <= -2.5, target -1, stop -3;
   short pair (sell Y, buy X) at z >= +2.5, target +1, stop +3.
6. Beta-neutral size with F&O lots: X shares = Y shares x beta.
"""
from __future__ import annotations

import itertools
import sqlite3

import numpy as np
import pandas as pd

from .data import store
from .data.corp_actions import factors, fix_prev_close

ENTRY_Z, TARGET_Z, STOP_Z = 2.5, 1.0, 3.0
LOOKBACK = 200
NAMED = [("AXISBANK", "ICICIBANK"), ("HDFCBANK", "ICICIBANK"), ("KOTAKBANK", "AXISBANK"), ("TCS", "INFY"),
         ("HCLTECH", "WIPRO"), ("SBIN", "BANKBARODA"), ("MARUTI", "M&M"), ("ULTRACEMCO", "SHREECEM"),
         ("TATASTEEL", "JSWSTEEL"), ("HINDALCO", "VEDL"), ("BPCL", "HINDPETRO"), ("SUNPHARMA", "CIPLA")]


def _closes(con: sqlite3.Connection, symbols: list[str], n: int = LOOKBACK) -> pd.DataFrame:
    last = store.latest_date(con)
    start = con.execute("SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_bars WHERE date<=? "
                        "ORDER BY date DESC LIMIT ?)", (last, n + 5)).fetchone()[0]
    q = (f"SELECT symbol, date, close, prev_close FROM daily_bars WHERE series='EQ' AND date>=? AND symbol IN "
         f"({','.join('?' * len(symbols))}) ORDER BY symbol, date")
    df = pd.read_sql_query(q, con, params=[start, *symbols])
    df = fix_prev_close(df, factors(con, symbols))
    out = {}
    for s, g in df.groupby("symbol"):
        out[s] = store.adjust(g.assign(open=g["close"], high=g["close"], low=g["close"]))\
            .set_index("date")["close"]
    return pd.DataFrame(out).dropna().tail(n)


def _fit(y: pd.Series, x: pd.Series):
    import statsmodels.api as sm
    res = sm.OLS(y.to_numpy(), sm.add_constant(x.to_numpy())).fit()
    c, beta = res.params
    se_c = res.bse[0]
    se_res = float(np.sqrt(res.scale))
    return {"beta": float(beta), "intercept": float(c), "se_intercept": float(se_c), "se_resid": se_res,
            "resid": pd.Series(res.resid, index=y.index), "error_ratio": float(se_c / se_res)}


def analyse(px: pd.DataFrame, a: str, b: str) -> dict | None:
    from statsmodels.tsa.stattools import adfuller
    if a not in px or b not in px or len(px) < LOOKBACK * 0.9:
        return None
    f1, f2 = _fit(px[a], px[b]), _fit(px[b], px[a])
    (y, x, f) = (a, b, f1) if f1["error_ratio"] <= f2["error_ratio"] else (b, a, f2)
    p = float(adfuller(f["resid"].to_numpy(), autolag="AIC")[1])
    z = float(f["resid"].iloc[-1] / f["se_resid"])
    big_c = abs(f["intercept"]) > 0.5 * px[y].mean()
    out = {"y": y, "x": x, "beta": round(f["beta"], 4), "intercept": round(f["intercept"], 2),
           "error_ratio": round(f["error_ratio"], 4), "adf_p": round(p, 4), "z": round(z, 2),
           "days": len(px), "tradable": p <= 0.05 and not big_c and f["beta"] > 0,
           "reject_reason": "ADF p > 0.05 (not mean-reverting)" if p > 0.05 else
           ("intercept > 50% of Y price" if big_c else ("negative beta" if f["beta"] <= 0 else None))}
    if out["tradable"]:
        if z <= -ENTRY_Z:
            out["signal"] = {"side": "LONG pair", "legs": f"BUY {y}, SELL {x}", "target_z": -TARGET_Z,
                             "stop_z": -STOP_Z}
        elif z >= ENTRY_Z:
            out["signal"] = {"side": "SHORT pair", "legs": f"SELL {y}, BUY {x}", "target_z": TARGET_Z,
                             "stop_z": STOP_Z}
    return out


def lots(con: sqlite3.Connection, y: str, x: str, beta: float) -> dict | None:
    """Beta-neutral: X shares = Y shares x beta, rounded to whole F&O lots (Varsity example)."""
    lot = store.fo_lot_sizes(con)
    ly, lx = lot.get(y), lot.get(x)
    if not ly or not lx:
        return None
    x_shares = ly * beta
    x_lots = max(1, round(x_shares / lx))
    return {"y_lots": 1, "y_shares": ly, "x_lots": x_lots, "x_shares": x_lots * lx,
            "hedge_error_pct": round((x_lots * lx / x_shares - 1) * 100, 1)}


def scan(con: sqlite3.Connection, max_pairs: int = 400) -> dict:
    """All same-sub-sector F&O pairs plus Varsity's named pairs. Uses cached sectors (no network here)."""
    try:
        import statsmodels  # noqa: F401
    except ImportError:
        return {"error": "Pair testing runs on the Mac only: it needs a library the phone does not have."}
    fo = sorted(store.fo_underlyings(con))
    sec = {r["symbol"]: r["sub_sector"] for r in con.execute(
        "SELECT symbol, sub_sector FROM sectors WHERE sub_sector IS NOT NULL")} if _has_sectors(con) else {}
    groups: dict[str, list[str]] = {}
    for s in fo:
        if s in sec:
            groups.setdefault(sec[s], []).append(s)
    pairs = {tuple(sorted(p)) for g in groups.values() for p in itertools.combinations(g, 2)}
    pairs |= {tuple(sorted(p)) for p in NAMED}
    pairs = sorted(pairs)[:max_pairs]
    syms = sorted({s for p in pairs for s in p})
    px = _closes(con, syms)
    rows = [r for a, b in pairs if (r := analyse(px, a, b))]
    for r in rows:
        if r.get("signal"):
            r["lots"] = lots(con, r["y"], r["x"], r["beta"])
    tradable = [r for r in rows if r["tradable"]]
    return {"pairs_tested": len(rows), "tradable": len(tradable),
            "signals": sorted([r for r in tradable if r.get("signal")], key=lambda r: -abs(r["z"])),
            "watch": sorted(tradable, key=lambda r: -abs(r["z"]))[:20],
            "sector_groups": len(groups), "note": "Sectors from Moneycontrol (cached). Pairs need F&O to short."}


def _has_sectors(con: sqlite3.Connection) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE name='sectors'").fetchone() is not None
