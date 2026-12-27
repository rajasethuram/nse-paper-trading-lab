"""intra_gap_fade: sell short the stocks that jumped most at the open, buy them back the same day. ON TRIAL.

Rule (tradelab/research_day.py, 27 Dec 2026): among the 200 most traded stocks (no funds), the 4 with the biggest opening jump
of 1% or more over the previous close. Stop-loss 3% above the open. No profit target: closed by our normal
end-of-day exit. A jump of 18% or more is a split or bonus, not a gap.

Evidence: Rs 1 lakh made money every year 2020-2025 after charges, but about nothing in 2026, and it loses in 2026
when fills are 0.1% worse. So it is a paper trial to measure real fills, not a proven method.
Entry here is the 09:16 price (the first one we could really get), not the opening price the test had to use.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, time, timedelta

import pandas as pd

from ..market import round_to_tick
from .base import Signal

SETUP = "intra_gap_fade"
NAMES, UNIVERSE, MIN_GAP, MAX_GAP, STOP_PCT = 4, 200, 1.0, 18.0, 3.0
FAR_TARGET_PCT = 12.0              # the engine needs a target; this one is practically never reached
LATEST = time(9, 25)               # started later than this: the entry price is gone, no trade


def universe(con: sqlite3.Connection, d: date) -> list[str]:
    since = (d - timedelta(days=90)).isoformat()
    return [r[0] for r in con.execute(
        "SELECT symbol FROM daily_bars WHERE date>=? AND date<? AND series='EQ' "
        "AND COALESCE(isin,'') NOT LIKE 'INF%' GROUP BY symbol "     # INF = funds (gold, silver, index)
       
        "HAVING AVG(close)>=20 ORDER BY AVG(turnover) DESC LIMIT ?", (since, d.isoformat(), UNIVERSE))]


def candidates(con: sqlite3.Connection, d: date, preopen: dict[str, dict]) -> list[str]:
    """The biggest jumps in NSE's pre-open list. A few spares, because the real open can differ a little."""
    uni = set(universe(con, d))
    g = {s: float(x["gap_pct"]) for s, x in preopen.items() if s in uni and x.get("gap_pct") is not None}
    return [s for s in sorted(g, key=g.get, reverse=True) if 0.7 <= g[s] < MAX_GAP][:NAMES + 4]


def choose(con: sqlite3.Connection, d: date, bars: dict[str, pd.DataFrame]) -> list[Signal]:
    """The NAMES biggest real jumps, from each stock's first regular-session minute."""
    rows = []
    for s, b in bars.items():
        if b.empty or b["dt"].iloc[0].time() != time(9, 15) or b["dt"].iloc[-1].time() > LATEST:
            continue
        pc = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                         "ORDER BY date DESC LIMIT 1", (s, d.isoformat())).fetchone()
        o = float(b["open"].iloc[0])
        gap = (o / pc[0] - 1) * 100 if pc and pc[0] else 0
        if MIN_GAP <= gap < MAX_GAP:
            rows.append((gap, s, o, b["dt"].iloc[0]))
    out = []
    for gap, s, o, t0 in sorted(rows, reverse=True)[:NAMES]:
        out.append(Signal(s, "intraday", SETUP, "SHORT", "equity_intraday", "next_bar_open",
                          stop=round_to_tick(o * (1 + STOP_PCT / 100), "up"),
                          target=round_to_tick(o * (1 - FAR_TARGET_PCT / 100), "down"), ref_price=o,
                          score=round(gap, 2),
                          reasons=[f"opened {gap:.1f}% above yesterday's close, one of the {NAMES} biggest jumps",
                                   "stocks that jump at the open often slip back during the day (on trial)"],
                          plan={"exit": "intraday", "signal_bar_end": (t0 + pd.Timedelta(minutes=1)).isoformat(),
                                "stop_rule": f"{STOP_PCT:g}% above the open", "target_rule": "none: closed at day end"}))
    return out
