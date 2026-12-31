"""The paper day in the cloud: right prices, right rules, repeatable, and never on top of a real book."""
from datetime import date, datetime

import pytest

from tradelab import cloud_day as c
from tradelab import day_brain, engine, live_day
from tradelab.data import nse_chart

D, PREV = "2026-12-28", "2026-12-24"


@pytest.fixture()
def lab(con, monkeypatch):
    names = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    for i, s in enumerate(names):
        con.executemany("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,turnover) VALUES (?,?,'EQ',?,?,?,?,1e9)",
                        [(s, PREV, 100, 101, 99, 100), (s, D, 100, 105, 95, 98)])
    monkeypatch.setattr(c.news, "preopen", lambda key="FO": {})
    monkeypatch.setattr(c.news, "overnight_filings", lambda since, until: [])
    monkeypatch.setattr(c.market_pages, "news", lambda day, until: [])
    monkeypatch.setattr(c, "previous_trading_day", lambda d: date.fromisoformat(PREV))
    monkeypatch.setattr(day_brain, "pick", lambda con, d, refresh=False: {"picks": [[s, 1.0] for s in names]})
    monkeypatch.setattr(c.day_facts, "prepare", lambda con, days, d: {})
    return con


def candles(jump):
    base = int(datetime.fromisoformat(D + "T09:15:00+00:00").timestamp()) * 1000        # NSE sends Indian clock time as if it were UTC
    return lambda s, d: [{"time": base + i * 60000, "open": 100 if i < 60 else (jump if s == "AAA" else 98), "high": 100 if i < 60 else
                          (jump if s == "AAA" else 98), "low": 98, "close": 100 if i < 60 else 98, "volume": 5} for i in range(375)]


def test_four_shorts_at_the_official_open_with_stop(lab, monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", candles(104))
    r = c.day_trades(lab, date.fromisoformat(D))
    assert [t["symbol"] for t in r["trades"]] == ["AAA", "BBB", "CCC", "DDD"]
    assert r["trades"][0]["why"].startswith("stop") and r["trades"][0]["net"] < 0
    assert all(t["net"] > 0 and t["time"] >= "15:00" for t in r["trades"][1:]) and r["trades"][1]["price_0916"] == 100


def test_the_books_keep_a_good_profit_like_the_view_during_the_day(lab, monkeypatch):
    base = int(datetime.fromisoformat(D + "T09:15:00+00:00").timestamp()) * 1000
    way = lambda i: 100 if i < 30 else 97 if i < 90 else 99 if i < 200 else 101                         # noqa: E731
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [{"time": base + i * 60000, "open": way(i), "high": way(i), "low": way(i), "close": way(i), "volume": 5} for i in range(375)])
    c.start_clean(lab)
    was = c.day_trades(lab, date.fromisoformat(D))
    assert was["net"] < 0 and "stay" not in was
    c.start_clean(lab)
    monkeypatch.setattr(day_brain, "KEEP_FROM", D)
    r = c.day_trades(lab, date.fromisoformat(D))
    assert {t["why"] for t in r["trades"]} == {"keep_profit"} and {t["time"] for t in r["trades"]} == {"10:46"} == {r["stay"]["at"]}
    assert r["net"] > 500 and abs(r["stay"]["net"] - was["net"]) < 1
    monkeypatch.setattr(live_day.news, "preopen", lambda key="FO": {})
    seen = live_day.run([t["symbol"] for t in r["trades"]], [], date.fromisoformat(D))
    assert abs(seen["day_trades_net"] - r["net"]) < 5 and seen["stay"]["at"] == "10:46"                 # both ways of counting agree


def test_without_minute_prices_the_official_close_is_used(lab, monkeypatch):
    def refuse(s, d):
        raise OSError("refused")
    monkeypatch.setattr(nse_chart, "candles", refuse)
    r = c.day_trades(lab, date.fromisoformat(D))
    assert len(r["trades"]) == 4 and all(t["why"] == "session_end" and abs(t["bought"] - 98) < 0.2 for t in r["trades"])


