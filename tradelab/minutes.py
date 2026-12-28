"""Our own history of 1-minute prices, for later tests (a neural brain needs about a year of them).

NSE's chart site keeps only about 20 sessions, so every evening the 18:30 job saves the 200 most traded stocks, the day's
brain picks and Nifty. One small file a day in data/minutes (never in git): prices as whole paise, about 1 MB.
Days the phone missed are fetched later, while NSE still has them.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np

from .config import path
from .db import kv_get, log
from .market import is_trading_day, now

STOCKS, FIRST, LAST = 200, 9 * 60 + 15, 15 * 60 + 30
NSE_KEEPS = 18                # sessions we may still ask for
PER_EVENING = 5               # about 90 seconds of polite requests for each day
GOAL = 250                    # sessions before a minute-by-minute brain is worth testing


def folder() -> Path:
    p = path("db").parent / "minutes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def saved() -> list[str]:
    return sorted(f.stem for f in folder().glob("20*.npz"))


def names(con: sqlite3.Connection, d: str) -> list[str]:
    """The 200 most traded stocks of the 60 sessions up to d, plus that day's brain picks."""
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC LIMIT 60", (d,))]
    if not days:
        return []
    rows = con.execute("SELECT symbol FROM daily_bars WHERE date>=? AND date<=? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
                       "GROUP BY symbol ORDER BY SUM(turnover) DESC LIMIT ?", (days[-1], d, STOCKS)).fetchall()
    out = [r[0] for r in rows]
    import json
    picks = json.loads(kv_get(con, f"day_brain:{d}") or "{}").get("picks", [])
    return list(dict.fromkeys(out + [p[0] for p in picks] + ["NIFTY 50"]))


def pack(candles: list[dict]) -> np.ndarray:
    """375 rows (09:15 to 15:29) of open, high, low, close in paise and volume; a minute without a trade is all zero."""
    a = np.zeros((LAST - FIRST, 5), dtype="int32")
    for c in candles:
        m = (c["time"] // 60000) % 1440 - FIRST
        if 0 <= m < len(a) and c.get("close"):
            a[m] = [round(c[k] * 100) for k in ("open", "high", "low", "close")] + [min(int(c.get("volume") or 0), 2**31 - 1)]
    return a


def save_day(con: sqlite3.Connection, d: date) -> int:
    from .data import nse_chart
    got, bars, failed = [], [], 0
    for s in names(con, d.isoformat()):
        try:
            a = pack(nse_chart.candles(s, d))
        except Exception:  # noqa: BLE001
            failed += 1
            if failed >= 15 and not got:              # NSE's chart site is down or refusing: do not keep asking
                break
            continue
        if a.any():
            got.append(s)
            bars.append(a)
    if len(got) < 50:                                 # too little to be a real day: try again tomorrow
        return 0
    f = folder() / f"{d}.npz"
    tmp = f.with_name(f"part-{d}.npz")
    np.savez_compressed(tmp, symbols=np.array(got), bars=np.stack(bars))
    tmp.replace(f)
    return len(got)


def load(d: str) -> tuple[list[str], np.ndarray]:
    with np.load(folder() / f"{d}.npz") as z:
        return [str(s) for s in z["symbols"]], z["bars"]


def catch_up(con: sqlite3.Connection) -> dict:
    """Save today first, then the oldest missed day NSE still has."""
    if os.environ.get("TRADELAB_OFFLINE"):
        return {}
    t, have = now(), set(saved())
    days, x = [], t.date().toordinal()
    while len(days) < NSE_KEEPS:
        d = date.fromordinal(x)
        if is_trading_day(d) and not (d == t.date() and t.strftime("%H:%M") < "15:45"):
            days.append(d)
        x -= 1
    todo = [d for d in days if d.isoformat() not in have]
    todo = todo[:1] + todo[:0:-1]
    out = {}
    for d in todo[:PER_EVENING]:
        out[d.isoformat()] = n = save_day(con, d)
        log(con, "info" if n else "warning", "minutes", f"1-minute prices of {d}: {n} stocks saved")
        con.commit()
    return out


def status() -> dict:
    s = saved()
    return {"days": len(s), "goal": GOAL, "last": s[-1] if s else None}
