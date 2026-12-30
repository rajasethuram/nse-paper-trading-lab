"""Data for the graphical views: market heat-map, play-the-day replay, idea bubbles."""
from __future__ import annotations

import calendar
import json
import re
import sqlite3
from datetime import datetime

SESSION_OPEN, SESSION_CLOSE = 33300, 55800      # 09:15 and 15:30 as seconds of the (IST-clock) day
PERIOD_BACK = {"1d": 1, "1w": 5, "1m": 21, "3m": 63}


def _day_epoch(day: str) -> int:
    return calendar.timegm(datetime.fromisoformat(day[:10]).timetuple())


def market_map(con: sqlite3.Connection, period: str = "1d", top_other: int = 120) -> dict:
    """Every liquid stock with its sector, move over the period and traded value (tile size)."""
    back = PERIOD_BACK.get(period, 1)
    dates = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT ?", (back + 1,))]
    if len(dates) < 2:
        return {"date": None, "period": period, "stocks": []}
    d, ref = dates[0], dates[-1]
    con.execute("CREATE TABLE IF NOT EXISTS sectors (symbol TEXT PRIMARY KEY, sector TEXT, sub_sector TEXT, updated TEXT)")
    rows = con.execute(
        "SELECT b.symbol, b.close, b.prev_close, b.turnover, s.sector, r.close AS ref_close "
        "FROM daily_bars b LEFT JOIN sectors s ON s.symbol=b.symbol "
        "LEFT JOIN daily_bars r ON r.symbol=b.symbol AND r.date=? "
        "WHERE b.date=? AND b.series='EQ' AND b.turnover > 0", (ref, d)).fetchall()
    traded = {r[0] for r in con.execute("SELECT DISTINCT symbol FROM trades WHERE session_date=? OR date(exit_time)=?", (d, d))}
    holding = {r[0] for r in con.execute("SELECT DISTINCT symbol FROM trades WHERE status='open'")}
    out, other = [], []
    for sym, close, prev, turnover, sector, ref_close in rows:
        base = prev if period == "1d" else ref_close
        if not base or not close:
            continue
        x = {"s": sym, "sector": sector or "Other", "close": close, "chg": round((close / base - 1) * 100, 2),
             "val": round(turnover / 1e7, 2), "traded": sym in traded, "holding": sym in holding}
        (out if sector else other).append(x)
    other.sort(key=lambda x: -x["val"])
    out += other[:top_other]
    up = sum(1 for x in out if x["chg"] > 0)
    return {"date": d, "since": ref if period != "1d" else None, "period": period, "stocks": out, "up": up, "down": len(out) - up}


def replay(con: sqlite3.Connection, day: str | None = None) -> dict:
    """Trades of one session plus the 1-minute bars of those stocks and Nifty, to animate the day."""
    days = [r[0] for r in con.execute(
        "SELECT DISTINCT session_date FROM trades WHERE style='intraday' ORDER BY session_date DESC LIMIT 60")]
    day = day or (days[0] if days else None)
    if not day:
        return {"day": None, "days": [], "trades": [], "bars": {}}
    trades = [dict(r) for r in con.execute(
        "SELECT id, symbol, setup, direction, qty, entry_time, entry_price, stop, target, exit_time, exit_price, exit_reason, "
        "charges, net_pnl FROM trades WHERE style='intraday' AND session_date=? ORDER BY entry_time", (day,))]
    t0 = _day_epoch(day)
    for t in trades:
        t["entry_ts"] = calendar.timegm(datetime.fromisoformat(t["entry_time"][:19]).timetuple())
        t["exit_ts"] = calendar.timegm(datetime.fromisoformat(t["exit_time"][:19]).timetuple()) if t["exit_time"] else None
    bars: dict[str, list] = {}
    for sym in sorted({t["symbol"] for t in trades} | {"NIFTY 50"}):
        rows = con.execute("SELECT ts, open, high, low, close FROM intraday_bars WHERE symbol=? AND ts>=? AND ts<? "
                           "ORDER BY ts", (sym, t0 + SESSION_OPEN, t0 + SESSION_CLOSE)).fetchall()
        if rows:
            bars[sym] = [list(r) for r in rows]
    return {"day": day, "days": days, "start": t0 + SESSION_OPEN, "end": t0 + SESSION_CLOSE, "trades": trades, "bars": bars}


QUALITY = re.compile(r"quality (\d+(?:\.\d+)?)/100")


