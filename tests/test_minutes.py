"""Saving 1-minute prices: exact prices back, bad evenings leave no half file, missed days are fetched later."""
from datetime import date, datetime

import numpy as np
import pytest

from tradelab import minutes as m
from tradelab.data import nse_chart
from tradelab.market import IST


def _candle(minute, px, vol=10):
    return {"time": minute * 60000, "open": px, "high": px + 1, "low": px - 1, "close": px + 0.05, "volume": vol}


@pytest.fixture()
def lab(con, tmp_path, monkeypatch):
    monkeypatch.setattr(m, "folder", lambda: tmp_path)
    monkeypatch.delenv("TRADELAB_OFFLINE")
    monkeypatch.setattr(m, "now", lambda: datetime(2026, 12, 29, 18, 30, tzinfo=IST))
    con.executemany("INSERT INTO daily_bars(symbol, date, series, close, turnover, isin) VALUES (?, '2026-12-01', 'EQ', 100, ?, 'INE1')",
                    [(f"S{i:03d}", 1000 - i) for i in range(220)])
    return con


def test_prices_come_back_exactly(lab, monkeypatch):
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [_candle(540, 5), _candle(555, 123.45), _candle(929, 200), _candle(940, 9)])
    assert m.save_day(lab, date(2026, 12, 29)) == 201                 # 200 stocks and Nifty
    names, bars = m.load("2026-12-29")
    assert names[0] == "S000" and "S200" not in names and bars.shape == (201, 375, 5)
    assert bars[0, 0].tolist() == [12345, 12445, 12245, 12350, 10] and bars[0, 374, 0] == 20000 and not bars[0, 1:374].any()


def test_a_bad_evening_saves_nothing_and_missed_days_come_later(lab, monkeypatch):
    asked = []

    def refuse(s, d):
        asked.append(d)
        raise OSError("refused")
    monkeypatch.setattr(nse_chart, "candles", refuse)
    assert set(m.catch_up(lab).values()) == {0} and m.saved() == [] and len(asked) == 15 * m.PER_EVENING
    monkeypatch.setattr(nse_chart, "candles", lambda s, d: [_candle(555, 100)])
    first = list(m.catch_up(lab))
    assert first[0] == "2026-12-29" and len(first) == m.PER_EVENING and first[1] < first[2] < first[3]    # today, then oldest first
    for _ in range(5):
        m.catch_up(lab)
    assert len(m.saved()) == m.NSE_KEEPS and m.catch_up(lab) == {}
    assert np.load(m.folder() / "2026-12-29.npz")["bars"].dtype == "int32"


def test_one_swing_position_is_at_most_one_lakh():
    from tradelab.config import settings
    a = settings()["account"]
    assert a["swing_capital"] * a["max_position_pct"] / 100 == 100000
