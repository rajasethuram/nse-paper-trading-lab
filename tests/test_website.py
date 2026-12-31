"""The one website: every day adds up, nothing is lost when a job runs twice, and the page works. All figures here are invented."""
import json
import re
import shutil
import subprocess
from datetime import date

import pandas as pd
import pytest

from tradelab import checks, cloud_day, day_brain, live_day, momentum_book, website as w

D, NEXT = "2026-12-30", "2026-12-31"
PARTS = {"market": -30.0, "industry": 0.0, "stock": -50.0, "exit": 0.0, "slippage": -10.0, "charges": -10.0}


@pytest.fixture()
def data(monkeypatch, tmp_path):
    monkeypatch.setattr(w, "file", lambda: tmp_path / "records.json")
    return {"now": {"k": "now"}, "old": [{"k": "old", "s": "OLDY", "q": 10, "bought": "2026-12-08", "buy": 100.0, "px": 95.0, "state": "open", "sold": "", "why": "", "pnl": -50,
                                          "feed": {"symbol": "OLDY", "sell_on": D}}],
            "days": {D: {"k": "day", "day": D, "start": {"nav": 2_000_000, "calm": 2_000_000, "held": [["AAA", 100, 50.0], ["BBB", 20, 10.0]], "old": [["OLDY", 10, 95.0]]},
                         "plan": {"expected": 400, "trades": [{"s": "SHRT", "why": "x", "out": "15:00"}], "calls": {"up": ["UPUP"], "down": ["DWN"]},
                                  "swing": [{"do": "sell", "s": "AAA", "q": 40, "of": 100, "why": "y"}, {"do": "sell", "s": "BBB", "q": 20, "of": 20, "why": "y"},
                                            {"do": "buy", "s": "CCC", "money": 50000, "why": "z"}, {"do": "buy", "s": "CCC", "money": 25000, "why": "z"}],
                                  "old": [{"s": "OLDY", "q": 10, "why": "off"}]}}}}


def evening(day=D, net=1000.0, nav=2_010_000.0):
    pos = [{"half": 0, "symbol": "AAA", "qty": 60, "avg_price": 50.0, "opened": "2026-12-29", "close": 51.0, "value": 3060, "pnl": 60.0},
           {"half": 1, "symbol": "AAA", "qty": 40, "avg_price": 60.0, "opened": day, "close": 51.0, "value": 2040, "pnl": -360.0}]
    order = {"decided_on": day, "half": 0, "symbol": "AAA", "side": "SELL", "status": "pending", "qty": None, "target_value": None, "fill_date": None, "fill_price": None, "pnl": None, "note": "no longer in the list"}
    main = {"nav": {"date": day, "nav": nav, "cash": 5.0, "invested": 5.0}, "positions": pos, "realised": 0, "holding": 2, "brake": {"0": {"share": .8, "swing_pct": 31.0, "weak": False, "looked": day}},
            "orders": [order, order | {"symbol": "NEW", "side": "BUY", "target_value": 50000.0, "note": "rank 2: rose +90% in a year on its own, beyond the market's move"},
                       order | {"symbol": "BBB", "status": "filled", "fill_date": day, "qty": 20, "fill_price": 9.0, "pnl": -21.0}]}
    row = {"symbol": "SHRT", "net": -100.0, "parts": PARTS, "why": "only this stock moved against it", "warnings": [], "how": "stop", "to": day}
    sale = {"symbol": "BBB", "net": -50.0, "parts": {k: v / 2 for k, v in PARTS.items()}, "why": "", "how": "no longer in the list", "to": day}
    return {"upto": day, "next_day": NEXT, "not_published": [], "momentum_alerts": {}, "momentum": {"main": main, "calm": main | {"orders": []}},
            "day_trades": [{"day": day, "net": net, "crowd_trap_net": net, "trades": [{"symbol": "SHRT", "qty": 5, "sold": 10.0, "bought": 11.0, "time": "11:00", "why": "stop", "net": net, "rise5": 1, "price_0916": 10.0}]}],
            "calls": [{"day": day, "all_stocks_up_pct": 40.0, "calls": [{"symbol": "UPUP", "call": "UP", "move_pct": 1.0, "hit": True}, {"symbol": "DWN", "call": "DOWN", "move_pct": 2.0, "hit": False}]}],
            "wrong": {"list": [{"symbol": "DWN", "call": "DOWN", "why": "good news"}, {"symbol": "SHRT", "call": "SHORT", "why": "stopped at 11:00"}]},
            "old_swing": [{"symbol": "OLDY", "qty": 10, "bought": "2026-12-08", "entry": 100.0, "status": "closed", "price": 94.0, "sold_on": day, "why": "rule_switched_off", "pnl": -62.0}],
            "where_money_went": {"day trades": {"list": [row]}, "older swing": {"list": [row | {"symbol": "OLDY", "warnings": ["a small stock"]}]},
                                 "swing": {"list": [sale, sale, sale | {"symbol": "HELD", "to": None}], "today": {"net": -100.0, "parts": PARTS, "worst": [{"symbol": "BBB", "net": -100.0}]}}}}


