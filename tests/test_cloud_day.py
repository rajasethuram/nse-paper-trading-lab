"""The paper day in the cloud: right prices, right rules, repeatable, and never on top of a real book."""
from datetime import date, datetime

import pytest

from tradelab import cloud_day as c
from tradelab import day_brain, engine
from tradelab.data import nse_chart

D, PREV = "2026-12-28", "2026-12-24"


@pytest.fixture()
def lab(con, monkeypatch):
    names = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    for i, s in enumerate(names):
        con.executemany("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,turnover) VALUES (?,?,'EQ',?,?,?,?,1e9)",
                        [(s, PREV, 100, 101, 99, 100), (s, D, 100, 105, 95, 98)])
    monkeypatch.setattr(c, "previous_trading_day", lambda d: date.fromisoformat(PREV))
    monkeypatch.setattr(day_brain, "pick", lambda con, d: {"picks": [[s, 1.0] for s in names]})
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


def test_calls_are_scored_on_official_closes(lab, monkeypatch):
    monkeypatch.setattr(day_brain, "pick", lambda con, d: {"calls": {"up": ["AAA"], "down": ["BBB", "GONE"]}})
    r = c.score_calls(lab, date.fromisoformat(D))
    assert r["hits"] == {"UP": "0/1", "DOWN": "1/1"} and r["calls"][0]["move_pct"] == -2
