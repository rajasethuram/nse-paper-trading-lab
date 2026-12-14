"""Setups, paper fills and a full simulated swing + intraday cycle on synthetic data."""
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from tradelab import engine, learning, paper
from tradelab.data import store
from tradelab.setups import intraday as intra
from tradelab.setups import swing


def _trading_days(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def uptrend_breakout_df(n=260, end=date(2026, 12, 4)):
    """Steady uptrend, a 5-day pause, then a high-volume breakout on the last day."""
    days = _trading_days(end, n)
    close = np.linspace(100, 200, n)
    close[-6:-1] = close[-7] - 1          # pause below the recent high
    close[-1] = close[-7] + 6             # breakout close
    vol = np.full(n, 1_000_000.0)
    vol[-1] = 3_000_000
    df = pd.DataFrame({"symbol": "TESTCO", "date": [d.isoformat() for d in days], "series": "EQ",
                       "open": close - 0.5, "high": close + 1, "low": close - 1.5, "close": close,
                       "prev_close": np.r_[close[0], close[:-1]], "volume": vol,
                       "turnover": close * vol, "trades": 1000, "isin": "X"})
    return df


def test_swing_breakout_signal():
    sigs = swing.scan_symbol("TESTCO", uptrend_breakout_df())
    names = {s.setup for s in sigs}
    assert "swing_breakout20" in names
    s = next(s for s in sigs if s.setup == "swing_breakout20")
    assert s.stop < s.ref_price < s.target
    assert s.reward_risk == pytest.approx(2.0, abs=0.05)


def test_no_signal_without_history():
    assert swing.scan_symbol("TESTCO", uptrend_breakout_df().tail(100)) == []


def _session(d: date, prices: list[tuple[float, float, float, float]], start="09:15", vol=1000):
    t0 = pd.Timestamp(f"{d} {start}")
    return pd.DataFrame([{"dt": t0 + pd.Timedelta(minutes=i), "open": o, "high": h, "low": l, "close": c,
                          "volume": vol} for i, (o, h, l, c) in enumerate(prices)])


def orb_day(d=date(2026, 12, 7)):
    # 15 minutes of range 100-102, then 5 bars drifting up, then a breakout bar closing at 103, then a run to 110
    rng = [(101, 102, 100, 101)] * 15
    drift = [(101.5, 101.9, 101.2, 101.8)] * 5
    brk = [(101.9, 102.5, 101.8, 102.3)] * 4 + [(102.4, 103.2, 102.3, 103.0)]
    run = [(103.0 + i * 0.1, 103.3 + i * 0.1, 102.9 + i * 0.1, 103.2 + i * 0.1) for i in range(120)]
    df = _session(d, rng + drift + brk + run)
    df.loc[20:24, "volume"] = 5000          # breakout 5-minute bar (09:35-09:40) on 5x volume
    return df


def test_orb15_triggers_on_close_above_range():
    sig = intra.orb15("ORBCO", orb_day())
    assert sig is not None
    assert sig.setup == "intra_orb15"
    assert sig.stop == pytest.approx(101.0)        # midpoint of 100-102
    assert sig.ref_price == pytest.approx(103.0)
    assert json.loads(json.dumps(sig.plan))["signal_bar_end"].endswith("09:40:00")


def test_orb15_no_lookahead_before_bar_completes():
    df = orb_day()
    upto = df[df["dt"] < pd.Timestamp("2026-12-07 09:39")]   # breakout bar not finished yet
    assert intra.orb15("ORBCO", upto) is None


def test_full_swing_cycle(con, monkeypatch):
    from tradelab.config import settings
    monkeypatch.setitem(settings()["swing"], "four_rules", False)    # fixed-target cycle; trail exit tested separately
    df = uptrend_breakout_df()
    store.save_daily(con, df)
    d = date(2026, 12, 4)
    made = engine.swing_scan(con, d)
    assert made >= 1
    p = con.execute("SELECT * FROM predictions WHERE setup='swing_breakout20'").fetchone()
    assert p["session_date"] == "2026-12-07"
    # next session: opens 1 above the signal close, then rallies through the target
    c0 = float(df["close"].iloc[-1])
    nxt = pd.DataFrame([{"symbol": "TESTCO", "date": "2026-12-07", "series": "EQ", "open": c0 + 1,
                         "high": c0 + 40, "low": c0 + 0.5, "close": c0 + 30, "prev_close": c0,
                         "volume": 2e6, "turnover": 4e8, "trades": 1, "isin": "X"}])
    store.save_daily(con, nxt)
    engine.swing_manage(con, date(2026, 12, 7))
    # one position per symbol: the first-ranked setup fills, any other setup on TESTCO is blocked
    blocked = con.execute("SELECT COUNT(*) FROM predictions WHERE status='blocked' "
                          "AND status_note='already holding this symbol'").fetchone()[0]
    assert blocked == con.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] - 1
    t = con.execute("SELECT * FROM trades WHERE symbol='TESTCO'").fetchone()
    assert t["status"] == "closed" and t["exit_reason"] == "target"
    assert t["entry_price"] == pytest.approx((c0 + 1) * 1.0005, abs=0.01)   # open + 0.05% slippage
    assert t["net_pnl"] < t["gross_pnl"]                                     # charges were taken
    assert 1.0 < t["r_net"] < t["r_gross"]                                   # entry above plan + charges shrink R
    # 1% risk: loss at the stop must be about Rs 10,000 or less
    assert t["qty"] * t["risk_per_unit"] <= 10_000 + 1