@pytest.fixture()
def booked(con, data):
    momentum_book._ensure(con)
    con.executemany("INSERT INTO mom_nav(date, half, cash, invested, nav) VALUES (?,?,0,0,?)", [("2026-12-29", 0, 2_000_000), (D, 0, 2_010_000), (D, 10, 2_000_500)])
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status, qty, fill_price, target_value, note) "
                "VALUES ('2026-12-28', 0, 'AAA', 'BUY', 'filled', 60, 50, 50000, 'rank 7: +50% in the year to last month')")
    w.book(con, data, evening())
    w.chain(data)
    return data


def test_one_lakh_is_half_day_trades_and_half_swing(data):
    data["days"] = {"2026-12-28": {"state": "official", "net": 800, "swing": {"before": 2_000_000, "gain": 0}}, "2026-12-29": {"state": "first", "net": -500, "swing": {"before": 2_000_000, "gain": 20_000}},
                    "2026-12-30": {"state": "live", "net": 9_999, "swing": {"before": 2_020_000, "gain": 1}}}
    assert w.chain(data) == pytest.approx(100_400 * (1 + (-.005 + .01) / 2), abs=.01)
    assert data["days"]["2026-12-28"]["earned"] == 400 and "earned" not in data["days"]["2026-12-30"]                       # an open market does not count yet
    assert w.score(data)["good_days"] == 2 and w.score(data)["days"] == 2 and w.score(data)["day_trades"] == 300


def test_the_day_is_followed_with_exactly_what_was_planned(data):
    x = w.lists(data["days"][D])
    assert x["shorts"] == ["SHRT"] and x["longs"] == ["CCC:75000"]                                                          # both halves buy the same stock: one line
    assert x["hold"] == [("AAA", 60, 50.0)] and x["sell"] == [("AAA", 40, 50.0), ("BBB", 20, 10.0)]
    assert x["old"] == [] and x["sell_old"] == [("OLDY", 10, 95.0)] and (x["up"], x["down"]) == (["UPUP"], ["DWN"])


