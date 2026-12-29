"""Where the money went: the parts must add up to the result, blame the right thing, and never take a split for a loss."""
from datetime import date

import pytest

from tradelab import autopsy as a
from tradelab import charges, day_brain, momentum_book

D0, D1 = "2026-12-29", "2026-12-30"
PEERS = [f"P{i}" for i in range(10)]


def bar(con, s, d, o, c, series="EQ", turnover=1e9):
    con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,turnover) VALUES (?,?,?,?,?,?,?,?)", (s, d, series, o, max(o, c), min(o, c), c, turnover))


@pytest.fixture()
def lab(con):
    momentum_book._ensure(con)
    for s in PEERS:                                       # the market: +2% on the second day from open to close, nothing on the first
        bar(con, s, "2026-12-28", 100, 100)
        bar(con, s, D0, 100, 100)
        bar(con, s, D1, 100, 102)
    return con


def day_trade(con, s, qty, sold, back, why="flat_by"):
    c = charges.round_trip("equity_intraday", sold, back, qty, "SHORT").total
    con.execute("INSERT INTO trades(symbol,setup,style,product,direction,qty,entry_time,entry_price,stop,target,risk_per_unit,plan,session_date,status,exit_time,exit_price,exit_reason,charges,net_pnl) "
                "VALUES (?,?,'intraday','equity_intraday','SHORT',?,?,?,0,0,1,'{}',?,'closed',?,?,?,?,?)",
                (s, day_brain.SETUP, qty, D1 + "T09:15:00", sold, D1, D1 + "T15:00:00", back, why, c, round((sold - back) * qty - c, 2)))
    return round((sold - back) * qty - c, 2)


def test_a_short_sale_in_a_rising_market(lab):
    bar(lab, "BAD", D1, 200, 206)                        # rose 3%: 2% of it is the market
    slip = charges.slippage_pct("equity_intraday") / 100
    net = day_trade(lab, "BAD", 100, round(200 * (1 - slip), 2), round(206 * (1 + slip), 2))
    x = a.day_trades(lab, D1, late={"BAD": 199.0})[0]
    assert x["net"] == pytest.approx(net, abs=.02) and sum(x["parts"].values()) == pytest.approx(x["net"], abs=.011)
    assert x["parts"]["market"] == pytest.approx(-400, abs=1) and x["parts"]["stock"] == pytest.approx(-200, abs=1)
    assert x["parts"]["charges"] < 0 and x["parts"]["slippage"] < 0 and abs(x["parts"]["exit"]) < 2
    assert x["cause"] == "market" and "whole market" in x["why"] and x["late_1_min"] == pytest.approx(-100, abs=2)


def test_the_stop_is_judged_against_the_close(lab):
    bar(lab, "WILD", D1, 200, 196)                       # jumped over the stop at 206, then fell to 196
    day_trade(lab, "WILD", 100, 200, 206, "stop")
    x = a.day_trades(lab, D1)[0]
    assert x["cause"] == "exit" and x["parts"]["exit"] == pytest.approx((196 - 206) * 100, abs=12)
    assert x["parts"]["market"] < 0 < x["parts"]["stock"] and sum(x["parts"].values()) == pytest.approx(x["net"], abs=.011)


def position(con, s, qty, price, opened, half=0):
    slip = charges.slippage_pct("equity_delivery") / 100
    px = price * (1 + slip)
    c = charges.fill_charges("equity_delivery", "BUY", px, qty).total
    con.execute("INSERT INTO mom_positions(half,symbol,qty,avg_price,opened) VALUES (?,?,?,?,?)", (half, s, qty, (qty * px + c) / qty, opened))
    return px, c


def test_swing_adds_up_and_a_split_is_no_loss(lab):
    bar(lab, "HOLD", D0, 100, 105)
    bar(lab, "HOLD", D1, 55, 56)                         # split 1 for 2 on the second day: 100 -> 50 at the open
    lab.execute("INSERT INTO corp_actions(symbol,ex_date,subject,factor) VALUES ('HOLD',?,'split',0.5)", (D1,))
    position(lab, "HOLD", 100, 100, D0)
    momentum_book._corp_actions(lab, D1)
    x = a.swing_trades(lab, D1)[0]
    p = lab.execute("SELECT qty, avg_price FROM mom_positions").fetchone()
    assert p["qty"] == 200 and x["net"] == pytest.approx(200 * (56 - p["avg_price"]), abs=.05) and x["net"] > 1100
    assert x["parts"]["market"] == pytest.approx(200, abs=2) and sum(x["parts"].values()) == pytest.approx(x["net"], abs=.011)
    t = a.swing_trades(lab, D1, today=True)[0]                                                 # the day alone: 52.5 (105 before the split) to 56, no buying costs
    assert t["net"] == pytest.approx(200 * 3.5, abs=.01) and t["parts"]["charges"] == t["parts"]["slippage"] == 0 and t["from"] == D0


