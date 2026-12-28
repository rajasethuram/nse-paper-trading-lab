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
    assert r["day_trades"][1]["status"] == "no trades yet" and r["swing"][0]["result"] == -500
    assert [f["symbol"] for f in r["filings"]] == ["AAA"] and r["day_trades_net"] == r["day_trades"][0]["net"]
    assert v.run(["AAA"], [], date(2026, 12, 27)) == {"day": "2026-12-27", "time": r["time"], "trading_day": False}


def test_money_never_passes_the_limit(monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: bars((0, 100), (374, 99)))
    r = v.run(list("ABCDE"), [], D)
    assert sum(t["qty"] * t["sold"] for t in r["day_trades"]) <= 95_000
