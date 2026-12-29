"""Reasons in plain words: only facts that stand out, only from earlier prices, and never a made-up one."""
from datetime import date, timedelta

import numpy as np

from tradelab import day_facts, why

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
    assert why.reasons(con, D, ["NEW"]) == {"NEW": "Many small signals together"}
    _fill(con)
    assert why.reasons(con, D, ["NEW"])["NEW"] == "Many small signals together"


def test_facts_beyond_prices_come_first_and_only_when_they_stand_out(con):
    found = [["put money share", 0.4, -0.45, 0.12], ["pcr", 0.3, 0.05, 0.8], ["night results", 0.2, 0.9, None], ["day results", 0.1, 0.9, None],
             ["deliv%", 0.1, -0.4, 21.4]]
    w = why.beyond_prices(found, most=3)
    assert w == ["option traders mostly buy calls: the crowd bets on a rise (12% of option money is in puts)", "published results after the close",
                 "only 21% of the shares were kept, the rest was day trading"]
    assert why.beyond_prices([["night results", 0.2, -0.9, None], ["iv", -0.2, 0.5, 1.0], ["skew change", 1.0, 0.5, 1.0]]) == []
    assert why.reasons(con, D, ["NEW"], facts={"NEW": found})["NEW"].startswith("Option traders mostly buy calls")


def test_every_worded_fact_exists():
    assert set(why.WORDS) <= set(day_facts.NAMES)


def test_a_rise_without_news_is_named_first(con, monkeypatch):
    monkeypatch.setattr(why, "_from_prices", lambda *a: {"X": "swings a lot (about 3.0% a day); rose 3.9% the day before", "Y": "rose 2.0% the day before"})
    found = [["put money share", 0.4, -0.45, 0.23], [why.QUIET, 0.3, 0.45, None], ["pcr", 0.2, -0.4, 0.5], ["premium change", 0.1, -0.4, -0.01]]
    r = why.reasons(con, D, ["X", "Y"], facts={"X": found})
    assert r["X"] == ("Rose 3.9% the day before, but the company filed no news; option traders mostly buy calls: the crowd bets on a rise "
                      "(23% of option money is in puts); futures weakened against the stock")
    assert r["Y"] == "Rose 2.0% the day before"


def _today(con, moves, gap=0.0, high=0.0):
    """Closes of D: every stock moves by moves.get(stock, moves["all"]) percent from the close before."""
    prev = (D - timedelta(days=1)).isoformat()
    for s, c in con.execute("SELECT symbol, close FROM daily_bars WHERE date=?", (prev,)).fetchall():
        o, x = c * (1 + gap / 100), c * (1 + moves.get(s, moves["all"]) / 100)
        con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume,turnover,isin) VALUES (?,?,'EQ',?,?,?,?,1e6,1e9,'INE1')",
                    (s, D.isoformat(), o, max(o, x) * (1 + high / 100), min(o, x), x))


def test_why_a_call_went_wrong(con, monkeypatch):
    monkeypatch.setattr(day_facts, "industry", lambda: {f"S{j}": "Banks" if j < 5 else f"Other {j}" for j in range(20)})
    _fill(con)
    _today(con, {"all": 0.1, "S0": 2.0, "S1": 1.9, "S2": 2.1, "S3": 2.0, "S4": 2.2, "S5": 3.0, "S6": 3.0, "S7": 0.02})
    r = why.wrong(con, D, [("S0", "DOWN"), ("S5", "DOWN"), ("S6", "DOWN"), ("S7", "DOWN"), ("GONE", "UP")], {"S6": "Bagged an order"})
    assert [x["reason"] for x in r["list"]] == ["industry", "stock alone", "company news", "small move"] and r["count"]["industry"] == 1
    assert "Banks +2.0%" in r["list"][0]["why"] and "without company news" in r["list"][1]["why"] and "Bagged an order" in r["list"][2]["why"]
    assert "company news" not in why.wrong(con, D, [("S5", "DOWN")])["list"][0]["why"]          # not looked up, so nothing is said about it
    assert r["list"][1]["why"].startswith("rose more than most stocks (+3.0%, middle stock +0.1%)")


def test_why_a_whole_market_or_the_stop_was_the_reason(con):
    _fill(con)
    _today(con, {"all": -1.5, "S0": -2.0, "S1": -0.05}, high=3.5)
    r = why.wrong(con, D, [("S0", "UP"), ("S0", "SHORT"), ("S9", "UP")])
    assert [x["reason"] for x in r["list"]] == ["whole market", "stopped", "whole market"] and r["count"] == {"whole market": 2, "stopped": 1}
    assert why.wrong(con, D + timedelta(days=1), [("S0", "UP")]) == {"count": {}, "list": []}      # no prices of that day yet


def test_a_short_that_fell_less_than_the_charges(con):
    _fill(con)
    _today(con, {"all": 0.0, "S0": -0.05})
    assert why.wrong(con, D, [("S0", "SHORT")])["list"][0]["why"] == "fell less than the charges"


def test_a_stock_that_fell_while_the_market_rose(con):
    _fill(con)
    _today(con, {"all": 0.5, "S5": -3.0})
    assert why.wrong(con, D, [("S5", "UP")])["list"][0]["why"].startswith("fell against the market (-3.0%, middle stock +0.5%)")
