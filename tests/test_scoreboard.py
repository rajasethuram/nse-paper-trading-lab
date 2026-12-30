"""The 6-month test: only trades made inside the test count, and nothing is called ready early."""
from datetime import datetime

import pytest

from tradelab import momentum_book, scoreboard as sb, story
from tradelab.market import IST


def _t(con, style, pnl, entry, exit_):
    con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop, target, risk_per_unit,"
                " session_date, exit_time, exit_price, net_pnl, charges, status) VALUES ('A','m',?,'x','LONG',1,?,100,95,110,5,?,?,1,?,1,'closed')",
                (style, entry + "T09:15:00", entry, exit_ + "T15:00:00", pnl))


def _at(monkeypatch, y, m, d):
    monkeypatch.setattr(sb, "now", lambda: datetime(y, m, d, 21, 0, tzinfo=IST))


def _nifty(con, rows):
    for d, c in rows:
        con.execute("INSERT INTO index_bars(name, date, open, high, low, close, prev_close) VALUES ('Nifty 50',?,?,?,?,?,?)", (d, c, c, c, c, c))


def _get(con):
    momentum_book._ensure(con)
    r = sb.build(con, story.trades(con))
    return r, {b["name"]: b for b in r["books"]}


def test_before_the_start(con, monkeypatch):
    _at(monkeypatch, 2026, 12, 27)
    _t(con, "intraday", -500, "2026-12-08", "2026-12-08")
    r, b = _get(con)
    assert r["day"] == 0 and 115 < r["days"] <= 133 and r["total_net"] == 0
    assert all(x["verdict"] == "waiting" for x in b.values())


def test_counts_only_the_test_and_compares_with_nifty(con, monkeypatch):
    _at(monkeypatch, 2027, 1, 29)
    _nifty(con, [("2026-12-24", 100), ("2026-12-31", 101), ("2027-01-29", 102)])
    _t(con, "swing", -9000, "2026-12-22", "2027-01-04")                       # opened before the test
    _t(con, "intraday", 400, "2026-12-29", "2026-12-29")
    _t(con, "intraday", -100, "2027-01-05", "2027-01-05")
    momentum_book._ensure(con)
    for d, v in (("2026-12-31", 2_000_000), ("2027-01-29", 2_100_000)):
        con.execute("INSERT INTO mom_nav VALUES (?,0,0,?,?)", (d, v, v))
    monkeypatch.setattr(momentum_book, "at_work", lambda h, d: 1.0)
    r, b = _get(con)
    day, mom = b["Day trades (brain)"], b["Swing book"]
    assert day["net"] == 300 and [m["net"] for m in day["months"]] == [400, -100] and day["per_lakh"] == 300
    assert mom["pct"] == 5 and mom["per_lakh"] == 5000 and mom["verdict"] == "on track"
    assert r["nifty"]["pct"] == 2 and [m["pct"] for m in r["nifty"]["months"]] == [1.0, 0.99]
    assert b["Old swing trades"]["trades"] == 0 and b["Old swing trades"]["verdict"] == "waiting"


@pytest.mark.parametrize("pnl, verdict", [(-11_000, "failed"), (-500, "behind"), (500, "on track")])
def test_a_deep_fall_fails_at_once(con, monkeypatch, pnl, verdict):
    _at(monkeypatch, 2027, 2, 1)
    _t(con, "intraday", pnl, "2027-01-05", "2027-01-05")
    assert _get(con)[1]["Day trades (brain)"]["verdict"] == verdict


def test_ready_needs_every_rule_after_the_end(con, monkeypatch):
    _at(monkeypatch, 2027, 7, 1)
    _t(con, "intraday", 5000, "2027-01-05", "2027-01-05")
    assert _get(con)[1]["Day trades (brain)"]["verdict"] == "not ready"        # profit alone, from one trade, is not proof


def test_the_two_momentum_books_do_not_mix(con, monkeypatch):
    _at(monkeypatch, 2027, 1, 29)
    _nifty(con, [("2026-12-24", 100), ("2027-01-29", 101)])
    momentum_book._ensure(con)
    for h, end in ((0, 1_000_000), (1, 900_000), (10, 1_100_000), (11, 1_000_000)):
        for d, v in (("2026-12-28", 1_000_000), ("2027-01-29", end)):
            con.execute("INSERT INTO mom_nav VALUES (?,?,0,?,?)", (d, h, v, v))
    b = _get(con)[1]
    assert (b["Swing book"]["pct"], b["Swing, calm trial"]["pct"]) == (-5, 5)
    assert b["Swing, calm trial"]["verdict"] == "on track" and b["Swing, calm trial"]["rules"][3]["ok"] is True