@pytest.mark.parametrize("clock,state", [("09:22", "live"), ("15:43", "first")])
def test_live_figures_wait_for_the_close(data, monkeypatch, clock, state):
    monkeypatch.setattr(w, "now", lambda: __import__("datetime").datetime(2026, 12, 30, *map(int, clock.split(":"))))
    monkeypatch.setattr(live_day, "run", lambda d=None, **k: {"day": D, "time": clock, "day_trades": [{"symbol": "SHRT", "opening_price": 10, "qty": 5, "sold": 9.99, "price_0916": 10, "status": "stopped", "price": 10.3, "time": "11:00", "net": -20.0}],
                                                              "day_trades_net": -20.0, "swing_result": -100, "held_result": 500, "sold_result": 100, "held": [{"symbol": "UPPY", "result": 900}, {"symbol": "BOTH", "result": -400}, {"symbol": "CALM", "result": 0}, {"symbol": "DEAD", "status": "no trades yet"}],
                                                              "sold": [{"symbol": "BOTH", "result": 100}], "swing": [{"symbol": "NEWY", "result": -100}], "old_swing": [{"symbol": "OLDY", "qty": 10, "sold": 94.0, "result": -12}],
                                                              "old_swing_result": -12, "nifty_from_open_pct": .1, "calls": {"list": [{"symbol": "UPUP", "call": "UP", "move_pct": 1.0, "hit": True}]}})
    got, day = w.live(data, date.fromisoformat(D)), data["days"][D]
    assert day["state"] == state and day["swing"] == {"before": 2_000_000, "gain": 500, "nav": 2_000_500, "by": [["BOTH", -300], ["NEWY", -100], ["UPPY", 900]]} and day["trades"][0]["how"] == "3% stop-loss"
    assert ("earned" in day) == (state == "first") and got["expected_day_trades"] == 400 and day["sold_old"][0]["px"] == 94.0
    day["state"], day["net"] = "official", 7
    w.live(data, date.fromisoformat(D))
    assert day["net"] == 7                                                                                                 # the official books are never overwritten


def test_an_evening_fills_the_day_what_we_hold_and_tomorrow(booked):
    day, now, nxt = booked["days"][D], booked["now"], booked["days"][NEXT]
    assert day["state"] == "official" and day["swing"] == {"before": 2_000_000, "nav": 2_010_000, "gain": 10_000, "calm": 2_000_500, "calm_gain": 500}
    assert day["earned"] == pytest.approx(100_000 * (.01 + .005) / 2) and [c["why"] for c in day["calls"]] == ["", "good news"]
    assert [(x["b"], x["s"], x["net"]) for x in day["loss"]] == [("day", "SHRT", -100), ("swing", "BBB", -100), ("old", "OLDY", -100), ("swing", "all stocks, this day", -100)]
    assert day["loss"][0]["why"] == "Stopped at 11:00" and day["loss"][2]["why"].endswith("a small stock") and sum(day["loss"][1]["p"]) == -100
    assert now["held"] == [{"s": "AAA", "q": 100, "on": "2026-12-29", "now": 51.0, "pnl": -300, "why": "Number 7 of 200: +50% in the year to last month", "buy": 54.0}]
    assert nxt["plan"]["swing"] == [{"do": "sell", "s": "AAA", "q": 60, "of": 100, "why": "No longer among the best 20"},
                                    {"do": "buy", "s": "NEW", "money": 50000, "why": "Number 2 of 200: rose +90% in a year on its own, beyond the market's move"}]
    assert nxt["start"]["held"] == [["AAA", 100, 51.0]] and nxt["start"]["old"] == [] and booked["old"][0]["state"] == "sold" and booked["old"][0]["why"] == "its old rule is switched off"
    assert day["old_total"] == -62


def test_the_two_funds_stand_apart_from_the_stocks(con, booked):
    out = evening()
    main = out["momentum"]["main"]
    fund = {"half": 0, "symbol": "GOLDBEES", "qty": 900, "avg_price": 100.0, "opened": D, "close": 101.0, "value": 90900.0, "pnl": 900.0, "fund": "gold"}
    main["positions"] += [fund, fund | {"half": 1}, fund | {"symbol": "LIQUIDCASE", "avg_price": 118.0, "close": 118.1, "pnl": 90.0, "fund": "overnight"}]
    order = main["orders"][0]
    main["orders"] += [order | {"symbol": "LIQUIDCASE", "qty": 300, "note": "pays for the new stocks"}, order | {"symbol": "TWICE", "side": "BUY", "target_value": 1000.4, "note": "x"},
                       order | {"symbol": "TWICE", "side": "BUY", "half": 1, "target_value": 2000.4, "note": "x"},
                       order | {"symbol": "BBB", "half": 1, "status": "filled", "fill_date": D, "qty": 60, "fill_price": 10.0, "pnl": 1.0}]
    w.book(con, booked, out)
    now, nxt = booked["now"], booked["days"][NEXT]
    assert [x["s"] for x in now["held"]] == ["AAA"] and [(x["s"], x["fund"], x["q"], x["pnl"]) for x in now["funds"]] == [("LIQUIDCASE", "overnight", 900, 90), ("GOLDBEES", "gold", 1800, 1800)]
    assert ["GOLDBEES", 1800, 101.0] in nxt["start"]["held"] and {"do": "sell", "s": "LIQUIDCASE", "q": 300, "of": 900, "why": "Pays for the new stocks"} in nxt["plan"]["swing"]
    assert {"do": "buy", "s": "TWICE", "money": 3000, "why": "X"} in nxt["plan"]["swing"]                                    # an order of both halves is one line
    assert [(o["s"], o["q"], o["px"], o["pnl"]) for o in booked["days"][D]["orders"]] == [("BBB", 80, 9.75, -20.0)]
    x = w.lists(nxt)
    assert ("LIQUIDCASE", 600, 118.1) in x["hold"] and ("LIQUIDCASE", 300, 118.1) in x["sell"]


