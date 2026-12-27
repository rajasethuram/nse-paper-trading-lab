"""Swing trades when prices go wrong: splits, one bad price, a real collapse."""
from datetime import date

import pytest

from tradelab import engine


def _hold(con, closes, entry=100.0):
    con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop, target, risk_per_unit, plan,"
                " session_date) VALUES ('X','s','swing','equity_delivery','LONG',100,'2026-01-05T09:15:00',?,90,130,10,'{\"max_days\": 20}','2026-01-05')", (entry,))
    for i, c in enumerate(closes):
        con.execute("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close) VALUES ('X',?,'EQ',?,?,?,?,?)",
                    (f"2026-01-{5 + i:02d}", c, c * 1.01, c * 0.99, c, c))


def _run(con, *days):
    for x in days:
        engine.swing_manage(con, date(2026, 1, x))
    return con.execute("SELECT * FROM trades").fetchone()


def test_split_is_not_a_loss(con):
    _hold(con, [100, 102, 51, 52])
    assert _run(con, 5, 6)["status"] == "open"
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES ('X', '2026-01-07', 0.5)")
    t = _run(con, 7, 7, 8)                                           # one evening runs twice
    assert (t["status"], t["qty"], t["entry_price"], t["stop"], t["target"]) == ("open", 200, 50, 45, 65)


def test_split_listed_late_and_one_wrong_price(con):
    _hold(con, [100, 102, 10, 101, 50.5, 51])
    assert _run(con, 5, 6, 7, 8, 9)["status"] == "open"              # 10 is a wrong price; 50.5 is a split NSE has not listed yet
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES ('X', '2026-01-09', 0.5)")
    t = _run(con, 10)
    assert (t["status"], t["qty"]) == ("open", 200)


def test_a_real_collapse_is_sold(con):
    _hold(con, [100, 102, 40, 41, 40.5])
    t = _run(con, 5, 6, 7, 8, 9)
    assert t["status"] == "closed" and t["exit_price"] == pytest.approx(40.5, rel=0.01)          # third day at the new level, minus slippage