def skip_group(note: str | None) -> str:
    n = note or ""
    if "quality" in n:
        return "Quality too low"
    if n.startswith("Brokers refuse"):
        return "Brokers refuse to sell it first"
    if "switched off" in n:
        return "Method switched off"
    if "swing 4 rules" in n or "rules" in n:
        return "Failed the swing rules"
    if "loss cap" in n:
        return "Daily loss limit"
    if "reward:risk" in n:
        return "Reward too small vs risk"
    if "size is zero" in n or "free cash" in n:
        return "No money left"
    if re.search(r"sector .* full", n):
        return "Sector already full"
    if "already holding" in n:
        return "Already owned"
    if "charges" in n:
        return "Target too small"
    if "a day" in n or "entries" in n:
        return "Daily limit hit"
    return "Other rule"


def ideas(con: sqlite3.Connection, day: str | None = None) -> dict:
    """Every idea of a session with its quality score and outcome group, for the bubble view."""
    days = [r[0] for r in con.execute("SELECT DISTINCT session_date FROM predictions WHERE status!='pending' "
                                      "ORDER BY session_date DESC LIMIT 30")]
    day = day or (days[0] if days else con.execute("SELECT MAX(session_date) FROM predictions").fetchone()[0])
    out = []
    for r in con.execute("SELECT id, symbol, setup, style, trigger_price, stop, target, status, status_note, reasons "
                         "FROM predictions WHERE session_date=? ORDER BY id", (day,)):
        d = dict(r)
        reasons = json.loads(d["reasons"]) if d["reasons"] and d["reasons"].startswith("[") else [d["reasons"] or ""]
        m = QUALITY.search(" ".join(reasons))
        d["quality"] = float(m.group(1)) if m else None
        d["reasons"] = reasons
        d["group"] = ("Bought" if d["status"] == "triggered" else
                      skip_group(d["status_note"]) if d["status"] == "blocked" else "Waiting for price")
        out.append(d)
    pnl = {(r[0], r[1]): r[2] for r in con.execute(
        "SELECT symbol, setup, net_pnl FROM trades WHERE session_date=?", (day,))}
    for d in out:
        d["net_pnl"] = pnl.get((d["symbol"], d["setup"]))
    return {"day": day, "days": days, "ideas": out}


def market_day(con: sqlite3.Connection, day: str) -> dict:
    """Nifty 50 move and up/down count of stocks for one session (or the latest one before it)."""
    n = con.execute("SELECT date, close, prev_close FROM index_bars WHERE name='Nifty 50' AND date<=? "
                    "ORDER BY date DESC LIMIT 1", (day,)).fetchone()
    b = con.execute("SELECT SUM(close>prev_close), SUM(close<prev_close), COUNT(*) FROM daily_bars "
                    "WHERE date=? AND series='EQ' AND prev_close>0", (day,)).fetchone()
    out = {"day": day, "nifty": None, "up": b[0] or 0, "down": b[1] or 0, "total": b[2] or 0}
    if n and n[2]:
        out["nifty"] = {"date": n[0], "close": n[1], "chg": round((n[1] / n[2] - 1) * 100, 2)}
    return out


def swing_timeline(con: sqlite3.Connection) -> dict:
    """Every swing trade with daily closes of its stock, to draw the swing book over days.
    Raw (unadjusted) closes: trade prices are stored raw too."""
    trades = [dict(r) for r in con.execute(
        "SELECT id, symbol, setup, qty, substr(entry_time,1,10) entry_date, entry_price, stop, target, "
        "substr(exit_time,1,10) exit_date, exit_price, exit_reason, charges, net_pnl, status, plan "
        "FROM trades WHERE style!='intraday' ORDER BY entry_time, id")]
    if not trades:
        return {"days": [], "trades": [], "closes": {}}
    first = min(t["entry_date"] for t in trades)
    last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM index_bars WHERE name='Nifty 50' AND date>=? AND date<=? "
                                      "ORDER BY date", (first, last))]
    closes: dict[str, dict] = {}
    for sym in {t["symbol"] for t in trades}:
        closes[sym] = {d: c for d, c in con.execute(
            "SELECT date, close FROM daily_bars WHERE symbol=? AND series IN ('EQ','BE') AND date>=? AND date<=? "
            "ORDER BY date", (sym, first, last))}
    nifty = {d: c for d, c in con.execute("SELECT date, close FROM index_bars WHERE name='Nifty 50' AND date>=? "
                                          "AND date<=?", (first, last))}
    for t in trades:
        try:
            t["max_days"] = int(json.loads(t.pop("plan") or "{}").get("max_days", 20))
        except (ValueError, TypeError):
            t["max_days"] = None
    return {"days": days, "trades": trades, "closes": closes, "nifty": nifty, "last": last}
