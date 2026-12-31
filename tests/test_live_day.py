"""The running day: opening price, stop, day end and swing results from live candles."""
from datetime import date, datetime

import pytest

from tradelab import live_day as v, news
from tradelab.data import nse_chart

D = date(2026, 12, 28)
T0 = int(datetime.fromisoformat("2026-12-28T09:15:00+00:00").timestamp()) * 1000


def bars(*moves):
    """moves: (minutes after 09:15, price) steps; one candle a minute until the last step."""
    out, px = [], 100.0
    steps = dict(moves)
    for i in range(max(steps) + 1):
        px = steps.get(i, px)
        out.append({"time": T0 + i * 60000, "open": px, "high": px, "low": px, "close": px, "volume": 1})
    return out


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(news, "preopen", lambda key="FO": {})
    monkeypatch.setattr(news, "overnight_filings", lambda a, b: [{"symbol": "AAA", "subject": "Order"}, {"symbol": "ZZZ", "subject": "x"}])


def test_day_end_is_earlier_for_fo_stocks(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (300, 98), (350, 97), (374, 90)))
    a, b = v.short("AAA", D, 100, 25000), v.short("AAA", D, 100, 25000, fo_stock=True)
    assert (a["time"], b["time"]) == ("15:10", "15:00") and a["net"] > b["net"] > 0 and a["status"] == "bought back at day end"


def test_stop_and_running_trade(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (20, 104), (30, 90)))
    t = v.short("AAA", D, 100, 25000)
    assert t["status"] == "stopped" and t["time"] == "09:35" and t["price"] >= 104 and t["net"] < -1000
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (5, 99)))
    assert v.short("AAA", D, 100, 25000)["status"] == "open"


def test_whole_day_and_missing_prices(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [] if s == "BBB" else bars((0, 100), (374, 99)))
    r = v.run(["AAA", "BBB"], ["CCC"], D)
    s = r["swing"][0]
    assert r["day_trades"][1]["status"] == "no trades yet" and s["change_pct"] == -1.0 and s["bought"] > 100
    assert -700 < s["result"] < -550                                      # 1% down on Rs 50,000, plus slippage and charges
    assert [f["symbol"] for f in r["filings"]] == ["AAA"] and r["day_trades_net"] == r["day_trades"][0]["net"]
    assert v.run(["AAA"], [], date(2026, 12, 27)) == {"day": "2026-12-27", "time": r["time"], "trading_day": False}


def test_money_never_passes_the_limit(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 99)))
    r = v.run(list("ABCDE"), [], D)
    assert sum(t["qty"] * t["sold"] for t in r["day_trades"]) <= 95_000


def test_the_closing_auction_gives_the_final_price(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 99), (386, 103)))     # 15:29 at 99, 15:41 at 103
    r = v.run(["AAA"], ["CCC"], D, [("DDD", 10, 98.0)], old=[("EEE", 5, 100.0)])
    assert r["old_swing_result"] == 15 and r["on_1_lakh"] == round((r["day_trades_net"] + (r["swing_result"] + 50) / 20) / 2)    # the older trades do not count
    s, h = r["swing"][0], r["held"][0]
    assert (s["price"], s["time"], s["official_close"]) == (103, "15:41", True)
    assert (h["result"], h["change_pct"], r["held_result"]) == (50, 5.1, 50) and r["nifty_from_open_pct"] == 3.0
    r = v.run([], [], D, old=[("EEE", 5, 100.0)], sell_old=[("FFF", 100, 98.0)])                       # one kept (+3 a share), one sold at the open (+2, less costs)
    assert 100 < r["old_swing_result"] - 15 < 200 and r["old_swing"][1]["sold"] < 100 and r["on_1_lakh"] == 0
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (200, 99)))
    r = v.run([], ["CCC"], D, [("DDD", 10, 98.0)])
    assert not r["swing"][0]["official_close"] and r["held"][0]["time"] == "12:35"


def test_swing_is_counted_like_the_momentum_book(con, monkeypatch):
    from tradelab import momentum_book as m
    m._ensure(con)
    con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume,turnover) VALUES ('CCC','2026-12-28','EQ',400,410,390,405,1,1)")
    con.execute("INSERT INTO mom_orders(decided_on,half,symbol,side,target_value,status) VALUES ('2026-12-24',0,'CCC','BUY',50000,'pending')")
    m._fill(con, "2026-12-28", {0: 1e6})
    o = con.execute("SELECT qty, fill_price, charges FROM mom_orders").fetchone()
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [{"time": T0 + 386 * 60000, "open": 405, "high": 405, "low": 405, "close": 405, "volume": 1}])
    s = v.swing("CCC", D, 400)
    assert (s["qty"], s["bought"]) == (o["qty"], o["fill_price"])
    assert s["result"] == pytest.approx((405 - o["fill_price"]) * o["qty"] - o["charges"], abs=2)