def test_words_stay_when_the_evening_is_worked_out_again(con, booked):
    assert w.note(booked, {"day": D, "why": {"SHRT": "a big order"}, "learn": {"SHRT": "nothing"}, "learned": ["one", "one"], "news": {"SHRT": "an order", "AAA": "a vote"}, "head": "A day",
                          "swing": ["Two fell together"], "learnt": 1})["not_found"] == []
    w.note(booked, {"day": D, "learned": ["one", "two"]})
    w.book(con, booked, evening(net=1100.0))
    day = booked["days"][D]
    assert day["loss"][0]["say"] == "a big order" and day["learned"] == ["one", "two"] and day["head"] == "A day" and day["net"] == 1100.0 and day["swing_say"] == ["Two fell together"]
    assert day["plan"]["trades"][0]["news"] == "an order" and day["plan"]["swing"][0]["news"] == "a vote"
    assert w.note(booked, {"day": D, "why": {"NOBODY": "x"}})["not_found"] == ["why: NOBODY"]
    with pytest.raises(SystemExit):
        w.note(booked, {"day": "30 Dec"})


def test_the_morning_writes_the_plan_and_keeps_the_swing_orders(con, data, monkeypatch):
    monkeypatch.setattr(cloud_day, "picks", lambda con, d: {"picks": [[s, 1.0] for s in "PQRSTU"], "with_futures": ["P", "Q"], "why": {"P": "because"}, "strength": {"day": "weak", "avg_day": 335, "won_pct": 55},
                                                            "calls": {"up": ["X"], "down": ["Y"]}, "refused": {"Z": "on NSE's watch list"}, "brain": "prices only", "missing": {}})
    seen = []
    monkeypatch.setattr(live_day, "filings", lambda names, d: seen.extend(names) or [])
    got, plan = w.morning(con, data, date.fromisoformat(D)), data["days"][D]["plan"]
    assert [t["s"] for t in plan["trades"]] == list("PQRS")[:day_brain.NAMES] and [t["out"] for t in plan["trades"]] == ["15:00", "15:00", "15:10", "15:10"]
    assert plan["expected"] == 335 and len(plan["swing"]) == 4 and got["spares"] == ["T", "U"] and set("PQRS") | {"AAA", "CCC", "OLDY"} <= set(seen)
    assert w.morning(con, data, date.fromisoformat(D), ["Q"])["spares"] == ["U"] and [t["s"] for t in data["days"][D]["plan"]["trades"]] == list("PRST")        # Q is suspended today
    w.note(data, {"day": D, "news": {"R": "a big order"}})
    monkeypatch.setattr(live_day, "filings", lambda names, d: [{"symbol": "P", "time": "29-Dec-2026 18:41:07", "subject": "Trading Window", "text": ""}, {"symbol": "P", "time": "30-Dec-2026 07:05:00", "subject": "Press Release", "text": ""}])
    w.morning(con, data, date.fromisoformat(D))                                                                               # written again by the next start of the server
    plan = data["days"][D]["plan"]
    assert [t["s"] for t in plan["trades"]] == list("PRST") and plan["trades"][1]["news"] == "a big order" and plan["skip"] == ["Q"]
    assert plan["filed"] == {"P": ["Trading Window (29 Dec, 18:41)", "Press Release (30 Dec, 07:05)"]}
    monkeypatch.setattr(cloud_day, "picks", lambda con, d: {"error": "NSE has not published it"})
    assert w.morning(con, data, date.fromisoformat(D))["error"] and data["days"][D]["plan"]["expected"] == 335                  # a failure takes nothing away


