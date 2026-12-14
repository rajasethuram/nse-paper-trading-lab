"""Candles, trades and quotes for the dashboard's Chart page.

Times: intraday_bars.ts is epoch seconds of the IST clock (NSE chart style), so it is passed through
unchanged and the browser chart shows IST. Trade times (ISO, IST, no zone) are converted the same way.
"""
from __future__ import annotations

import calendar
import sqlite3
from datetime import datetime

import pandas as pd

INDEX_DAILY = {"NIFTY 50": "Nifty 50", "NIFTY BANK": "Nifty Bank", "INDIA VIX": "India VIX"}
TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900}


def _ist_epoch(iso: str | None) -> int | None:
    if not iso:
        return None
    return calendar.timegm(datetime.fromisoformat(iso[:19]).timetuple())


def daily(con: sqlite3.Connection, symbol: str, limit: int = 750) -> list[dict]:
    if symbol in INDEX_DAILY:
        rows = con.execute("SELECT date, open, high, low, close, NULL AS volume FROM index_bars WHERE name=? "
                           "ORDER BY date DESC LIMIT ?", (INDEX_DAILY[symbol], limit)).fetchall()
        return [{"time": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]}
                for r in reversed(rows) if r[1] is not None]
    # stocks: split/bonus-adjusted, same as the profile and the setups use
    from .data.store import adjusted_history
    df = adjusted_history(con, symbol, limit)
    if df.empty:
        return []
    df = df.dropna(subset=["open"])
    return [{"time": r.date, "open": round(r.open, 2), "high": round(r.high, 2), "low": round(r.low, 2),
             "close": round(r.close, 2), "volume": None if pd.isna(r.volume) else int(r.volume)} for r in df.itertuples()]


def intraday(con: sqlite3.Connection, symbol: str, tf: str = "5m", days: int = 5, day: str | None = None) -> list[dict]:
    step = TF_SECONDS[tf]
    if day:   # one given session only (trade cards)
        t0 = calendar.timegm(datetime.fromisoformat(day[:10]).timetuple())
        rows = con.execute("SELECT ts, open, high, low, close, volume FROM intraday_bars WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts",
                           (symbol, t0, t0 + 86400)).fetchall()
        return _bucket(rows, step)
    last = con.execute("SELECT MAX(ts) FROM intraday_bars WHERE symbol=?", (symbol,)).fetchone()[0]
    if last is None:
        return []
    day_starts = [r[0] for r in con.execute(
        "SELECT DISTINCT ts/86400*86400 d FROM intraday_bars WHERE symbol=? AND ts>=? ORDER BY d DESC LIMIT ?",
        (symbol, last - 40 * 86400, days))]
    rows = con.execute("SELECT ts, open, high, low, close, volume FROM intraday_bars WHERE symbol=? AND ts>=? ORDER BY ts",
                       (symbol, min(day_starts))).fetchall()
    return _bucket(rows, step)


def _bucket(rows, step: int) -> list[dict]:
    out: list[dict] = []
    for ts, o, h, l, c, v in rows:
        if not 33300 <= ts % 86400 < 55800:   # keep 09:15-15:30 only (closing-session ticks distort the chart)
            continue
        b = ts - ts % step
        if out and out[-1]["time"] == b:
            x = out[-1]
            x["high"], x["low"], x["close"] = max(x["high"], h), min(x["low"], l), c
            x["volume"] = (x["volume"] or 0) + (v or 0)
        else:
            out.append({"time": b, "open": o, "high": h, "low": l, "close": c, "volume": v or 0})
    return out


def trades_for(con: sqlite3.Connection, symbol: str) -> list[dict]:
    rows = con.execute("SELECT id, setup, style, direction, qty, entry_time, entry_price, stop, target, exit_time, "
                       "exit_price, exit_reason, net_pnl, status FROM trades WHERE symbol=? ORDER BY entry_time",
                       (symbol,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["entry_ts"], d["exit_ts"] = _ist_epoch(d["entry_time"]), _ist_epoch(d["exit_time"])
        out.append(d)
    return out


def latest_idea(con: sqlite3.Connection, symbol: str) -> dict | None:
    r = con.execute("SELECT session_date, setup, style, trigger_price, stop, target, status, status_note, reasons "
                    "FROM predictions WHERE symbol=? ORDER BY session_date DESC, id DESC LIMIT 1", (symbol,)).fetchone()
    return dict(r) if r else None


def build(con: sqlite3.Connection, symbol: str, tf: str = "1d", days: int = 5, day: str | None = None) -> dict:
    symbol = symbol.upper().strip()
    candles = daily(con, symbol) if tf == "1d" else intraday(con, symbol, tf, days, day)
    return {"symbol": symbol, "tf": tf, "candles": candles, "trades": trades_for(con, symbol),
            "idea": latest_idea(con, symbol), "has_intraday": bool(
                con.execute("SELECT 1 FROM intraday_bars WHERE symbol=? LIMIT 1", (symbol,)).fetchone())}


def quotes(con: sqlite3.Connection, symbols: list[str]) -> dict[str, dict]:
    """Last price and change vs the previous daily close; uses today's 1-minute bars when newer."""
    out: dict[str, dict] = {}
    for s in symbols:
        d = daily(con, s, limit=2)
        if not d:
            continue
        last, prev = d[-1], (d[-2]["close"] if len(d) > 1 else None)
        q = {"price": last["close"], "prev": prev, "asof": last["time"]}
        it = con.execute("SELECT ts, close FROM intraday_bars WHERE symbol=? AND ts % 86400 < 55800 ORDER BY ts DESC LIMIT 1", (s,)).fetchone()
        if it and datetime.utcfromtimestamp(it[0]).date().isoformat() > last["time"]:
            q.update(price=it[1], prev=last["close"], asof=datetime.utcfromtimestamp(it[0]).strftime("%Y-%m-%d %H:%M"))
        q["chg_pct"] = round((q["price"] / q["prev"] - 1) * 100, 2) if q["prev"] else None
        out[s] = q
    return out