def test_never_on_a_real_book_but_repeatable_on_its_own(lab, monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", candles(98))
    c.start_clean(lab)
    first = c.day_trades(lab, date.fromisoformat(D))
    c.start_clean(lab)
    assert c.day_trades(lab, date.fromisoformat(D)) == first
    lab.execute("DELETE FROM kv WHERE k=?", (c.MARK,))
    with pytest.raises(SystemExit):
        c.start_clean(lab)
    assert lab.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 4


def test_old_swing_trades_end_by_their_own_rules(lab):
    row = {"symbol": "AAA", "setup": "old", "qty": 10, "bought": PREV, "entry": 100, "stop": 96, "target": 120, "plan": {"max_days": 20}}
    a = c.old_swing(lab, [row], date.fromisoformat(D))[0]
    assert a["status"] == "closed" and a["sold_on"] == D and a["pnl"] < -39


def test_old_swing_trades_of_a_switched_off_rule_are_sold_at_the_open(lab):
    row = {"symbol": "AAA", "setup": "old", "qty": 10, "bought": PREV, "entry": 101, "stop": 96, "target": 120, "plan": {"max_days": 20}}
    a = c.old_swing(lab, [{**row, "sell_on": D}, {**row, "symbol": "BBB", "stop": 90}], date.fromisoformat(D))
    assert a[0]["status"] == "closed" and a[0]["sold_on"] == D and a[0]["why"] == "rule_switched_off" and 99.8 < a[0]["price"] < 100       # the open, not the stop at 96
    assert a[1]["status"] == "open"
    lab.execute("DELETE FROM trades")
    assert c.old_swing(lab, [{**row, "stop": 99.5, "sell_on": D}], date.fromisoformat(D))[0]["sold_on"] == PREV                                  # its own stop came first
    lab.execute("DELETE FROM trades")
    assert c.old_swing(lab, [{**row, "sell_on": "2026-12-29"}], date.fromisoformat(D))[0]["why"] != "rule_switched_off"                          # not before its day


def test_calls_are_scored_on_official_closes(lab, monkeypatch):
    monkeypatch.setattr(day_brain, "pick", lambda con, d, refresh=False: {"calls": {"up": ["AAA"], "down": ["BBB", "GONE"]}})
    r = c.score_calls(lab, date.fromisoformat(D))
    assert r["hits"] == {"UP": "0/1", "DOWN": "1/1"} and r["calls"][0]["move_pct"] == -2
    r = c.score_calls(lab, date.fromisoformat(D), {"up": [], "down": ["CCC", "DDD"]})
    assert r["hits"] == {"UP": "0/0", "DOWN": "2/2"}


def test_the_evening_trades_what_was_written_down_in_the_morning(lab, monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", candles(98))
    monkeypatch.setattr(c, "choose", lambda *a: 1 / 0)                              # not chosen a second time
    r = c.day_trades(lab, date.fromisoformat(D), ["EEE", "DDD", "CCC", "BBB"])
    assert [t["symbol"] for t in r["trades"]] == ["EEE", "DDD", "CCC", "BBB"]


def test_picks_before_the_open_come_with_reasons(lab, monkeypatch):
    monkeypatch.setattr(c.momentum_book, "fill_history", lambda *a, **k: None)
    monkeypatch.setattr(day_brain, "pick", lambda con, d, refresh=False: {"picks": [["AAA", 1.0]], "facts": {"AAA": [["put money share", 1, -.4, .1]]}})
    r = c.picks(lab, date.fromisoformat(D))
    assert r["why"]["AAA"].startswith("Option traders mostly buy calls") and r["rise5"] == {"AAA": None}
    monkeypatch.setattr(c, "previous_trading_day", lambda d: date(2026, 12, 23))
    monkeypatch.setattr(engine, "load_eod", lambda *a, **k: False)
    assert "not published" in c.picks(lab, date.fromisoformat(D))["error"]


def test_crowd_trap_keeps_the_same_total_money():
    t = [{"net": 100, "rise5": 10}, {"net": -50, "rise5": 1}, {"net": 30, "rise5": None}, {"net": 0, "rise5": -9}]
    assert c.trap_net(t) == pytest.approx((200 - 50 + 30) * 4 / 5) and c.trap_net([]) == 0
    assert c.trap_net([{"net": 7, "rise5": 9}] * 4) == 28


def test_a_split_is_not_a_chased_stock(con):
    for i, p in enumerate([100, 101, 102, 103, 104, 110]):
        con.execute("INSERT INTO daily_bars(symbol,date,series,close) VALUES ('UP',?,'EQ',?)", (f"2026-12-{10 + i}", p))
        con.execute("INSERT INTO daily_bars(symbol,date,series,close) VALUES ('SPLIT',?,'EQ',?)", (f"2026-12-{10 + i}", p if i < 3 else p * 2))
    d = date(2026, 12, 16)
    assert c.rise5(con, "UP", d) == 10 and c.rise5(con, "SPLIT", d) is None and c.rise5(con, "NEW", d) is None


def test_nifty_comes_from_the_chart_until_nse_publishes_the_index_file(con, monkeypatch):
    base = int(datetime.fromisoformat(D + "T09:00:00+00:00").timestamp()) * 1000
    px = {0: 90, 15: 100, 200: 104, 401: 103}                                      # 09:00 pre-open, 09:15, 12:20, 15:41 closing auction
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [{"time": base + i * 60000, "open": p, "high": p, "low": p, "close": p} for i, p in px.items()])
    con.execute("INSERT INTO index_bars(name,date,close) VALUES ('Nifty 50',?,99)", (PREV,))
    c.nifty_from_chart(con, date.fromisoformat(D))
    row = lambda: tuple(con.execute("SELECT open,high,low,close,prev_close FROM index_bars WHERE date=?", (D,)).fetchone())  # noqa: E731
    assert row() == (100, 104, 100, 103, 99)
    con.execute("UPDATE index_bars SET close=1 WHERE date=?", (D,))
    c.nifty_from_chart(con, date.fromisoformat(D))
    assert row()[3] == 1                                                           # never over NSE's own file


def test_the_day_is_counted_from_the_time_nse_publishes_it(monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(engine, "refresh_holidays", lambda: True)
    monkeypatch.setattr(c, "start_clean", lambda con: None)
    monkeypatch.setattr(c, "run", lambda con, upto, days, old, plan, look_up: asked.append(upto.isoformat()) or {})
    for t in ("16:20", "16:40"):
        monkeypatch.setattr(c, "now", lambda: datetime.fromisoformat(f"2026-12-29T{t}:00+05:30"))
        c.main(None, None)
    assert asked == ["2026-12-28", "2026-12-29"]


def test_the_reason_is_the_weightiest_message_and_never_a_meeting():
    d = date(2026, 12, 30)
    rows = [["DIXON", "2026-12-30T10:00", "Analysts/Institutional Investor Meet", "", 2], ["DIXON", "2026-12-29T19:16", "Cessation of proposed joint venture arrangement", "", 2],
            ["VOTE", "2026-12-29T17:28", "Please find enclosed the minutes of resolution passed by way of Postal Ballot", "", 2],
            ["ASKED", "2026-12-30T11:00", "NSE asked about the price move", "", 2], ["LATE", "2026-12-30T17:00", "It won an order", "", 3],
            ["TAX", "2026-12-29T23:03", "Show Cause Notice issued by the Income Tax Department", "", 2], ["DIXON", "2026-12-30T12:00", "Bagging of an order", "", 1]]
    assert c.told(rows, d) == {"DIXON": "Cessation of proposed joint venture arrangement", "TAX": "Show Cause Notice issued by the Income Tax Department"}


def test_without_an_answer_from_nse_nothing_is_said_about_news(monkeypatch):
    seen = []
    monkeypatch.setattr(c.market_pages, "news", lambda day, until: 1 / 0)
    monkeypatch.setattr(c, "log", lambda *a: None)
    monkeypatch.setattr(c.why, "wrong", lambda con, d, items, filed: seen.append(filed))
    c.went_wrong(None, date(2026, 12, 30), [], [])
    assert seen == [None]