def test_missed_evenings_are_made_up_for_one_by_one(con, data, monkeypatch):
    ran = []

    def run(con, d, days, old, plan, look_up=False):
        ran.append((d.isoformat(), days, bool(old), plan["short"]))
        momentum_book._ensure(con)
        con.execute("INSERT OR REPLACE INTO mom_nav(date, half, cash, invested, nav) VALUES (?,0,0,0,2000000)", (d.isoformat(),))
        return evening(d.isoformat()) | {"next_day": "2027-01-01"}
    monkeypatch.setattr(cloud_day, "run", run)
    monkeypatch.setattr(cloud_day, "start_clean", lambda con: None)
    monkeypatch.setattr(cloud_day, "sessions", lambda upto: [x for x in (date(2026, 12, 29), date(2026, 12, 30), date(2026, 12, 31)) if x <= upto])
    monkeypatch.setattr(checks, "run", lambda con, data, d: [{"what": "?", "ok": True, "seen": ""}])
    data["days"]["2026-12-29"] = {"k": "day", "day": "2026-12-29", "state": "official", "net": 5, "swing": {"before": 2_000_000, "gain": 0}}
    out = w.evening(con, data, date(2026, 12, 31))
    assert [r[0] for r in ran] == [D, NEXT] and ran[0][3] == ["SHRT"] and ran[0][1] == [date(2026, 12, 30)] and out["booked"] == [D, NEXT] and data["days"]["2026-12-29"]["net"] == 5
    data["days"]["2026-12-29"]["trades"] = [{"s": "OLD1"}, {"s": "OLD2"}]
    w.evening(con, data, date(2026, 12, 29))
    assert ran[-1][3] == ["OLD1", "OLD2"]                                                                                    # booked again, but without a written plan: its trades stay
    monkeypatch.setattr(cloud_day, "run", lambda con, d, *a, **k: {"not_published": [d.isoformat()], "day_trades": []})
    assert w.evening(con, data, date(2026, 12, 31)) == {"booked": [], "not_published": [NEXT]}


def test_the_older_chart_calls_are_checked_at_the_close(con, booked):
    con.executemany("INSERT INTO daily_bars(symbol, date, series, close, prev_close) VALUES (?,?,'EQ',?,?)", [("GOUP", D, 102.0, 100.0), ("GODN", D, 101.0, 100.0), ("FLAT", D, 100.0, 100.0)])
    calls = [{"s": "GOUP", "c": "UP", "ok": None}, {"s": "GODN", "c": "DOWN", "ok": None}, {"s": "FLAT", "c": "UP", "ok": None}, {"s": "GONE", "c": "UP", "ok": None}]
    w.note(booked, {"day": D, "chart": {"calls": calls}})
    w.book(con, booked, evening())
    chart = booked["days"][D]["chart"]
    assert [(c["ok"], c.get("m"), c.get("pnl")) for c in chart["calls"]] == [(True, 2.0, 1750), (False, 1.0, -1250), (False, 0.0, -250), (None, None, None)] and chart["net"] == 250


