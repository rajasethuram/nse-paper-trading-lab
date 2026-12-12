"""Extra safety checks before any new paper entry (all run from the day's data; no look-ahead).

1. Market mood (regime): Nifty 50 trend + price-only distribution days + India VIX -> 0-5 score, a label and an
   exposure ceiling (share of capital that may be in positions, and share of the daily entry caps).
   Ideas from the market-regime skill (claude-trading-skills-india): distribution clusters, 50/200 DMA,
   VIX >= 22 caps exposure at 50%. Without index volume we use the price-only reading and say so.
2. Event check: no new entry in a stock whose board meets for financial results today or within the next
   trading days (NSE event calendar); monthly F&O expiry and RBI policy days lower the quality score.
3. Correlation check: no new position that moves with what we already hold (60-day daily returns).
4. Quality score 0-100 for an intraday signal: daily trend, index alignment, signal-bar volume, the setup's
   own track record and event penalties. Signals below min_quality are recorded but not traded.
Paper trading only.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timedelta

import pandas as pd

from .config import settings
from .db import kv_get, kv_set, log
from .market import is_trading_day, next_trading_day, previous_trading_day


def _cfg() -> dict:
    return settings().get("guards", {})


# ------------------------------------------------------------------ 1. market mood

CEILING = {5: 1.0, 4: 0.8, 3: 0.6, 2: 0.4, 1: 0.25, 0: 0.25}


def regime(con: sqlite3.Connection, d: date) -> dict:
    """Mood for session d, from closes up to the previous session. Cached per day in kv."""
    key = f"regime_{d.isoformat()}"
    cached = kv_get(con, key)
    if cached:
        return json.loads(cached)
    nf = pd.read_sql_query("SELECT date, high, low, close, prev_close FROM index_bars WHERE name='Nifty 50' "
                           "AND date<? ORDER BY date", con, params=[d.isoformat()])
    if len(nf) < 210:
        return {"score": None, "label": "unknown", "ceiling": 1.0, "why": ["not enough Nifty history"]}
    c = nf["close"]
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    last = nf.iloc[-1]
    r = (nf["close"] / nf["prev_close"] - 1) * 100
    lower_half = nf["close"] < (nf["high"] + nf["low"]) / 2
    dist = int(((r <= -0.75) & lower_half).tail(25).sum())
    vix_row = con.execute("SELECT close FROM index_bars WHERE name='India VIX' AND date<? ORDER BY date DESC LIMIT 1",
                          (d.isoformat(),)).fetchone()
    vix = float(vix_row[0]) if vix_row else None
    checks = {
        "Nifty above 50-day average": bool(last["close"] > sma50),
        "Nifty above 200-day average": bool(last["close"] > sma200),
        "50-day above 200-day average": bool(sma50 > sma200),
        "3 or fewer heavy-selling days in 25 (price-only)": dist <= 3,
        "India VIX below 17": vix is not None and vix < 17,
    }
    score = sum(checks.values())
    ceiling = CEILING[score]
    if vix is not None and vix >= 22:
        ceiling = min(ceiling, 0.5)
    label = "uptrend" if score >= 4 else "caution" if score == 3 else "correction"
    out = {"score": score, "label": label, "ceiling": ceiling, "vix": vix, "dist_days": dist,
           "nifty": float(last["close"]), "sma50": round(float(sma50), 1), "sma200": round(float(sma200), 1),
           "checks": checks, "as_of": last["date"]}
    kv_set(con, key, json.dumps(out))
    return out


# ------------------------------------------------------------------ 2. events

def monthly_expiry(d: date) -> date:
    """NSE monthly F&O expiry: last Tuesday of the month, moved to the previous trading day on a holiday.
    (Expiry weekday is a rule NSE has changed before: check settings [guards] expiry_weekday.)"""
    wd = int(_cfg().get("expiry_weekday", 1))           # Monday=0 ... Tuesday=1
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    x = nxt - timedelta(days=1)
    while x.weekday() != wd:
        x -= timedelta(days=1)
    while not is_trading_day(x):
        x = previous_trading_day(x)
    return x


def board_meetings(con: sqlite3.Connection, d: date) -> list[dict]:
    """NSE event calendar (upcoming board meetings), fetched once a day. Empty when offline."""
    key = f"events_{d.isoformat()}"
    cached = kv_get(con, key)
    if cached:
        return json.loads(cached)
    if os.environ.get("TRADELAB_OFFLINE"):
        return []
    try:
        from .data.nse_http import shared
        r = shared().get("https://www.nseindia.com/api/event-calendar", api=True,
                         headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-event-calendar"})
        rows = r.json() if r.status_code == 200 else []
        out = [{"symbol": x.get("symbol"), "purpose": x.get("purpose") or "", "date": x.get("date")}
               for x in rows if isinstance(x, dict)]
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "events", f"event calendar fetch failed: {exc!r}")
        return []
    kv_set(con, key, json.dumps(out))
    return out


def results_within(con: sqlite3.Connection, symbol: str, d: date, sessions: int) -> str | None:
    """Date string if the stock's board meets on financial results within `sessions` trading days from d."""
    last = d
    for _ in range(max(0, sessions)):
        last = next_trading_day(last)
    for e in board_meetings(con, d):
        if e["symbol"] != symbol or "result" not in e["purpose"].lower():
            continue
        try:
            ed = datetime.strptime(e["date"], "%d-%b-%Y").date()
        except (TypeError, ValueError):
            continue
        if d <= ed <= last:
            return e["date"]
    return None


