"""Reasons in plain words: only facts that stand out, only from earlier prices, and never a made-up one."""
from datetime import date, timedelta

import numpy as np

from tradelab import why

D = date(2026, 12, 29)


def _fill(con, n=20, sessions=40, special=None):
    rng = np.random.default_rng(1)
    for j in range(n):
        c = 100.0
        for i in range(sessions, 0, -1):
            x, last = (D - timedelta(days=i)).isoformat(), i == 1
            o = c * (1 + rng.normal(0, .001))
            c2 = o * (1 + rng.normal(0, .004))
            vol = 1e6
            if special and j == 0:
                o, c2 = c * 1.012, c * 1.001                       # opens high every day, then slides
                vol = 5e6 if last else 1e6
            con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume,turnover,isin) VALUES (?,?,'EQ',?,?,?,?,?,1e9,'INE1')",
                        (f"S{j}", x, o, max(o, c2) * 1.001, min(o, c2) * .9999, c2, vol))
            c = c2


def test_the_strongest_facts_are_named(con):
    _fill(con, special=True)
    assert why.reasons(con, D, ["S0"])["S0"].count(";") == 2
    w = why.reasons(con, D, ["S0"], most=7)["S0"]
    assert "often opens higher (+1.20%" in w and "times normal" in w and "slid after the open on 20 of 20 days" in w and "swings" not in w
    assert why.facts(con, D).loc["S0", "slid"] == 20


def test_only_earlier_prices(con):
    _fill(con)
    a = why.reasons(con, D, ["S1", "S2"])
    con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume,turnover) SELECT symbol,?,'EQ',500,900,1,2,9e9,9e12 FROM daily_bars "
                "WHERE date=?", (D.isoformat(), (D - timedelta(days=1)).isoformat()))
    assert why.reasons(con, D, ["S1", "S2"]) == a


def test_unknown_stock_or_no_history(con):
    assert why.reasons(con, D, ["NEW"]) == {"NEW": "many small signals together"}
    _fill(con)
    assert why.reasons(con, D, ["NEW"])["NEW"] == "many small signals together"