def test_every_finished_day_gets_a_line_about_the_market(con, data, monkeypatch):
    def index_file(d):
        if d.isoformat() == D:
            raise RuntimeError("not published yet")
        rows = [("Nifty 50", 25300.0, 25400.0), ("Nifty IT", 102.0, 100.0), ("Nifty Media", 101.0, 100.0), ("Nifty Bank", 100.0, 100.0), ("Nifty Metal", 98.0, 100.0), ("Nifty Auto", 97.0, 100.0), ("India VIX", 13.1, 12.9)]
        return pd.DataFrame(rows, columns=["name", "close", "prev_close"])
    monkeypatch.setattr(w.bhavcopy, "load_index_close", index_file)
    con.executemany("INSERT INTO daily_bars(symbol, date, series, close, prev_close) VALUES (?,'2026-12-29','EQ',?,100)", [("A", 101), ("B", 99), ("C", 98), ("D", 100)])
    data["days"] |= {"2026-12-29": {"k": "day", "day": "2026-12-29"}, NEXT: {"k": "day", "day": NEXT}}
    w.markets(con, data, D)
    assert data["days"]["2026-12-29"]["market"] == "Nifty 50 fell 0.4% to 25,300. 1 shares rose, 2 fell. Best: IT +2.0%, media +1.0%. Worst: cars −3.0%, metals −2.0%. Fear index (India VIX): 13.1."
    assert "market" not in data["days"][D] and "market" not in data["days"][NEXT]                                            # too early: the next job looks again


def test_files_keep_every_record_and_the_repairs(data, monkeypatch, tmp_path):
    page, records = w.save(data)
    rows = json.loads(open(records).read())
    assert open(records).read().count("\n") == len(rows) + 2 and "OLDY" not in open(page).read()                              # one line each; the page itself holds no figures
    back = w.load()
    assert back["days"][D]["plan"] == data["days"][D]["plan"] and back["old"] == data["old"] and back["now"]["goal"] == [13, 20]
    kinds = {k: [r for r in rows if r["k"] == k] for k in ("fix", "idea", "built")}
    assert all(r["day"] for r in kinds["fix"] + kinds["idea"] + kinds["built"]) and any(r["yes"] for r in kinds["idea"]) and all(".md" not in r["result"] for r in kinds["idea"])
    w.save(back | {"days": {}})
    assert len(list(tmp_path.glob("before-*.json"))) == 1 and D in list(tmp_path.glob("before-*.json"))[0].read_text()          # the first save of a day keeps the state before it


def test_checks_find_a_fault(con, booked):
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status, qty, fill_price, target_value, fill_date) VALUES (?, 0, 'BIG', 'BUY', 'filled', 1000, 120, 50000, ?)", (D, D))
    booked["days"][D]["loss"][0]["p"] = [-1, 0, 0, 0, 0, 0]
    got = {c["what"]: c for c in checks.run(con, booked, D)}
    assert got["Is every trade as small as planned?"]["ok"] is False and got["Is every result explained to the rupee?"]["ok"] is False
    assert got["Are the old swing rules off?"]["ok"] is True and got["Is every trading day booked?"]["ok"] is False and got["Do all automatic tests pass?"]["ok"] is None
    gold = "Is a quarter in gold, and does no money lie idle?"
    assert got[gold]["ok"] is None
    con.execute("UPDATE mom_nav SET cash=1000 WHERE half<10")
    con.executemany("INSERT INTO mom_positions(half, symbol, qty, avg_price, opened) VALUES (0,?,?,100,?)", [("GOLDBEES", 5000, D), ("LIQUIDCASE", 9000, D)])
    sale = "Swing: bought at the close, sold at the open?"
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status) VALUES ('2026-12-01', 0, 'LATE', 'SELL', 'pending')")
    con.execute("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, volume, turnover) VALUES ('LATE', ?, 'EQ', 100, 101, 60, 60, 1, 80)", (D,))
    late = {c["what"]: c for c in checks.run(con, booked, D)}[sale]
    assert late["ok"] is False and "LATE" in late["seen"]                                               # traded all day, and our sale still waits
    con.execute("UPDATE daily_bars SET open=95, high=95, low=95, close=95 WHERE symbol='LATE'")
    late = {c["what"]: c for c in checks.run(con, booked, D)}[sale]
    assert late["ok"] is not False                                                                      # nobody could sell it
    con.execute("DELETE FROM mom_orders WHERE symbol='LATE'")
    seen = {c["what"]: c for c in checks.run(con, booked, D)}[gold]
    assert seen["ok"] is True and seen["seen"].startswith("25% in the gold fund, 45% in the overnight fund")
    con.execute("UPDATE mom_positions SET qty=1000 WHERE symbol='GOLDBEES'")
    assert {c["what"]: c for c in checks.run(con, booked, D)}[gold]["ok"] is False
    con.execute("DELETE FROM mom_positions")
    booked["now"]["checks"] = list(got.values())
    w.note(booked, {"tests": {"passed": 9, "failed": 0}})
    assert len(booked["now"]["checks"]) == len(got) and booked["now"]["checks"][-1]["ok"] is True and checks.run(con, booked, D)[-1]["ok"] is True