def test_swing_buys_wait_for_the_close_from_the_new_rule_on(con, monkeypatch):
    from tradelab import momentum_book as m
    monkeypatch.setattr(m, "BUY_AT_CLOSE", "2026-12-28")
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 99)))                    # still trading
    r = v.run([], ["CCC"], D, sell=[("DDD", 100, 99.0)])
    assert r["swing"][0]["status"] == "will be bought at the close" and r["swing_result"] == 0
    assert 50 < r["sold_result"] < 100 and r["on_1_lakh"] == round(r["sold_result"] / 40)                 # sold at the open: +1 a share, less the charges
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 99), (386, 103)))        # the closing auction
    s = v.run([], ["CCC"], D)["swing"][0]
    m._ensure(con)
    con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume,turnover) VALUES ('CCC','2026-12-28','EQ',100,103,99,103,1,1)")
    con.execute("INSERT INTO mom_orders(decided_on,half,symbol,side,target_value,status) VALUES ('2026-12-24',0,'CCC','BUY',50000,'pending')")
    m._fill(con, "2026-12-28", {0: 1e6})
    o = con.execute("SELECT qty, fill_price FROM mom_orders").fetchone()
    assert (s["qty"], s["bought"], s["change_pct"]) == (o["qty"], o["fill_price"], 3.0) and -160 < s["result"] < -60
    con.execute("INSERT INTO mom_orders(decided_on,half,symbol,side,target_value,status) VALUES ('2026-12-23',0,'CCC','BUY',12345.67,'pending')")      # only topped up
    m._fill(con, "2026-12-28", {0: 1e6})
    assert v.run([], ["CCC:12345.67"], D)["swing"][0]["qty"] == con.execute("SELECT qty FROM mom_orders ORDER BY id DESC").fetchone()[0] == 119


def test_the_overnight_fund_is_sold_at_the_close(monkeypatch):
    from tradelab import charges, momentum_book as m
    fund = m.cfg()["idle"]
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 118)))                   # still trading, and its first price was wrong
    assert v.sold(fund, 1000, 117.9, D, 100)["status"] == "will be sold at the close"
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 118), (386, 118.1)))
    x = v.sold(fund, 1000, 117.9, D, 100)
    px = 118.1 * (1 - charges.slippage_pct(m.FUND) / 100)
    assert "status" not in x and x["sold"] == round(px, 2) and x["result"] == round((px - 117.9) * 1000 - charges.fill_charges(m.FUND, "SELL", px, 1000).total)
    assert charges.fill_charges(m.PRODUCT, "SELL", 118.1, 1000).total - charges.fill_charges(m.FUND, "SELL", 118.1, 1000).total == pytest.approx(118.1, abs=.01)      # no securities tax
    assert v.swing(fund, D, 50000)["official_close"]


def test_a_stock_without_buyers_is_not_sold(monkeypatch):
    flat = [{"time": (D.toordinal() - date(1970, 1, 1).toordinal()) * 86400_000 + (555 + i) * 60000, "open": 95, "high": 95, "low": 95, "close": 95} for i in (0, 60, 370)]
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: flat)
    x = v.sold("AAA", 10, 100.0, D, 95)
    assert "sold" not in x and x["result"] == -50 and "still held" in x["status"]
    flat[1] = flat[1] | {"high": 96}                                                                    # it was traded: sold at the open
    assert v.sold("AAA", 10, 100.0, D, 95)["sold"] < 95


def test_a_good_profit_of_the_day_is_not_given_back(monkeypatch):
    from tradelab import day_brain
    new = date(2027, 1, 4)
    way = lambda s, d: bars((0, 100), (30, 97), (100, 99), (300, 102)) if s != "DDD" else bars((0, 100), (20, 104), (374, 90))       # noqa: E731  (DDD hits its stop first)
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [x | {"time": x["time"] + (d - D).days * 86400_000} for x in way(s, d)])
    old = v.run(list("ABC"), [], D)
    assert "stay" not in old and old["day_trades_net"] < 0                                              # before the rule: from about +2,100 to a loss
    r = v.run(list("ABC"), [], new)
    assert all(t["status"] == v.KEPT and t["time"] == r["stay"]["at"] for t in r["day_trades"]) and r["stay"]["net"] == old["day_trades_net"] and r["day_trades_net"] > 500
    x = v.run(["DDD", "AAA", "BBB", "CCC"], [], new)
    assert x["day_trades"][0]["status"] == "stopped" and "stay" not in x                                # together they never stood at +1,500
    row = lambda *c: {"sold": 100.0, "qty": 1000, "out": None, "net": None, "bars": [(555 + i, p, p, p, p) for i, p in enumerate(c)]}        # noqa: E731
    assert day_brain.keep_profit("2027-01-01", [row(100, 98, 97.9, 99.2, 99)]) == 559                   # the minute after half was gone
    assert day_brain.keep_profit("2027-01-01", [row(100, 98.6, 99.9, 101)]) is None                     # it never stood at +1,500
    assert day_brain.keep_profit("2026-12-31", [row(100, 98, 97.9, 99.2, 99)]) is None and day_brain.keep_profit("2027-01-01", [row(100, 98, 99.5), row()]) is None


def test_our_calls_against_the_close_before(monkeypatch):
    now_, before = {"A": 103, "B": 99, "C": 98, "D": 50}, {"A": 100, "B": 100, "C": 100, "D": 100}
    monkeypatch.setattr(v, "previous_trading_day", lambda d: date(2026, 12, 24))
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 1), (386, (now_ if d == D else before)[s])) if s in now_ else [])
    r = v.run([], [], D, up=["A", "B"], down=["C", "D", "GONE"])["calls"]
    assert (r["right"], r["of"]) == (2, 3) and [c.get("hit") for c in r["list"]] == [True, False, True, None, None]
    assert "calls" not in v.run([], [], D)
