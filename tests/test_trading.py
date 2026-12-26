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


def test_scorecard_flags_a_setup_whose_edge_is_fading(con):
    rs = [0.8] * 40 + [-0.5] * 20                                  # good for 40 trades, then losing
    for i, r in enumerate(rs):
        con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, "
                    "stop, target, risk_per_unit, status, exit_time, r_net, r_gross, net_pnl) "
                    "VALUES ('X','fading','swing','equity_delivery','LONG',1,?,100,99,102,1,'closed',?,?,?,?)",
                    (f"2026-01-01T{i:04d}", f"2026-01-02T{i:04d}", r, r + 0.1, r * 100))
    row = learning.setup_stats(con).set_index("setup").loc["fading"]
    assert row["decay"] == "losing" and row["recent_r"] == -0.5
    assert -10 < row["mc_dd95_r"] < 0      # random orders scatter the 20 losers; the real run (-10R) was worse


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


# ------------------------------------------------------------------ intraday shorts (14 Dec 2026 mix)

def test_short_exit_stop_above_target_below():
    tr = {"direction": "SHORT", "stop": 102.0, "target": 96.0, "entry_price": 100.0,
          "entry_time": "2026-12-07T09:40:00"}
    fb = pd.Timestamp("2026-12-07 15:10")
    down = _session(date(2026, 12, 7), [(100, 100.2, 99.5, 99.6)] + [(99.5, 99.6, 95.5, 95.8)], start="09:40")
    ex = paper.intraday_exit(tr, down, fb, True)
    assert ex["reason"] == "target" and ex["price"] == 96.0 and ex["mfe"] > 0
    up = _session(date(2026, 12, 7), [(100, 100.2, 99.5, 99.6), (99.8, 102.5, 99.7, 102.2)], start="09:40")
    ex = paper.intraday_exit(tr, up, fb, True)
    assert ex["reason"] == "stop" and ex["price"] == 102.0 and ex["mae"] < 0
    both = _session(date(2026, 12, 7), [(100, 100.2, 99.5, 99.6), (99.8, 103, 95, 99)], start="09:40")
    assert paper.intraday_exit(tr, both, fb, True)["reason"] == "stop"     # stop wins inside one bar


def test_short_signal_is_mirror_of_long(monkeypatch):
    from tradelab.setups.base import Signal
    bars = _session(date(2026, 12, 7), [(100, 100.5, 99.5, 100)] * 30)     # open 100 -> mirror constant 200
    long_m = Signal("X", "intraday", "intra_vwap_pb", "LONG", "equity_intraday", "next_bar_open",
                    stop=98.0, target=104.0, ref_price=100.0,
                    plan={"exit": "intraday", "signal_bar_end": "2026-12-07T10:00:00"})
    monkeypatch.setattr(intra, "vwap_pullback", lambda *a, **k: long_m)
    s = intra.vwap_rejection_short("X", bars, bars)
    assert s.direction == "SHORT" and s.setup == "short_vwap_pb"
    assert s.ref_price == 100.0 and s.stop == 102.0 and s.target == 96.0


