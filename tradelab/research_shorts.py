"""Intraday SHORT setups (sell first, buy back the same day) - tested on past 5-minute data before any live use.

Method: mirror each day's prices around twice the day's open (p' = 2*open - p). A rising pattern in the
mirror is the same falling pattern in real prices, so the existing, already-tested long setups (opening-range
breakout, VWAP pullback, candle at support) become their short twins without new code paths:
  opening-range breakdown, VWAP pull-up rejection, candle at resistance.
Nifty is mirrored the same way, so "stronger than Nifty" in the mirror means "weaker than Nifty" in reality.
P&L is (real entry - real exit) x qty minus short-side charges (sell first, buy back), with adverse slippage.
"""
from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

from . import charges as ch
from . import risk
from .config import settings
from .db import kv_set


def mirror(bars: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    c = 2 * float(bars["open"].iloc[0])
    m = bars.copy()
    m["open"], m["close"] = c - bars["open"], c - bars["close"]
    m["high"], m["low"] = c - bars["low"], c - bars["high"]
    return m, c


def _stats(x: pd.DataFrame) -> dict:
    if x.empty:
        return {"trades": 0}
    p = x["pnl"].to_numpy()
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    return {"trades": int(len(p)), "win_pct": round(float((p > 0).mean() * 100), 1),
            "pf": round(float(g / l), 2) if l > 0 else None, "net": round(float(p.sum()), 0)}


def run(con, n_symbols: int = 60, progress=None) -> dict:
    from . import backtest_intraday as bi
    from .data import store
    from .engine import watchlist
    from .market import flat_by
    from .paper import _slip
    from .setups import intraday as intra
    syms = watchlist(con, n_symbols)
    try:
        cas = set(store.fo_underlyings(con))
    except Exception:  # noqa: BLE001
        cas = set()
    nifty5 = bi.fetch_5m("NIFTY 50")
    if nifty5.empty:
        return {"error": "no NIFTY 5-minute history (offline?)"}
    days = sorted(set(nifty5["dt"].dt.date))
    cap = risk.book_start("intraday")
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0, entries_today=0)
    k_atr = settings().get("guards", {}).get("intraday_stop_atr", 0)
    rows = []
    for k, sym in enumerate(syms):
        if progress:
            progress(k, len(syms), sym)
        df = bi.fetch_5m(sym)
        if df.empty:
            continue
        for d in days:
            real, nreal = bi._day(df, d), bi._day(nifty5, d)
            if len(real) < 20 or len(nreal) < 20:
                continue
            bars, c = mirror(real)
            nb, _ = mirror(nreal)
            ds = d.isoformat()
            prev = con.execute("SELECT high FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                               "ORDER BY date DESC LIMIT 1", (sym, ds)).fetchone()
            fb = pd.Timestamp(datetime.combine(d, flat_by(sym in cas)))
            for s in filter(None, [intra.orb15(sym, bars), intra.vwap_pullback(sym, bars, nb),
                                   intra.candle_support(sym, bars, (c - prev[0]) if prev else None)]):
                s = intra.widen_stop(s, bars, k_atr)
                end = pd.Timestamp(s.plan["signal_bar_end"])
                nxt = bars[bars["dt"] >= end]
                if nxt.empty:
                    continue
                entry_dt = nxt["dt"].iloc[0]
                m_entry = _slip(float(nxt["open"].iloc[0]), "equity_intraday", "BUY")   # adverse in the mirror
                if m_entry <= s.stop:
                    continue
                qty = risk.size(s, m_entry, acct)
                if qty <= 0:
                    continue
                m_exit, reason = bi._exit(s, m_entry, entry_dt, bars, fb)
                if m_exit is None:
                    continue
                m_exit = _slip(m_exit, "equity_intraday", "SELL")
                sell, buy = c - m_entry, c - m_exit                                      # real prices
                cost = ch.round_trip("equity_intraday", sell, buy, qty, direction="SHORT").total
                pnl = (sell - buy) * qty - cost
                so, ns = real[real["dt"] < end], nreal[nreal["dt"] < end]
                stock = (so["close"].iloc[-1] / so["open"].iloc[0] - 1) * 100
                nmove = (ns["close"].iloc[-1] / ns["open"].iloc[0] - 1) * 100 if len(ns) else 0.0
                rows.append({"date": ds, "symbol": sym, "setup": s.setup.replace("intra_", "short_"),
                             "pnl": round(pnl, 2), "reason": reason, "time": entry_dt.strftime("%H:%M"),
                             "stock_move": stock, "nifty_move": nmove,
                             "move_pct": (s.target - m_entry) / m_entry * 100})
    t = pd.DataFrame(rows)
    if t.empty:
        return {"error": "no trades"}
    split = days[int(len(days) * 0.7)].isoformat()
    weak = (t["nifty_move"] - t["stock_move"])          # how much weaker than Nifty (points)
    big = t["move_pct"] >= 1
    falling = t["nifty_move"] < -0.1
    groups = {"all short signals": t.index == t.index,
              "target >= 1%": big,
              "weaker than Nifty by 0.75+ pts, target >= 1%": big & (weak > 0.75),
              "+ only while Nifty is falling": big & (weak > 0.75) & falling,
              "only while Nifty is falling": falling}
    res = {"split_date": split, "days": [days[0].isoformat(), days[-1].isoformat(), len(days)], "groups": {},
           "by_setup": {}, "run_at": datetime.now().isoformat(timespec="seconds")}
    for name, m in groups.items():
        x = t[m]
        res["groups"][name] = {"older": _stats(x[x["date"] < split]), "unseen": _stats(x[x["date"] >= split])}
    for name, x in t.groupby("setup"):
        res["by_setup"][name] = {"older": _stats(x[x["date"] < split]), "unseen": _stats(x[x["date"] >= split])}
    kv_set(con, "short_backtest", json.dumps(res))
    res["_rows"] = rows
    return res