def test_gap_through_stop_fills_at_open(con):
    trade = {"stop": 95.0, "target": 110.0, "entry_price": 100.0, "plan": json.dumps({"max_days": 20})}
    bars = pd.DataFrame([{"date": "d1", "open": 100, "high": 101, "low": 99, "close": 100},
                         {"date": "d2", "open": 90, "high": 92, "low": 88, "close": 91}])
    ex = paper.daily_exit(trade, bars)
    assert ex["reason"] == "stop_gap" and ex["price"] == 90


def test_stop_wins_when_both_hit_in_one_bar():
    trade = {"stop": 95.0, "target": 110.0, "entry_price": 100.0, "plan": json.dumps({"max_days": 20})}
    bars = pd.DataFrame([{"date": "d1", "open": 100, "high": 111, "low": 94, "close": 100}])
    assert paper.daily_exit(trade, bars)["reason"] == "stop"


def test_full_intraday_cycle(con, monkeypatch):
    from tradelab.config import settings
    monkeypatch.setitem(settings()["guards"], "min_quality", 0)    # this test checks the fill/exit cycle only
    d = date(2026, 12, 7)
    bars = orb_day(d)
    store.save_intraday(con, "ORBCO", [{"time": int(pd.Timestamp(r.dt).timestamp()) * 1000, "open": r.open,
                                        "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                                       for r in bars.itertuples()], "test")
    engine.intraday_step(con, d, ["ORBCO"], session_complete=True)
    t = con.execute("SELECT * FROM trades WHERE setup='intra_orb15'").fetchone()
    assert t is not None
    assert t["entry_time"].startswith("2026-12-07T09:40")      # first bar after the signal bar ends
    assert t["status"] == "closed"
    assert t["exit_reason"] in ("target", "flat_by", "session_end")


def test_scorecard_disables_losing_setup(con):
    for i in range(30):
        con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, "
                    "stop, target, risk_per_unit, status, exit_time, r_net, r_gross, net_pnl) "
                    "VALUES ('X','bad_setup','swing','equity_delivery','LONG',1,'2026-01-01',100,99,102,1,"
                    "'closed','2026-01-02',-0.2,0.1,-20)")
    learning.update_statuses(con)
    assert learning.is_enabled(con, "bad_setup") is False
    assert learning.is_enabled(con, "unknown_setup") is True


def test_postmortem_flags_stop_too_tight():
    from tradelab.db import connect
    from tradelab import postmortem
    con = connect()
    for i, (o, h, l, c) in enumerate([(98, 99, 96, 97), (97, 112, 97, 111)]):   # after the stop: runs to target
        con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,"
                    "turnover,trades,isin) VALUES ('PMX',?, 'EQ',?,?,?,?,?,1,1,1,'INE0')",
                    (f"2031-01-0{i + 2}", o, h, l, c, o))
    cur = con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop,"
                      " target, risk_per_unit, session_date, exit_time, exit_price, exit_reason, net_pnl, mae, mfe,"
                      " status) VALUES ('PMX','swing_x','swing','equity_delivery','LONG',10,'2030-12-30T09:15:00',"
                      "100,95,110,5,'2030-12-30','2031-01-01T15:30:00',95,'stop',-55,-5,1,'closed')")
    postmortem.run(con)
    r = con.execute("SELECT cause, tags FROM postmortems WHERE kind='trade' AND ref_id=?", (cur.lastrowid,)).fetchone()
    assert "stop_too_tight" in r["tags"] and "wrong_direction" in r["tags"]


