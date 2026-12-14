import calendar
import sqlite3
from datetime import datetime

from fastapi.testclient import TestClient

from tradelab import chart
from tradelab.api import app
from tradelab.db import SCHEMA


def _ist(s: str) -> int:
    return calendar.timegm(datetime.fromisoformat(s).timetuple())


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    rows = [("ABC", _ist(f"2026-12-14T09:{m:02d}:00"), 100 + m, 101 + m, 99 + m, 100.5 + m, 10, "t") for m in range(15, 25)]
    rows.append(("ABC", _ist("2026-12-14T15:40:00"), 500, 500, 500, 500, 99999, "t"))   # closing-session tick: dropped
    con.executemany("INSERT INTO intraday_bars VALUES (?,?,?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume) VALUES "
                "('ABC','2026-12-11','EQ',90,95,89,94,1000),('ABC','2026-12-12','EQ',94,99,93,98,1200)")
    con.execute("INSERT INTO trades(symbol,setup,style,product,direction,qty,entry_time,entry_price,stop,target,risk_per_unit,"
                "session_date,status) VALUES ('ABC','intra_orb15','intraday','MIS','LONG',5,'2026-12-14T09:17:00',117,110,130,7,"
                "'2026-12-14','open')")
    return con


def test_intraday_candles_bucket_and_skip_after_hours():
    con = _db()
    c = chart.intraday(con, "ABC", "5m")
    assert [b["time"] for b in c] == [_ist("2026-12-14T09:15:00"), _ist("2026-12-14T09:20:00")]
    first = c[0]
    assert (first["open"], first["high"], first["low"], first["close"], first["volume"]) == (115, 120, 114, 119.5, 50)


def test_build_carries_trades_with_ist_epochs_and_quotes():
    con = _db()
    d = chart.build(con, "abc", "1d")
    assert d["symbol"] == "ABC" and d["has_intraday"] and len(d["candles"]) == 2
    assert d["trades"][0]["entry_ts"] == _ist("2026-12-14T09:17:00")
    q = chart.quotes(con, ["ABC", "NOPE"])
    assert "NOPE" not in q and q["ABC"]["prev"] == 98 and q["ABC"]["price"] == 124.5   # newest in-session 1-min close wins


def test_chart_routes_respond():
    c = TestClient(app)
    assert c.get("/api/chart/NOSUCH?tf=5m").json()["candles"] == []
    assert c.get("/api/chart/NOSUCH?tf=bogus").json()["tf"] == "1d"
    assert c.get("/api/quotes?s=NOSUCH").json() == {}
    assert c.get("/vendor/lightweight-charts.js").status_code == 200


def test_intraday_single_day():
    con = _db()
    assert len(chart.intraday(con, "ABC", "5m", day="2026-12-14")) == 2
    assert chart.intraday(con, "ABC", "5m", day="2026-12-13") == []


def test_ask_and_viz_endpoints():
    c = TestClient(app)
    assert c.get("/api/ask", params={"q": "open the heat map"}).json()["go"] == "#map"
    assert c.get("/api/ask", params={"q": "which method works best"}).json()["title"].startswith("Buy methods")
    assert c.get("/api/ask", params={"q": ""}).json()["kind"] == "help"
    for u in ("/api/map", "/api/map?period=1w", "/api/replay-day", "/api/ideas"):
        assert c.get(u).status_code == 200, u


def test_skip_groups():
    from tradelab.viz import skip_group
    assert skip_group("quality 56/100 below 60") == "Quality too low"
    assert skip_group("sector Finance is full (max 10% of capital)") == "Sector already full"
    assert skip_group("method switched off (failed the 2-year test)") == "Method switched off"
    assert skip_group("daily loss cap: realised loss + open risk today would exceed") == "Daily loss limit"


def test_market_day_route():
    r = TestClient(app).get("/api/market-day", params={"day": "2026-12-14"})
    assert r.status_code == 200 and set(r.json()) >= {"day", "nifty", "up", "down", "total"}
