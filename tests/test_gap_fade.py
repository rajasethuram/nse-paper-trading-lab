"""The trial day-trade rule, end to end on made-up prices, and the study's own arithmetic."""
from datetime import date

import pandas as pd

from tradelab import engine, research_day as rd
from tradelab.data import store
from tradelab.setups import gap_fade as gf

D, PREV = date(2026, 12, 28), "2026-12-24"


def _setup(con, gaps: dict, minutes: int = 3, path=lambda i: 0.0):
    for s, g in gaps.items():
        con.execute("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, turnover, isin) "
                    "VALUES (?,?, 'EQ', 100, 101, 99, 100, 100, 1e9, ?)", (s, PREV, "INF1" if s == "GOLD" else "INE1"))
        _bars(con, s, 100 * (1 + g / 100), range(minutes), path)


def _bars(con, s, o, mins, path=lambda i: 0.0):
    t0 = int(pd.Timestamp("2026-12-28 09:15").timestamp())
    for i in mins:
        p = o * (1 + path(i) / 100)
        con.execute("INSERT OR REPLACE INTO intraday_bars VALUES (?,?,?,?,?,?,1000,'t')", (s, t0 + 60 * i, p, p, p, p))


def test_picks_the_biggest_jumps_and_no_funds(con):
    _setup(con, {"A": 5, "B": 4, "C": 3, "E": 2, "F": 1.5, "LOW": 0.5, "SPLIT": 40, "GOLD": 6})
    pre = {s: {"gap_pct": g} for s, g in {"A": 5, "B": 4, "C": 3, "E": 2, "F": 1.5, "LOW": 0.5, "SPLIT": 40, "GOLD": 6}.items()}
    names = gf.candidates(con, D, pre)
    assert names == ["A", "B", "C", "E", "F"]
    sig = gf.choose(con, D, {n: engine._bars_df(con, n, D) for n in names})
    assert [s.symbol for s in sig] == ["A", "B", "C", "E"] and all(s.direction == "SHORT" for s in sig)
    assert abs(sig[0].stop - 105 * 1.03) < 0.1


def test_no_trade_when_started_late(con):
    _setup(con, {"A": 5}, minutes=60)
    assert gf.choose(con, D, {"A": engine._bars_df(con, "A", D)}) == []


def _run(con, monkeypatch, path):
    monkeypatch.setattr(store, "fo_underlyings", lambda c: set())
    monkeypatch.setattr("tradelab.risk.sector_room", lambda *a, **k: (None, float("inf")))
    monkeypatch.setattr("tradelab.risk._mood", lambda *a: {})
    _setup(con, {"A": 5}, 2, path)
    engine._gap_fade(con, D, ["A"])
    engine._gap_fade(con, D, ["A"])                                        # asked again a minute later: no double order
    engine.intraday_step(con, D, ["A"], session_complete=False)
    t = con.execute("SELECT * FROM trades").fetchall()
    assert len(t) == 1 and t[0]["entry_time"].endswith("09:16:00") and t[0]["direction"] == "SHORT"
    assert 24000 <= t[0]["qty"] * t[0]["entry_price"] <= 25100              # a quarter of Rs 1 lakh, nothing borrowed
    _bars(con, "A", 105, range(2, 375), path)
    engine.intraday_step(con, D, ["A"], session_complete=True)
    return con.execute("SELECT * FROM trades").fetchone()


def test_wins_when_the_stock_slips_back(con, monkeypatch):
    t = _run(con, monkeypatch, lambda i: -i / 150)
    assert t["status"] == "closed" and t["exit_reason"] == "flat_by" and t["net_pnl"] > 300


def test_stop_loss_limits_the_loss(con, monkeypatch):
    t = _run(con, monkeypatch, lambda i: i / 50)
    assert t["exit_reason"].startswith("stop") and -850 < t["net_pnl"] < -700


def _frames(rows):
    ix = [f"2026-01-{i + 1:02d}" for i in range(len(rows))]
    return {k: pd.DataFrame({"A": [r[j] for r in rows]}, index=ix, dtype=float)
            for j, k in enumerate(("open", "high", "low", "close", "prev_close", "turnover"))}


def test_study_arithmetic():
    f = _frames([(100, 104, 90, 95, 98, 1), (100, 101, 99, 98, 95, 1)])
    r = rd.trade_returns("gap_up_short", None, f)["A"]
    assert abs(r.iloc[0] - 0.05) < 1e-9 and abs(r.iloc[1] - 0.02) < 1e-9
    assert rd.trade_returns("gap_up_short", 3.0, f)["A"].iloc[0] == -0.03     # touched the stop: counted as a loss
    assert 0.0008 < rd.cost_pct(25000) < 0.002