def test_a_sold_swing_stock_and_the_two_books_stay_apart(lab):
    bar(lab, "SOLD", D0, 100, 100)
    bar(lab, "SOLD", D1, 90, 95)
    px, c = position(lab, "OTHER", 10, 100, D0, half=10)
    lab.execute("DELETE FROM mom_positions")
    lab.execute("INSERT INTO mom_orders(decided_on,half,symbol,side,qty,status,fill_date,fill_price,charges) VALUES ('2026-12-28',0,'SOLD','BUY',100,'filled',?,100.05,11.8)", (D0,))
    lab.execute("INSERT INTO mom_orders(decided_on,half,symbol,side,qty,status,fill_date,fill_price,charges,pnl,note) VALUES (?,0,'SOLD','SELL',100,'filled',?,89.96,25,-1045.8,'stop-loss: fell 25%')", (D0, D1))
    x = a.swing_trades(lab, D1)[0]
    assert x["net"] == pytest.approx(-1045.8, abs=1) and x["how"].startswith("stop-loss") and x["to"] == D1
    assert x["parts"]["market"] == pytest.approx(0, abs=1) and x["cause"] == "stock"          # judged at the open, before the others rose
    assert a.swing_trades(lab, D1, "calm") == [] and a.swing_trades(lab, D1, sold_since=D1) == []
    t = a.swing_trades(lab, D1, today=True)[0]
    assert t["net"] == pytest.approx(100 * (89.96 - 100) - 25, abs=.01) and a.swing_trades(lab, "2026-12-31", today=True) == []    # sold today: from the close before to the opening price


def older(con, s, qty, entry, stop, exit_=None, why=None, day=D1):
    c = charges.round_trip("equity_delivery", entry, exit_, qty).total if exit_ else None
    con.execute("INSERT INTO trades(symbol,setup,style,product,direction,qty,entry_time,entry_price,stop,target,risk_per_unit,plan,session_date,status,exit_time,exit_price,exit_reason,charges) "
                "VALUES (?,'old','swing','equity_delivery','LONG',?,?,?,?,999,1,'{}',?,?,?,?,?,?)",
                (s, qty, D0 + "T09:15:00", entry, stop, D0, "closed" if exit_ else "open", day + "T15:29:00" if exit_ else None, exit_, why, c))


def test_an_older_trade_that_was_too_big(lab):
    for s in ("BIG", "OPEN"):
        bar(lab, s, D0, 100, 99)
        bar(lab, s, D1, 98, 97)
    older(lab, "BIG", 2000, 100.05, 96, 95.95, "stop")
    older(lab, "OPEN", 100, 100.05, 90)
    big, still = a.older_trades(lab, D1, plan_money=100000)
    assert sum(big["parts"].values()) == pytest.approx(big["net"], abs=.011) and big["net"] == pytest.approx((95.95 - 100.05) * 2000 - charges.round_trip("equity_delivery", 100.05, 95.95, 2000).total, abs=.02)
    assert big["too_big"] == pytest.approx(big["net"] / 2, rel=.01) and "too_big" not in still
    assert still["to"] is None and still["net"] == pytest.approx((97 - 100.05) * 100, abs=.02)
    t = a.total([big, still])
    assert t["net"] == pytest.approx(big["net"] + still["net"], abs=.02) and t["trades"] == 2 and t["won"] == 0


def test_insiders_and_warnings(monkeypatch):
    old = {"data": [{"personCategory": "Director", "acqMode": "Market Purchase", "secVal": "2500000"}, {"personCategory": "Promoter Group", "acqMode": "Invocation of pledge", "secVal": "90000000"},
                    {"personCategory": "Employees/Designated Employees", "acqMode": "Market Sale", "secVal": "9000000"}, {"personCategory": "Promoters", "acqMode": "Market Sale", "secVal": "-"}]}
    new = {"data": [{"xmlFileName": "https://nsearchives.nseindia.in/corporate/xbrl/x.xml"}]}
    person = '<in:CategoryOfPerson contextRef="{i}">{who}</in:CategoryOfPerson><in:ModeOfAcquisitionOrDisposal contextRef="{i}">{how}</in:ModeOfAcquisitionOrDisposal>' \
             '<in:SecuritiesAcquiredOrDisposedTransactionType contextRef="{i}">{side}</in:SecuritiesAcquiredOrDisposedTransactionType><in:SecuritiesAcquiredOrDisposedValueOfSecurity contextRef="{i}">{v}</in:SecuritiesAcquiredOrDisposedValueOfSecurity>'
    xml = person.format(i="D1", who="Directors Immediate Relative", how="Market Purchase", side="Buy", v=700000) + person.format(i="D2", who="Promoter and Director", how="Block Deal", side="Sell", v=30000000) \
        + person.format(i="D3", who="Director", how="ESOP", side="Buy", v=5000000)
    asked = []

    class H:
        def get(self, url, **k):
            asked.append(url)
            return type("R", (), {"text": xml, "json": lambda self: new if "pit-gg" in url else old})()
    from tradelab.data import nse_http
    monkeypatch.setattr(nse_http, "shared", H)
    assert a.insiders("X", date(2026, 12, 1), date(2026, 12, 29)) == {"directors bought": 700000, "owners sold": 30000000}
    assert asked[-1].startswith("https://nsearchives.nseindia.com/")
    i = a.insiders("X", date(2026, 3, 1), date(2026, 4, 29))
    assert i == {"directors bought": 2500000, "owners lost to lenders": 90000000}
    w = a.warnings({"insiders": i, "business": {"profit_cr": -3, "revenue_yoy_pct": -12.0}, "size_rank": 800})
    assert w == ["the company makes a loss", "sales -12% against the year before", "owners lost to lenders shares worth Rs 9.0 crore", "a small stock (number 800 by trading)"]


def test_report_and_website(lab):
    bar(lab, "BAD", D1, 200, 206)
    day_trade(lab, "BAD", 100, 200, 206)
    r = a.report(lab, D1)
    assert r["day trades"]["trades"] == 1 and set(r) == {"day", "day trades"} and set(r["day trades"]["parts"]) == set(a.PARTS)
