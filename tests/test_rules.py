from datetime import date, datetime

import pandas as pd
import pytest

from tradelab import charges, market
from tradelab.data import bhavcopy


def test_delivery_charges_buy_and_sell():
    buy = charges.fill_charges("equity_delivery", "BUY", 1000, 100)
    assert buy.stt == pytest.approx(100.0)
    assert buy.stamp == pytest.approx(15.0)
    assert buy.brokerage == 0
    assert buy.total == pytest.approx(100 + 2.97 + 0.1 + 15 + 0.18 * 3.07, abs=0.01)
    sell = charges.fill_charges("equity_delivery", "SELL", 1000, 100)
    assert sell.dp == pytest.approx(15.93)
    assert sell.stamp == 0


def test_intraday_brokerage_cap_and_stt_on_sell_only():
    buy = charges.fill_charges("equity_intraday", "BUY", 1000, 100)   # turnover 1 lakh, 0.03% = 30 -> cap 20
    assert buy.brokerage == pytest.approx(20.0)
    assert buy.stt == 0
    sell = charges.fill_charges("equity_intraday", "SELL", 1000, 100)
    assert sell.stt == pytest.approx(25.0)
    small = charges.fill_charges("equity_intraday", "BUY", 100, 10)   # 0.03% of 1000 = 0.30
    assert small.brokerage == pytest.approx(0.30)


def test_options_flat_brokerage():
    c = charges.fill_charges("options", "SELL", 444.55, 75)
    assert c.brokerage == 20.0
    assert c.stt == pytest.approx(444.55 * 75 * 0.001)


@pytest.mark.parametrize("price,tick", [(99.9, 0.01), (250, 0.05), (1341.6, 0.10), (9281, 0.50),
                                        (15000, 1.0), (25000, 5.0)])
def test_tick_table(price, tick):
    assert market.tick_size(price) == tick


def test_round_to_tick_modes():
    assert market.round_to_tick(1341.63, "down") == 1341.6
    assert market.round_to_tick(1341.63, "up") == 1341.7
    assert market.round_to_tick(237.934, "nearest") == 237.93   # below 250 the tick is 0.01
    assert market.round_to_tick(1341.66, "nearest") == 1341.7


def test_circuit_band_and_no_band():
    lo, hi = market.circuit_limits(100.0, 5)
    assert (lo, hi) == (95.0, 105.0)
    assert market.circuit_limits(100.0, None) is None


def test_session_state_weekend_and_hours():
    sat = datetime(2026, 12, 5, 11, 0, tzinfo=market.IST)
    mon_open = datetime(2026, 12, 7, 10, 0, tzinfo=market.IST)
    mon_pre = datetime(2026, 12, 7, 9, 5, tzinfo=market.IST)
    assert market.session_state(sat) == "closed"
    assert market.session_state(mon_open) == "open"
    assert market.session_state(mon_pre) == "pre_open"
    assert market.next_trading_day(date(2026, 12, 4)) == date(2026, 12, 7)


def test_parse_cm_udiff():
    raw = pd.DataFrame([
        {"TradDt": "2026-12-04", "TckrSymb": "VEDL", "SctySrs": "EQ", "ISIN": "INE205A01025", "OpnPric": "240",
         "HghPric": "240", "LwPric": "236.25", "ClsPric": "237.9", "PrvsClsgPric": "239.25",
         "TtlTradgVol": "5904829", "TtlTrfVal": "1405000000", "TtlNbOfTxsExctd": "50000"},
        {"TradDt": "2026-12-04", "TckrSymb": "GSEC1", "SctySrs": "GS", "ISIN": "X", "OpnPric": "100",
         "HghPric": "100", "LwPric": "100", "ClsPric": "100", "PrvsClsgPric": "100", "TtlTradgVol": "1",
         "TtlTrfVal": "100", "TtlNbOfTxsExctd": "1"},
    ])
    out = bhavcopy.parse_cm(raw, date(2026, 12, 4))
    assert list(out["symbol"]) == ["VEDL"]               # government securities dropped
    r = out.iloc[0]
    assert r["close"] == 237.9 and r["prev_close"] == 239.25 and r["volume"] == 5904829
    assert r["date"] == "2026-12-04"


def test_parse_cm_rejects_unknown_format():
    with pytest.raises(ValueError):
        bhavcopy.parse_cm(pd.DataFrame([{"SYMBOL": "X"}]), date(2026, 12, 4))
