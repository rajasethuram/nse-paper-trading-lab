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
    assert c.stt == pytest.approx(444.55 * 75 * 0.0015)   # options STT 0.15% of premium from 1 Apr 2026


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


def test_legacy_cm_parses_to_same_columns():
    import pandas as pd
    from datetime import date
    from tradelab.data.bhavcopy import parse_cm_legacy
    raw = pd.DataFrame([
        {"SYMBOL": "RELIANCE", "SERIES": "EQ", "OPEN": "2580", "HIGH": "2600", "LOW": "2570", "CLOSE": "2590.5",
         "LAST": "2591", "PREVCLOSE": "2575", "TOTTRDQTY": "1000", "TOTTRDVAL": "2590500", "TIMESTAMP": "29-DEC-2023",
         "TOTALTRADES": "50", "ISIN": "INE002A01018", "": ""},
        {"SYMBOL": "182D040124", "SERIES": "TB", "OPEN": "99.9", "HIGH": "99.9", "LOW": "99.9", "CLOSE": "99.9",
         "LAST": "99.9", "PREVCLOSE": "99.7", "TOTTRDQTY": "2000", "TOTTRDVAL": "199800", "TIMESTAMP": "29-DEC-2023",
         "TOTALTRADES": "1", "ISIN": "IN002023Y144", "": ""},
    ])
    out = parse_cm_legacy(raw, date(2023, 12, 29))
    assert list(out["symbol"]) == ["RELIANCE"]
    r = out.iloc[0]
    assert r["close"] == 2590.5 and r["prev_close"] == 2575 and r["volume"] == 1000 and r["date"] == "2023-12-29"


def test_breakeven_trail_after_1r_close():
    import json
    import pandas as pd
    from tradelab.paper import daily_exit
    trade = {"plan": json.dumps({"exit": "target_stop", "max_days": 20}), "stop": 90.0, "target": 130.0,
             "entry_price": 100.0}
    bars = pd.DataFrame([
        {"date": "d0", "open": 100, "high": 104, "low": 99, "close": 103},
        {"date": "d1", "open": 103, "high": 112, "low": 102, "close": 111},    # close >= entry + 1R (110)
        {"date": "d2", "open": 109, "high": 110, "low": 99.5, "close": 100},  # falls back: stopped at entry
    ])
    out = daily_exit(trade, bars)
    assert out["reason"] == "breakeven" and out["price"] == 100.0 and out["date"] == "d2"


def test_volatility_cap_limits_size():
    from tradelab.risk import Account, size
    from tradelab.setups.base import Signal
    acct = Account(capital=1_000_000, cash_free=1_000_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0)
    sig = Signal("X", "swing", "s", "LONG", "equity_delivery", "next_open", stop=95, target=110, ref_price=100,
                 plan={"atr14": 40.0})
    # risk sizing alone: 10,000 / 5 = 2,000 shares; volatility cap: 1,000,000 x 2% / 40 = 500
    assert size(sig, 100.0, acct) == 500


def test_candle_support_hammer_at_vwap():
    import pandas as pd
    from tradelab.setups.intraday import candle_support
    rows, t0, px = [], pd.Timestamp("2026-12-07 09:15"), 100.0
    for m in range(75):                       # 15 five-minute bars of flat trade near 100
        rows.append({"dt": t0 + pd.Timedelta(minutes=m), "open": px, "high": px + 0.1, "low": px - 0.1,
                     "close": px, "volume": 1000})
    # 10:30-10:35: a hammer that dips to the session VWAP (~100) and closes high, on heavy volume
    base = t0 + pd.Timedelta(minutes=75)
    seq = [(100.0, 100.0, 99.88, 99.9), (99.9, 99.95, 99.9, 99.95), (99.95, 100.0, 99.95, 100.0),
           (100.0, 100.08, 100.0, 100.06), (100.06, 100.06, 100.05, 100.06)]
    for k, (o, h, l, c) in enumerate(seq):
        rows.append({"dt": base + pd.Timedelta(minutes=k), "open": o, "high": h, "low": l, "close": c,
                     "volume": 3000})
    rows.append({"dt": base + pd.Timedelta(minutes=5), "open": 100.2, "high": 100.3, "low": 100.1, "close": 100.2,
                 "volume": 1000})
    s = candle_support("TEST", pd.DataFrame(rows))
    assert s is not None and s.setup == "intra_candle_sr" and s.stop < s.ref_price < s.target
    assert "hammer" in s.reasons[0]