def _falling_short_day(con, d, monkeypatch, end="10:00:00"):
    from tradelab.config import settings
    from tradelab.setups.base import Signal
    monkeypatch.setitem(settings()["intraday"], "shorts_enabled", True)
    monkeypatch.setitem(settings()["intraday"], "entry_until", "11:30")
    monkeypatch.setitem(settings()["mistakes"], "enabled", False)
    stock = [(100 - i * 0.05, 100.1 - i * 0.05, 99.9 - i * 0.05, 100 - i * 0.05 - 0.04) for i in range(200)]
    nifty = [(20000 - i * 0.5, 20001 - i * 0.5, 19999 - i * 0.5, 20000 - i * 0.5 - 0.4) for i in range(200)]
    for sym, px in (("SHORTCO", stock), ("NIFTY 50", nifty)):
        b = _session(d, px)
        store.save_intraday(con, sym, [{"time": int(pd.Timestamp(r.dt).timestamp()) * 1000, "open": r.open,
                                        "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                                       for r in b.itertuples()], "test")
    sig = Signal("SHORTCO", "intraday", "short_vwap_pb", "SHORT", "equity_intraday", "next_bar_open",
                 stop=98.5, target=95.5, ref_price=97.75,
                 plan={"exit": "intraday", "signal_bar_end": f"{d}T{end}"})
    monkeypatch.setattr(intra, "vwap_rejection_short", lambda *a, **k: Signal(**{**sig.__dict__, "plan": dict(sig.plan)}))


def test_full_intraday_short_cycle(con, monkeypatch):
    d = date(2026, 12, 7)
    _falling_short_day(con, d, monkeypatch)
    engine.intraday_step(con, d, ["SHORTCO"], session_complete=True)
    t = con.execute("SELECT * FROM trades WHERE setup='short_vwap_pb'").fetchone()
    assert t is not None, [dict(r) for r in con.execute("SELECT status, status_note FROM predictions")]
    assert t["direction"] == "SHORT" and t["status"] == "closed"
    assert t["exit_reason"] == "target" and t["net_pnl"] > 0                # price fell to the target


def test_no_new_intraday_entries_after_cutoff(con, monkeypatch):
    d = date(2026, 12, 7)
    _falling_short_day(con, d, monkeypatch, end="11:45:00")
    engine.intraday_step(con, d, ["SHORTCO"], session_complete=True)
    p = con.execute("SELECT status, status_note FROM predictions WHERE setup='short_vwap_pb'").fetchone()
    assert p["status"] == "blocked" and "after 11:30" in p["status_note"]
    assert con.execute("SELECT COUNT(*) FROM trades").fetchone()[0] == 0


def test_mistake_book_keeps_long_and_short_apart():
    from tradelab import mistake_book as mb
    bad = {"setup": "intra_orb15", "time": "09:40", "gap": 0.1, "nifty_move": -0.5, "stock_move": -0.8,
           "vol_pace": 1.0, "stop_pct": 0.8, "move_pct": 1.5}
    rows = [{**bad, "date": "2026-11-01", "fixed": -500.0} for _ in range(20)]
    book = mb.learn(rows)
    assert mb.matches(bad, book)
    short = {**bad, "setup": "short_vwap_pb", "side": "short"}
    assert not mb.matches(short, book)                  # a losing BUY pattern must not block a short


def _save_bars(con, sym, bars):
    store.save_intraday(con, sym, [{"time": int(pd.Timestamp(r.dt).timestamp()) * 1000, "open": r.open,
                                    "high": r.high, "low": r.low, "close": r.close, "volume": r.volume}
                                   for r in bars.itertuples()], "test")


def test_day_trade_left_open_by_a_crash_is_closed_next_day(con, monkeypatch):
    """15 Dec bug: the runner died mid-session, 4 day trades stayed open for days and blocked all new entries."""
    from tradelab.config import settings
    monkeypatch.setitem(settings()["guards"], "min_quality", 0)
    d = date(2026, 12, 7)
    full = orb_day(d)
    _save_bars(con, "ORBCO", full.iloc[:45])                        # runner dies at 10:00, trade open
    engine.intraday_step(con, d, ["ORBCO"], session_complete=False)
    t = con.execute("SELECT * FROM trades WHERE setup='intra_orb15'").fetchone()
    assert t is not None and t["status"] == "open"
    _save_bars(con, "ORBCO", full)                                  # the day's bars arrive later
    assert engine.close_stale_intraday(con, d) == 0                # same day: not stale yet
    assert engine.close_stale_intraday(con, d + timedelta(days=1)) == 1
    t = con.execute("SELECT * FROM trades WHERE id=?", (t["id"],)).fetchone()
    assert t["status"] == "closed"
    assert t["exit_time"].startswith("2026-12-07")                  # closed on its own day's prices
    assert "stale_close" in json.loads(t["flags"])
    assert engine.close_stale_intraday(con, d + timedelta(days=1)) == 0


def test_stale_day_trade_without_minute_bars_uses_daily_close(con, monkeypatch):
    from tradelab.config import settings
    monkeypatch.setitem(settings()["guards"], "min_quality", 0)
    d = date(2026, 12, 7)
    _save_bars(con, "ORBCO", orb_day(d).iloc[:45])
    engine.intraday_step(con, d, ["ORBCO"], session_complete=False)
    t = con.execute("SELECT * FROM trades WHERE setup='intra_orb15'").fetchone()
    monkeypatch.setattr(engine, "_bars_df", lambda *a, **k: pd.DataFrame())
    con.execute("INSERT INTO daily_bars(symbol, series, date, open, high, low, close, volume) "
                "VALUES ('ORBCO','EQ','2026-12-07',101,110,100,108.5,1)")
    assert engine.close_stale_intraday(con, d + timedelta(days=1)) == 1
    t = con.execute("SELECT * FROM trades WHERE id=?", (t["id"],)).fetchone()
    assert t["status"] == "closed" and "daily_close" in json.loads(t["flags"])
    assert abs(t["exit_price"] - 108.5) < 0.2                       # daily close, less exit slippage