def test_the_page_is_one_working_script():
    html = w.PAGE.read_text()
    code = re.search(r"<script>(.*)</script>", html, re.S)[1]
    for tag in ("home", "market", "stocks", "days", "fixes"):
        assert f'href="#{tag}"' in html
    pages = set(re.search(r"const VIEW = \{(.*?)\}", code)[1].replace("stocks: stocks_", "stocks").split(", "))
    second = set(re.findall(r'\["([a-z]+)", "[A-Z]', re.search(r"const SUB = (.*)", code)[1]))
    assert second <= pages and pages - second == {"home", "stocks", "stock"}                                                 # every page can be reached, and old links still work
    assert set(re.findall(r'\["(\w+)", "[^"]*"\]', re.search(r"const SUB = (.*)", code)[1])) >= {"days", "swing", "losses", "fixes", "tests"}
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", "-"], input=code, text=True, capture_output=True)
        assert r.returncode == 0, r.stderr


@pytest.mark.parametrize(("before", "kept"), [("first", True), ("official", True), ("live", False), (None, False)])
def test_what_moved_the_swing_book_stays_only_with_closing_prices(con, data, before, kept):
    momentum_book._ensure(con)
    con.executemany("INSERT INTO mom_nav(date, half, cash, invested, nav) VALUES (?,?,0,0,?)", [("2026-12-29", 0, 2_000_000), (D, 0, 2_010_000)])
    data["days"][D] = (data["days"].get(D) or {}) | {"k": "day", "day": D, "state": before, "swing": {"before": 1, "gain": 2, "nav": 3, "by": [["BOTH", -300]]}}
    w.book(con, data, evening())
    s = data["days"][D]["swing"]
    assert s["gain"] == 10_000 and s.get("by") == ([["BOTH", -300]] if kept else None)


def test_a_better_reason_reaches_the_wrong_call(monkeypatch):
    day = {"k": "day", "day": D, "calls": [{"s": "DIXON", "c": "UP", "ok": False, "why": "a meeting"}, {"s": "GOOD", "c": "UP", "ok": True, "why": ""}]}
    monkeypatch.setattr(w, "day_of", lambda data, d: day)
    out = w.note({"now": {}}, {"day": D, "why": {"DIXON": "It cancelled a joint venture", "GOOD": "x"}})
    assert [c["why"] for c in day["calls"]] == ["It cancelled a joint venture", ""] and out["not_found"] == ["why: GOOD"]


def test_what_leaving_with_a_profit_would_have_brought():
    a = {"s": "A", "q": 1000, "sold": 25.0, "at": "15:00", "net": 100.0, "path": [25, 23.5, 22.5, 24.8]}
    b = {"s": "B", "q": 100, "sold": 250.0, "at": "09:25", "net": -780.0, "path": [250, 257.5]}               # stopped after the second step
    x = w.early({"trades": [a, b]})
    assert x["at"] == "09:30" and 1600 < x["best"] < 1700                                                    # A stood at about +2,450, B had lost 780
    assert x["left"] == {"1000": x["best"], "1500": x["best"], "2000": -680}                                 # never reached: the day's own result
    assert w.early({"trades": [a, b | {"path": None}]}) == {} and w.early({"trades": []}) == {}