def test_news_scan_scores_headlines_offline(con):
    """Own database (con fixture): the shared one can be left locked by an earlier test."""
    from datetime import date
    from tradelab import news
    for sym in ("NEWSCO", "BADCO"):
        con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,"
                    "turnover,trades,isin) VALUES (?, '2032-01-05','EQ',100,101,99,100,100,1,9e8,1,'INE1')", (sym,))
    items = [{"source": "T", "title": "NEWSCO bags big order, shares jump", "desc": "", "link": "x", "published": ""},
             {"source": "T", "title": "Stocks to buy today: analyst recommends NEWSCO", "desc": "", "link": "y",
              "published": ""},
             {"source": "T", "title": "BADCO falls after penalty", "desc": "", "link": "z", "published": ""}]
    rows = {r["symbol"]: r for r in news.scan(con, date(2032, 1, 6), online=False, items=items, filings=[], gaps={})}
    assert rows["NEWSCO"]["score"] == 2 and rows["NEWSCO"]["tips"][0]["side"] == "BUY"
    assert rows["BADCO"]["score"] == -1
    assert news.watch_symbols(con, date(2032, 1, 6))[0] == "NEWSCO"


def test_news_ai_score_overrides_keywords():
    from datetime import date
    from tradelab.db import connect
    from tradelab import news
    con = connect()
    for sym in ("NEWSCO", "OLDCO"):
        con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,"
                    "turnover,trades,isin) VALUES (?, '2032-01-05','EQ',100,101,99,100,100,1,9e8,1,'INE1')", (sym,))
    items = [{"source": "T", "title": "NEWSCO profit jumps", "desc": "", "link": "x", "published": ""}]
    ai = [{"symbol": "NEWSCO", "score": -2, "reason": "profit up but below estimates", "new": True, "link": "x"},
          {"symbol": "OLDCO", "score": 2, "reason": "order already reported last week", "new": False, "link": "y"},
          {"symbol": "NOTLIQUID", "score": 3, "reason": "x", "new": True, "link": "z"}]
    rows = {r["symbol"]: r for r in news.scan(con, date(2032, 1, 7), online=False, items=items, filings=[], gaps={},
                                              ai=ai)}
    assert rows["NEWSCO"]["score"] == -2                      # keywords said +1, AI read the article: -2
    assert rows["OLDCO"]["score"] == 1                        # already-known news counts half
    assert "NOTLIQUID" not in rows
    con.commit()
    con.close()


def test_news_target_from_headline():
    from tradelab import news
    assert news._target("Buy NEWSCO, target price of Rs 1,250: analyst", 1000)["target"] == 1250
    t = news._target("Axis sees NEWSCO rising up to 23%", 100)
    assert t["target"] == 123 and t["kind"] == "up to %"
    assert news._target("NEWSCO shares crash 52% in a year", 100) is None        # past move, not a target
    assert news._target("NEWSCO target Rs 50,000", 100) is None                  # fails the sanity check


def test_news_reads_full_article_for_target(monkeypatch):
    from datetime import date
    from tradelab.db import connect
    from tradelab import news
    con = connect()
    con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,"
                "turnover,trades,isin) VALUES ('FULLCO','2032-02-02','EQ',100,101,99,100,100,1,9e8,1,'INE2')")
    monkeypatch.setattr(news, "fetch_article", lambda url: "Markets were mixed. Brokerage Alpha has a buy on "
                        "FULLCO with a target price of Rs 130. OTHERCO looks weak.")
    items = [{"source": "T", "title": "3 stocks to watch this week", "desc": "FULLCO among picks", "link": "u",
              "published": ""}]
    r = news.scan(con, date(2032, 2, 3), online=False, items=items, filings=[], gaps={})[0]
    assert r["symbol"] == "FULLCO" and r["target"] == 130 and r["headlines"][0]["full"]
    assert r["score"] == 1 and r["tips"][0]["side"] == "BUY"
    con.commit()
    con.close()


def test_news_target_belongs_to_its_own_stock():
    import re
    from tradelab import news
    x = ["1] Sagility: Buy at 45.10 | Target 49 | Stop-loss 43; 2] Websol Energy: Buy at 68.66 | Target 76 | Stop-loss 64.90."]
    assert news._target_near(x, [re.compile("Websol Energy")], 68.66)["target"] == 76
    assert news._target_near(x, [re.compile("Sagility")], 45.1)["target"] == 49