def event_block(con: sqlite3.Connection, symbol: str, d: date, style: str) -> str | None:
    """Reason to refuse a new entry because of a results event, else None."""
    n = int(_cfg().get("results_sessions_swing", 3)) if style == "swing" else 0
    when = results_within(con, symbol, d, n)
    if when:
        return f"results board meeting on {when}: no new {style} entry around results"
    return None


def day_flags(d: date) -> list[str]:
    flags = []
    if d == monthly_expiry(d):
        flags.append("monthly F&O expiry day")
    if d.isoformat() in set(_cfg().get("rbi_policy_dates", [])):
        flags.append("RBI policy day")
    return flags


# ------------------------------------------------------------------ 3. correlation

def _returns(con: sqlite3.Connection, symbol: str, d: str, n: int = 60) -> pd.Series:
    df = pd.read_sql_query("SELECT date, close, prev_close FROM daily_bars WHERE symbol=? AND series='EQ' "
                           "AND date<? ORDER BY date DESC LIMIT ?", con, params=[symbol, d, n])
    s = (df["close"] / df["prev_close"] - 1).replace([float("inf"), -float("inf")], pd.NA)
    return pd.Series(s.to_numpy(), index=df["date"]).dropna()


def correlation_block(con: sqlite3.Connection, symbol: str, d: str) -> str | None:
    """Refuse if the new stock moves almost in step with an open position, or with two or more of them."""
    c = _cfg()
    hard, soft, max_soft = float(c.get("corr_block", 0.85)), float(c.get("corr_warn", 0.7)), int(c.get("corr_max_similar", 2))
    open_syms = [r[0] for r in con.execute("SELECT DISTINCT symbol FROM trades WHERE status='open' AND symbol!=?",
                                           (symbol,))]
    if not open_syms:
        return None
    me = _returns(con, symbol, d)
    if len(me) < 30:
        return None
    similar = []
    for s in open_syms:
        other = _returns(con, s, d)
        j = pd.concat([me, other], axis=1, join="inner").dropna()
        if len(j) < 30:
            continue
        rho = float(j.iloc[:, 0].astype(float).corr(j.iloc[:, 1].astype(float)))
        if rho >= hard:
            return f"moves with open {s} (correlation {rho:.2f} >= {hard})"
        if rho >= soft:
            similar.append(f"{s} {rho:.2f}")
    if len(similar) >= max_soft:
        return f"moves with {len(similar)} open positions ({', '.join(similar)})"
    return None


# ------------------------------------------------------------------ 4. quality score

def setup_track(con: sqlite3.Connection, setup: str) -> tuple[int, float | None]:
    r = con.execute("SELECT COUNT(*), AVG(net_pnl > 0) FROM trades WHERE setup=? AND status='closed'",
                    (setup,)).fetchone()
    return int(r[0] or 0), (float(r[1]) if r[1] is not None else None)


def daily_trend(con: sqlite3.Connection, symbol: str, d: str) -> tuple[bool, bool]:
    df = pd.read_sql_query("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                           "ORDER BY date DESC LIMIT 60", con, params=[symbol, d])
    if len(df) < 50:
        return False, False
    c = df["close"].iloc[::-1].reset_index(drop=True)
    ema20 = c.ewm(span=20, adjust=False).mean().iloc[-1]
    sma50 = c.rolling(50).mean().iloc[-1]
    return bool(c.iloc[-1] > ema20), bool(ema20 > sma50)


def quality(con: sqlite3.Connection, sig, bars5: pd.DataFrame | None, index_up: bool | None, d: date) -> dict:
    """0-100. Parts: daily trend 25, index alignment 25, signal-bar volume 25, setup track record 25,
    minus 10 per event flag (expiry / RBI day)."""
    parts = {}
    above20, ema_up = daily_trend(con, sig.symbol, d.isoformat())
    parts["daily trend"] = 12.5 * above20 + 12.5 * ema_up
    parts["Nifty with us"] = 25.0 if index_up else 0.0 if index_up is False else 12.5
    vol = 12.5
    end = (sig.plan or {}).get("signal_bar_end")
    if bars5 is not None and len(bars5) and end:
        b = bars5[bars5["dt"] + pd.Timedelta(minutes=5) <= pd.Timestamp(end)]
        if len(b) >= 4 and b["volume"].iloc[:-1].mean() > 0:
            rv = float(b["volume"].iloc[-1] / b["volume"].iloc[:-1].mean())
            vol = min(rv / 2.0, 1.0) * 25
    parts["signal volume"] = round(vol, 1)
    n, win = setup_track(con, sig.setup)
    parts["setup record"] = 12.5 if n < 20 or win is None else round(min(win / 0.5, 2.0) * 12.5, 1)
    flags = day_flags(d)
    parts["event penalty"] = -10.0 * len(flags)
    score = max(0.0, min(100.0, sum(parts.values())))
    return {"score": round(score, 1), "parts": parts, "flags": flags, "min": float(_cfg().get("min_quality", 60))}
