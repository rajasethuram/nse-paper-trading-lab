"""The reason for each day trade in plain words.

The brain adds up 452 formulas, so there is no single reason. These six facts explain about a third of its choice (measured on
2022-2026): it likes stocks that open high and slide during the day, swing a lot, trade heavily and closed weak. For each pick the
strongest facts are named, with their numbers. If none stands out, that is said too.
"""
from __future__ import annotations

import sqlite3
from datetime import date

import numpy as np
import pandas as pd

# fact: weight in the brain's choice (sign = direction), from research/learning_speed_and_delay_2026-12-28.md
WEIGHT = {"rose": 0.325, "close": -0.298, "swing": 0.271, "gap": 0.178, "night": 0.175, "volume": 0.164, "day": -0.091}
STANDS_OUT = 0.2                       # rank at least this far from the middle (0.5 = the most extreme of the 200)
DAYS = 60
WORTH_SAYING = {"rose": 1.0, "swing": 2.0, "gap": 0.4, "night": 0.1, "volume": 1.2}          # smaller than this is not a reason


def facts(con: sqlite3.Connection, d: date, stocks: int = 200) -> pd.DataFrame:
    """One row per stock (the 200 most traded), from prices before d only."""
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<? ORDER BY date DESC LIMIT ?", (d.isoformat(), DAYS))]
    if len(days) < 25:
        return pd.DataFrame()
    df = pd.read_sql_query("SELECT symbol, date, open, high, low, close, volume, turnover FROM daily_bars WHERE series='EQ' AND date>=? AND date<? "
                           "AND (isin IS NULL OR isin NOT LIKE 'INF%')", con, params=[days[-1], d.isoformat()])
    keep = df.groupby("symbol")["turnover"].sum().nlargest(stocks).index
    p = {k: df[df["symbol"].isin(keep)].pivot(index="date", columns="symbol", values=k).astype(float) for k in ("open", "high", "low", "close", "volume")}
    o, h, l, c, v = (p[k] for k in ("open", "high", "low", "close", "volume"))
    ret, gap, day = c / c.shift(1) - 1, o / c.shift(1) - 1, c / o - 1
    ret, gap = ret.where(ret.abs() < .25), gap.where(gap.abs() < .25)          # a split is not a move
    return pd.DataFrame({"rose": ret.iloc[-1] * 100, "close": ((c - l) / (h - l).replace(0, np.nan)).iloc[-1], "swing": ret.tail(20).std() * 100,
                         "gap": gap.iloc[-1] * 100, "night": gap.tail(20).mean() * 100, "volume": (v / v.rolling(20, min_periods=10).mean()).iloc[-1],
                         "day": day.tail(20).mean() * 100, "slid": (c < o).tail(20).sum(), "seen": c.tail(20).notna().sum()})


def _words(fact: str, x: pd.Series) -> str:
    return {"rose": f"rose {x['rose']:.1f}% the day before", "close": "closed near its low of the day", "swing": f"swings a lot (about {x['swing']:.1f}% a day)",
            "gap": f"opened {x['gap']:.1f}% higher the day before", "night": f"often opens higher ({x['night']:+.2f}% on average)",
            "volume": f"trading was {x['volume']:.1f} times normal", "day": f"slid after the open on {int(x['slid'])} of {int(x['seen'])} days"}[fact]


def reasons(con: sqlite3.Connection, d: date, symbols: list[str], most: int = 3) -> dict[str, str]:
    f = facts(con, d)
    out = {}
    for s in symbols:
        if f.empty or s not in f.index:
            out[s] = "many small signals together"
            continue
        r = (f[list(WEIGHT)].rank(pct=True) - 0.5).loc[s]
        x = f.loc[s]
        good = {k: r[k] * w for k, w in WEIGHT.items() if pd.notna(r[k]) and r[k] * np.sign(w) >= STANDS_OUT}
        good = {k: v for k, v in good.items() if x[k] >= WORTH_SAYING.get(k, -99) and not (k == "close" and x[k] > 0.35)
                and not (k == "day" and x[k] >= -0.05)}
        best = sorted(good, key=lambda k: -good[k])[:most]
        out[s] = "; ".join(_words(k, x) for k in best) if best else "many small signals together, none stands out"
    return out