def test_sector_room_leaves_space_for_a_smaller_position(monkeypatch):
    import tradelab.sectors as sectors
    from tradelab import risk
    from tradelab.db import connect
    con = connect()
    monkeypatch.setattr(sectors, "sector_of", lambda con, s, online=True: "Jewellery")
    sec, room = risk.sector_room(con, "TITAN", 1_000_000)
    held = sum(r[0] * r[1] for r in con.execute("SELECT qty, entry_price FROM trades WHERE status='open'"))
    assert sec == "Jewellery" and room == max(0.0, 100_000 - held)   # 10% of capital minus what is open
    con.close()


def test_tight_stop_cannot_make_a_leveraged_position():
    from tradelab.risk import Account, size
    from tradelab.setups.base import Signal
    acct = Account(capital=1_000_000, cash_free=1_000_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0)
    # M&M 07-Dec: entry 3390.18, stop 3381.60 -> 1% risk alone = 1,165 shares (Rs 39.5L, ~4x capital)
    sig = Signal("M&M", "intraday", "intra_candle_sr", "LONG", "equity_intraday", "next_bar_open",
                 stop=3381.6, target=3404.4, ref_price=3390.18, plan={})
    q = size(sig, 3390.18, acct)
    assert q == 73 and q * 3390.18 <= 250_000          # intraday: capped at 25% of capital (intraday_overrides)


def test_no_leverage_total_exposure_within_cash():
    from tradelab.risk import Account, size
    from tradelab.setups.base import Signal
    # Rs 3L already used by open positions: only the free cash (minus 5% buffer) can be used
    acct = Account(capital=1_000_000, cash_free=300_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0)
    sig = Signal("X", "intraday", "s", "LONG", "equity_intraday", "next_bar_open", stop=99.5, target=101, ref_price=100,
                 plan={})
    q = size(sig, 100.0, acct)
    assert q * 100 <= 300_000 - 50_000


def test_drawdown_brake_blocks_new_trades():
    from datetime import datetime
    from tradelab.risk import Account, gate
    from tradelab.setups.base import Signal
    acct = Account(capital=890_000, cash_free=890_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0)
    sig = Signal("X", "swing", "s", "LONG", "equity_delivery", "next_open", stop=95, target=110, ref_price=100, plan={})
    assert any("drawdown brake" in b for b in gate(sig, 100.0, 10, acct, datetime(2032, 1, 5, 10, 0)))


def test_intraday_and_swing_have_separate_daily_caps():
    from datetime import datetime
    from tradelab.risk import Account, gate
    from tradelab.setups.base import Signal
    acct = Account(capital=1_000_000, cash_free=1_000_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=5, intraday_entries_today=3)
    intra = Signal("X", "intraday", "s", "LONG", "equity_intraday", "next_bar_open", stop=99, target=102, ref_price=100,
                   plan={})
    swing = Signal("Y", "swing", "s", "LONG", "equity_delivery", "next_open", stop=95, target=110, ref_price=100, plan={})
    when = datetime(2032, 1, 5, 10, 0)
    assert not any("entries a day" in b for b in gate(intra, 100.0, 10, acct, when))
    assert any("swing entries a day" in b for b in gate(swing, 100.0, 10, acct, when))


def test_plan_with_numpy_values_is_saved():
    import json
    import numpy as np
    from tradelab.paper import _np
    assert json.loads(json.dumps({"ok": np.bool_(True), "x": np.float64(1.5)}, default=_np)) == {"ok": True, "x": 1.5}


def test_swing_budget_and_minimum_size():
    from tradelab.risk import Account, size
    from tradelab.setups.base import Signal
    sig = Signal("Y", "swing", "s", "LONG", "equity_delivery", "next_open", stop=95, target=110, ref_price=100, plan={})
    full = Account(capital=1_000_000, cash_free=55_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0, swing_value=945_000)
    assert size(sig, 100.0, full) == 0                 # only Rs 5,000 usable after the 5% buffer: below Rs 20,000 minimum
    room = Account(capital=2_000_000, cash_free=1_800_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0, swing_value=200_000)
    assert size(sig, 100.0, room) == 1000              # 5% of the Rs 20 lakh swing book: Rs 1 lakh in one stock