def test_low_quality_signal_is_recorded_but_not_traded(con):
    d = date(2026, 12, 7)
    bars = orb_day(d)
    store.save_intraday(con, "LOWQ", [{"time": int(pd.Timestamp(r.dt).timestamp()) * 1000, "open": r.open,
                                       "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                                      for r in bars.itertuples()], "test")
    engine.intraday_step(con, d, ["LOWQ"], session_complete=True)
    p = con.execute("SELECT status, status_note, plan FROM predictions WHERE symbol='LOWQ'").fetchone()
    assert p["status"] == "blocked" and "quality" in p["status_note"]      # no daily trend history -> low score
    assert con.execute("SELECT COUNT(*) FROM trades WHERE symbol='LOWQ'").fetchone()[0] == 0


def test_day_replay_never_touches_real_trades(con):
    from tradelab import day_replay
    d = date(2026, 12, 8)
    bars = orb_day(d)
    store.save_intraday(con, "RPLY", [{"time": int(pd.Timestamp(r.dt).timestamp()) * 1000, "open": r.open,
                                       "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                                      for r in bars.itertuples()], "test")
    con.commit()
    before = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    r = day_replay.run(d, db_path=con.execute("PRAGMA database_list").fetchone()[2])
    assert "error" not in r and any(e["symbol"] == "RPLY" for e in r["events"])
    assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == before


def test_swing_trail_exit_lets_winner_run():
    from tradelab.paper import _trail_exit
    bars = pd.DataFrame({"date": [f"d{i}" for i in range(8)],
                         "open":  [100, 101, 104, 108, 112, 115, 113, 109],
                         "high":  [101, 104, 108, 112, 116, 117, 114, 110],
                         "low":   [ 99, 100, 103, 107, 111, 113, 109, 104],
                         "close": [100, 103, 107, 111, 115, 114, 110, 105]})
    ex = _trail_exit(100, 96, 2.0, bars, 40)
    assert ex["reason"].startswith("trail_stop") and ex["price"] > 104      # past the old 2R target of 108


def test_mistake_book_learns_and_blocks():
    from tradelab import mistake_book as mb
    bad = {"setup": "intra_orb15", "time": "09:40", "gap": 0.1, "nifty_move": -0.5, "stock_move": -0.8,
           "vol_pace": 1.0, "stop_pct": 0.8, "move_pct": 1.5}
    good = {**bad, "nifty_move": 0.6, "stock_move": 0.9}
    rows = [{**bad, "date": "2026-11-01", "fixed": -500.0} for _ in range(18)] + \
           [{**bad, "date": "2026-11-01", "fixed": 300.0} for _ in range(2)] + \
           [{**good, "date": "2026-11-01", "fixed": 400.0 if i % 2 else -300.0} for i in range(30)]
    book = mb.learn(rows)
    assert mb.matches(bad, book) and not mb.matches(good, book)


def test_recheck_drops_switched_off_swing_buys(con):
    from tradelab import engine
    con.execute("INSERT INTO predictions(created_at, session_date, symbol, style, setup, direction, product, "
                "trigger_type, trigger_price, stop, target, valid_until, score, reasons, plan, status) VALUES "
                "('2026-12-11T19:00', '2026-12-14', 'ABC', 'swing', 'swing_bb_squeeze', 'long', 'CNC', 'open', "
                "100, 95, 115, '2026-12-14', 1, '[]', '{}', 'pending')")
    r = engine.recheck_pending_swing(con, date(2026, 12, 14))
    assert r["dropped"] == 1
    assert con.execute("SELECT status FROM predictions WHERE symbol='ABC'").fetchone()[0] == "blocked"
