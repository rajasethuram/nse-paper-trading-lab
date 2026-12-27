"""Past-data test of the swing setups, and of the time-machine filter.

For the most liquid stocks, every few sessions over about two years: run the live swing scanner on the data
up to that day, buy at the next open, exit with the live rules (stop, target, breakeven, mean reversion,
time limit), delivery charges included, 1% risk of the Rs 20L swing book. Each signal also gets the time
machine verdict computed only from the 250 sessions before it (no look-ahead).

Compared: all signals vs signals the time machine did not call unfavourable. Judged on the last 30% of
dates (unseen); a filter is adopted only if it lifts the out-of-sample profit factor.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import charges as ch
from . import risk, tradecheck
from .data import store
from .db import kv_set
from .paper import _np, daily_exit
from .setups import swing


def _pf(p: np.ndarray):
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    return round(float(g / l), 2) if l > 0 else None


def _stats(t: pd.DataFrame) -> dict:
    if t.empty:
        return {"trades": 0}
    p = t["pnl"].to_numpy()
    return {"trades": int(len(t)), "win_pct": round(float((p > 0).mean() * 100), 1), "pf": _pf(p),
            "avg_r": round(float(t["r"].mean()), 3), "net": round(float(p.sum()))}


def sector_quadrants(con, start: str) -> tuple[dict, pd.DataFrame]:
    """Sector strength vs Nifty for every date, from the top 300 stocks (median return per sector).
    rs = sector 63-day return minus Nifty's; mom = the same over 21 days. Quadrant (like a rotation graph):
    leading (rs>0, mom>0), weakening (rs>0, mom<0), improving (rs<0, mom>0), lagging (rs<0, mom<0)."""
    last = store.latest_date(con)
    top = [r[0] for r in con.execute(
        "SELECT symbol FROM daily_bars WHERE date>=date(?,'-60 day') AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
        "GROUP BY symbol ORDER BY AVG(turnover) DESC LIMIT 300", (last,))]
    has = con.execute("SELECT 1 FROM sqlite_master WHERE name='sectors'").fetchone()
    sec = {r[0]: r[1] for r in con.execute("SELECT symbol, sector FROM sectors") if r[1]} if has else {}
    px = {}
    for s in top:
        if s not in sec:
            continue
        df = pd.read_sql_query("SELECT * FROM daily_bars WHERE symbol=? AND series='EQ' AND date>=? ORDER BY date",
                               con, params=[s, start])
        if len(df) > 100:
            px[s] = store.adjust(df).set_index("date")["close"]
    close = pd.DataFrame(px).sort_index()
    nifty = pd.read_sql_query("SELECT date, close FROM index_bars WHERE name='Nifty 50' AND date>=? ORDER BY date",
                              con, params=[start]).set_index("date")["close"].reindex(close.index).ffill()
    out = {}
    for name, cols in pd.Series(sec).loc[lambda x: x.index.isin(close.columns)].groupby(lambda x: sec[x]).groups.items():
        if len(cols) < 3:
            continue
        r63 = close[list(cols)].pct_change(63).median(axis=1) - nifty.pct_change(63)
        r21 = close[list(cols)].pct_change(21).median(axis=1) - nifty.pct_change(21)
        out[name] = pd.DataFrame({"rs": r63, "mom": r21})
    return sec, out


def _quadrant(q: dict, sector: str | None, d: str) -> str:
    if not sector or sector not in q or d not in q[sector].index:
        return "unknown"
    rs, mom = q[sector].loc[d, "rs"], q[sector].loc[d, "mom"]
    if pd.isna(rs) or pd.isna(mom):
        return "unknown"
    return ("leading" if mom > 0 else "weakening") if rs > 0 else ("improving" if mom > 0 else "lagging")


def run(con, n_symbols: int = 120, sessions: int = 500, step: int = 1, progress=None, collect: bool = False) -> dict:
    """step=1 tests every trading day (every 3rd day was luck-dependent, 14 Dec 2026).
    collect=True also returns res['_rows'] with smart-predictor features (in memory only)."""
    last = store.latest_date(con)
    start = pd.Timestamp(last) - pd.Timedelta(days=int(sessions * 1.5) + 400)
    syms = [r[0] for r in con.execute(
        "SELECT symbol FROM daily_bars WHERE date>=? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
        "GROUP BY symbol ORDER BY AVG(turnover) DESC LIMIT ?", ((pd.Timestamp(last) - pd.Timedelta(days=60)).date().isoformat(), n_symbols))]
    sec, quad = sector_quadrants(con, start.date().isoformat())
    cap = risk.book_start("swing")
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0, entries_today=0)
    rows = []
    if collect:
        from . import smart
        ctx = smart.Context(con)
    for k, sym in enumerate(syms):
        if progress:
            progress(k, len(syms), sym)
        df = pd.read_sql_query("SELECT * FROM daily_bars WHERE symbol=? AND series='EQ' AND date>=? ORDER BY date",
                               con, params=[sym, start.date().isoformat()])
        if len(df) < swing.WARMUP + 60:
            continue
        g = store.adjust(df).reset_index(drop=True)
        g["sma5"] = g["close"].rolling(5).mean()
        if collect:
            g = smart.prep(g)
        first = max(swing.WARMUP, len(g) - sessions)
        for i in range(first, len(g) - 2, step):
            hist = g.iloc[: i + 1]
            for s in swing.scan_symbol(sym, hist):
                atr = (s.plan or {}).get("atr14")
                if not atr:
                    continue
                tc = tradecheck.replay(hist, (s.ref_price - s.stop) / atr, (s.target - s.ref_price) / atr,
                                       int(s.plan.get("max_days", 20)), window=250)
                after = g.iloc[i + 1:]
                entry = float(after["open"].iloc[0])
                if entry <= s.stop:
                    continue
                qty = risk.size(s, entry, acct)
                if qty <= 0:
                    continue
                t = {"plan": json.dumps(s.plan, default=_np), "stop": s.stop, "target": s.target, "entry_price": entry}
                ex = daily_exit(t, after[["date", "open", "high", "low", "close"]], after["sma5"])
                if not ex:
                    continue
                cost = ch.round_trip("equity_delivery", entry, ex["price"], qty).total
                pnl = (ex["price"] - entry) * qty - cost
                rows.append({"date": hist["date"].iloc[-1], "symbol": sym, "setup": s.setup, "pnl": round(pnl, 2),
                             "r": round(pnl / ((entry - s.stop) * qty), 3), "verdict": tc.get("verdict") or "n/a",
                             "reason": ex["reason"], "sector": _quadrant(quad, sec.get(sym), hist["date"].iloc[-1]),
                             **({"feat": smart.swing_features(g, i, s, ctx, tc)} if collect else {})})
    t = pd.DataFrame([{k: v for k, v in r.items() if k != "feat"} for r in rows])
    if t.empty:
        return {"error": "no trades"}
    dates = sorted(t["date"].unique())
    split = dates[int(len(dates) * 0.7)]
    groups = {"all signals": t, "time machine not unfavourable": t[~t["verdict"].str.contains("unfavourable")],
              "time machine favourable only": t[t["verdict"].str.endswith("favourable") & ~t["verdict"].str.contains("unfavourable")],
              "sector leading or improving": t[t["sector"].isin(["leading", "improving"])],
              "sector leading only": t[t["sector"] == "leading"]}
    res = {"split_date": split, "symbols": len(syms), "from": dates[0], "to": dates[-1], "groups": {}}
    for name, x in groups.items():
        res["groups"][name] = {"in_sample": _stats(x[x["date"] < split]), "out_of_sample": _stats(x[x["date"] >= split])}
    res["by_setup"] = {k: {"in_sample": _stats(x[x["date"] < split]), "out_of_sample": _stats(x[x["date"] >= split])}
                       for k, x in t.groupby("setup")}
    res["by_sector_oos"] = {k: _stats(x) for k, x in t[t["date"] >= split].groupby("sector")}
    res["by_sector_is"] = {k: _stats(x) for k, x in t[t["date"] < split].groupby("sector")}
    res["by_verdict_oos"] = {v: _stats(x) for v, x in t[t["date"] >= split].groupby("verdict")}
    kv_set(con, "swing_backtest", json.dumps(res))
    res["_trades"] = t.to_dict("records")          # in memory only (not saved): for follow-up studies
    if collect:
        res["_rows"] = rows
    return res