def test_market_mood_cuts_entry_caps_and_money():
    from datetime import datetime
    from tradelab.risk import Account, gate, size
    from tradelab.setups.base import Signal
    acct = Account(capital=1_000_000, cash_free=1_000_000, open_risk=0, today_realised=0, today_open_risk=0,
                   entries_today=0, intraday_entries_today=6, open_value=300_000, exposure_ceiling=0.4,
                   mood="correction")
    sig = Signal("X", "intraday", "s", "LONG", "equity_intraday", "next_bar_open", stop=99, target=102, ref_price=100,
                 plan={})
    assert any("intraday entries" in b and "correction" in b for b in gate(sig, 100.0, 10, acct, datetime(2032, 1, 5, 10)))
    assert size(sig, 100.0, acct) * 100 <= 1_000_000 * 0.4 - 300_000      # only Rs 1L more may go into positions


def test_monthly_expiry_is_last_tuesday():
    from datetime import date
    from tradelab.guards import monthly_expiry
    e = monthly_expiry(date(2027, 3, 10))
    assert e.month == 3 and e.weekday() in (1, 0) and e.day >= 22


def test_correlated_stock_is_refused():
    import numpy as np
    from tradelab.db import connect
    from tradelab.guards import correlation_block
    con = connect()
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 80)
    for sym, noise in (("CORA", 0.0), ("CORB", 0.0005)):
        px = 100.0
        for i, x in enumerate(r):
            prev, px = px, px * (1 + x + rng.normal(0, noise))
            con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,"
                        "turnover,trades,isin) VALUES (?,?, 'EQ',?,?,?,?,?,1,1,1,'INE0')",
                        (sym, f"2033-{1 + i // 28:02d}-{1 + i % 28:02d}", prev, px, prev, px, prev))
    con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop,"
                " target, risk_per_unit, status) VALUES ('CORA','s','swing','equity_delivery','LONG',1,"
                "'2033-04-01',100,95,110,5,'open')")
    assert "moves with open CORA" in correlation_block(con, "CORB", "2033-04-01")
    con.execute("DELETE FROM trades WHERE symbol='CORA'")
    con.commit()
    con.close()


def test_books_are_separate():
    from tradelab.db import connect
    from tradelab.risk import account_state
    con = connect()
    con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop,"
                " target, risk_per_unit, status, exit_time, net_pnl, session_date) VALUES ('BK','s','intraday',"
                "'equity_intraday','LONG',1,'2034-01-02T10:00',100,99,102,1,'closed','2034-01-02T11:00',-5000,"
                "'2034-01-02')")
    i, s = account_state(con, "2034-01-03", "intraday"), account_state(con, "2034-01-03", "swing")
    assert i.start == 100_000 and s.start == 2_000_000
    assert s.capital - s.start >= i.capital - i.start + 5000 - 1e-6      # the intraday loss stays in the intraday book
    con.execute("DELETE FROM trades WHERE symbol='BK'")
    con.commit()
    con.close()


def test_pattern_codes_use_no_future_data():
    import numpy as np
    import pandas as pd
    from tradelab.pattern_book import encode, words
    rng = np.random.default_rng(3)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.01, 60))
    df = pd.DataFrame({"open": c * (1 + rng.normal(0, 0.003, 60)), "close": c, "volume": rng.integers(1e5, 2e5, 60)})
    df["high"] = df[["open", "close"]].max(axis=1) * 1.004
    df["low"] = df[["open", "close"]].min(axis=1) * 0.996
    full, cut = encode(df), encode(df.iloc[:45])
    assert full.iloc[:45].equals(cut)                       # adding later days never changes earlier codes
    assert full.dropna().nunique() <= 36
    w = words(df).dropna()
    assert w.str.count("[|]").eq(2).all()


def test_intraday_book_starts_fresh_and_small():
    """Rs 1L intraday book from intraday_since: older intraday P&L is not counted; limits fit the small book."""
    from tradelab.db import connect
    from tradelab.risk import account_state, acfg
    con = connect()
    con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop,"
                " target, risk_per_unit, status, exit_time, net_pnl, session_date) VALUES ('OLDX','s','intraday',"
                "'equity_intraday','LONG',1,'2026-12-01T10:00',100,99,102,1,'closed','2026-12-01T11:00',-9000,"
                "'2026-12-01')")
    try:
        i = account_state(con, "2026-12-15", "intraday")
        assert i.start == 100_000 and i.capital == 100_000          # the old loss stays in history only
        a = acfg("intraday")
        assert a["min_position_value"] <= a["max_position_pct"] / 100 * 100_000  # a trade can actually be placed
    finally:
        con.execute("DELETE FROM trades WHERE symbol='OLDX'")
        con.commit()
