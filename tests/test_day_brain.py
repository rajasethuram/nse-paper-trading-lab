"""The day-trade brain: uses only earlier prices, sells at the opening price, respects the limits, and is recorded once."""
import json
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from tradelab import day_brain as b, engine, news
from tradelab.data import store
from tradelab.db import kv_get
from tradelab.market import previous_trading_day

D = date(2026, 12, 28)


def _prices(con, names=12, sessions=275, end=D):
    rng, d, days = np.random.default_rng(3), previous_trading_day(end), []
    for _ in range(sessions):
        days.append(d.isoformat())
        d = previous_trading_day(d)
    for j in range(names):
        c = 100.0 + j
        for x in reversed(days):
            pc, o = c, c * (1 + rng.normal(0, .005))
            c = o * (1 + rng.normal(0, .015))
            con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,turnover,isin) "
                        "VALUES (?,?,'EQ',?,?,?,?,?,?,?,'INE1')",
                        (f"S{j}", x, o, max(o, c) * 1.004, min(o, c) * .996, c, pc, 1e6, 1e9 * (1 + rng.random())))


@pytest.fixture()
def small(monkeypatch):
    names = ["alpha101.alpha_012", "gtja191.alpha_022", "qlib158.beta60", "academic.high52w"]
    w = {"anchor": {"date": "2026-12-24", "level": {}}, "columns": [], "weights": {n: 0.01 * (i + 1) for i, n in enumerate(names)}}
    monkeypatch.setattr(b, "weights", lambda: w)
    return w


def test_weights_match_the_formulas_in_the_repo():
    w = b.weights()
    assert sorted(w["weights"]) == b.formula_names() and len(w["weights"]) == 452
    assert w["anchor"]["date"] >= "2026-12-24"


def test_picks_use_only_earlier_prices(con, small):
    _prices(con)
    first = b.pick(con, D)
    assert first["prices_to"] == "2026-12-24" and len(first["picks"]) == b.NAMES + b.SPARES
    con.execute("DELETE FROM kv")
    con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,turnover,isin) "
                "SELECT symbol,'2026-12-28','EQ',50,900,1,800,close,1e12,isin FROM daily_bars WHERE date='2026-12-24'")
    assert b.pick(con, D)["picks"] == first["picks"]


def test_no_picks_on_stale_or_short_history(con, small):
    _prices(con, end=date(2026, 12, 24))
    assert "newest prices" in b.pick(con, D)["error"]
    con.execute("DELETE FROM daily_bars")
    _prices(con, sessions=100)
    assert "sessions" in b.pick(con, D)["error"]


def _open(con, monkeypatch, pre, at="09:09", picks=8):
    monkeypatch.setattr(store, "fo_underlyings", lambda c: set())
    monkeypatch.setattr("tradelab.risk.sector_room", lambda *a, **k: (None, float("inf")))
    monkeypatch.setattr("tradelab.risk._mood", lambda *a: {"exposure_ceiling": 0.3, "mood": "weak"})
    monkeypatch.setattr("tradelab.guards.correlation_block", lambda *a: None)
    monkeypatch.setattr(news, "preopen", lambda key="FO": pre)
    monkeypatch.setattr(engine, "now", lambda: datetime.fromisoformat(f"{D}T{at}:00"))
    return engine._brain_open(con, D, {"picks": [[f"S{i}", 1.0 - i / 10] for i in range(picks)]})


PRE = {f"S{i}": {"iep": 100.0 + i, "gap_pct": 0.5} for i in range(8)}


def test_sells_four_at_the_opening_price(con, monkeypatch):
    assert _open(con, monkeypatch, PRE) and _open(con, monkeypatch, PRE)          # asked twice: one set of orders
    t = con.execute("SELECT * FROM trades ORDER BY id").fetchall()
    assert [x["symbol"] for x in t] == ["S0", "S1", "S2", "S3"]                   # a weak market does not stop short sales
    assert all(x["direction"] == "SHORT" and x["entry_time"].endswith("09:15:00") for x in t)
    assert abs(t[0]["entry_price"] - 100) < 0.05 and abs(t[0]["stop"] - 103) < 0.11
    assert 90_000 < sum(x["qty"] * x["entry_price"] for x in t) <= 95_100          # nothing borrowed


def test_waits_for_the_price_and_skips_splits(con, monkeypatch):
    assert not _open(con, monkeypatch, {})                                        # not published yet: ask again
    pre = {**PRE, "S0": {"iep": 50.0, "gap_pct": -50.0}}
    assert _open(con, monkeypatch, pre)
    assert [r[0] for r in con.execute("SELECT symbol FROM trades ORDER BY id")] == ["S1", "S2", "S3", "S4"]


def test_too_late_means_no_trade(con, monkeypatch):
    assert _open(con, monkeypatch, PRE, at="10:30")
    assert not con.execute("SELECT 1 FROM trades").fetchone()


@pytest.mark.parametrize("drift, reason, low, high", [(-1 / 150, "flat_by", 250, 700), (1 / 50, "stop", -850, -550)])
def test_day_ends_flat_with_the_stop_respected(con, monkeypatch, drift, reason, low, high):
    _open(con, monkeypatch, PRE)
    t0 = int(pd.Timestamp(f"{D} 09:15").timestamp())
    for s in range(4):
        for i in range(375):
            p = (100 + s) * (1 + drift * i / 100)
            con.execute("INSERT INTO intraday_bars VALUES (?,?,?,?,?,?,1000,'t')", (f"S{s}", t0 + 60 * i, p, p, p, p))
    engine.intraday_step(con, D, [f"S{s}" for s in range(4)], session_complete=True)
    engine._brain_fill_check(con, D)
    t = con.execute("SELECT * FROM trades").fetchall()
    assert all(x["status"] == "closed" and x["exit_reason"].startswith(reason) for x in t)
    assert low < t[0]["net_pnl"] < high
    assert len(json.loads(kv_get(con, f"brain_fills:{D}"))) == 4


def test_research_outcome_counts_stops_and_locked_stocks():
    from tradelab.research_brain import outcome
    ix = ["2026-01-01", "2026-01-02", "2026-01-05"]
    f = lambda *x: pd.DataFrame({"A": x}, index=ix, dtype=float)  # noqa: E731
    r = outcome({"open": f(100, 100, 100), "high": f(101, 104, 110), "low": f(94, 95, 100), "close": f(95, 96, 110)})["ret"][:, 0]
    assert abs(r[0] - .05) < 1e-9 and abs(r[1] + .031) < 1e-9
    r = outcome({"open": f(100, 102, 112), "high": f(100, 110, 112), "low": f(100, 102, 112), "close": f(100, 110, 112)})["ret"][:, 0]
    assert r[1] < -.10                                                            # locked at the upper limit: paid for the next open


@pytest.mark.parametrize("sessions, calls", [(60, 1), (281, 0)])
def test_morning_job_fetches_missing_history(monkeypatch, sessions, calls):
    days, d = [], previous_trading_day(D)
    for _ in range(sessions):
        days.append(d.isoformat())
        d = previous_trading_day(d)
    done = []
    monkeypatch.setattr(store, "daily_dates", lambda c: sorted(days))
    monkeypatch.setattr(engine, "backfill", lambda n, fo: done.append(n))
    monkeypatch.setattr(engine, "_brain_picks", lambda c, d, refresh: {"picks": [1], "again": refresh})
    monkeypatch.setattr("tradelab.day_facts.prepare", lambda c, ds, d: {})
    assert engine.brain_prepare(D) == {"picks": [1], "again": True} and done == [b.WINDOW] * calls


def test_next_day_calls_are_separate_from_the_trades(con, small):
    _prices(con, names=25)
    before = b.pick(con, D)
    con.execute("DELETE FROM kv")
    small["next_day"] = {n: 1.0 for n in small["weights"]}
    after = b.pick(con, D)
    assert after["picks"] == before["picks"] and "calls" not in before
    assert len(after["calls"]["up"]) == len(after["calls"]["down"]) == b.CALLS and not set(after["calls"]["up"]) & set(after["calls"]["down"])


def test_at_most_two_stocks_that_can_lock():
    ranked = ["X1", "X2", "F1", "X3", "X4", "F2", "F3", "F4"]
    assert b.safest(ranked, {"F1", "F2", "F3", "F4"}, 4) == ["X1", "X2", "F1", "F2"]
    assert b.safest(ranked, set(), 4) == ranked[:4]                                  # no futures file: nothing is left out
    from tradelab.research_brain import trades
    score, fo = np.array([[8., 7, 6, 5, 4, 3, 2, 1]] * 2), np.array([[s[0] == "F" for s in ranked]] * 2)
    out = {"open": np.ones((2, 8)), "gap": np.zeros((2, 8))}
    assert [s for s, x in zip(ranked, trades(score, out, np.ones((2, 8)), fo=fo)[0]) if x] == ["X1", "X2", "F1", "F2"]
    assert trades(score, out, np.ones((2, 8)))[0].tolist() == [True] * 4 + [False] * 4


def test_strong_days_are_told_from_weak_ones():
    from tradelab.research_brain import strength
    n = 400
    power = np.where(np.arange(n) % 5 < 2, 0.5, 1.5)                                  # 40% weak days, which lose
    score, picked, yr = np.tile(power[:, None], (1, 4)), np.ones((n, 4), bool), np.where(np.arange(n) < 100, 2021, 2022)
    r = strength(score, picked, np.where(power > 1, 100.0, -50.0), yr)
    assert r["strong"] == {"days": 180, "avg_day": 100, "won_pct": 100} and r["weak"] == {"days": 120, "avg_day": -50, "won_pct": 0}


def test_trees_fit_the_inputs_and_every_branch_ends():
    from tradelab import day_facts as f
    t, n = b.trees(), len(b.formula_names()) + len(f.NAMES) + 1
    assert list(t["names"]) == [*b.formula_names(), *("fact:" + k for k in f.NAMES), "has futures"]
    assert set(t["target"]) == {0, 1} and t["input"].max() < n and t["left"].max() < len(t["input"]) and (t["scale"] > 0).all()
    x = np.random.default_rng(1).random((5, n)).astype("float32") - .5
    for target in (0, 1):
        score, moved = b.climb(t, x, target)
        assert np.ptp(score) > 0 and np.allclose(moved.sum(1), score, atol=1e-6)                   # the reasons add up to the score


def test_climbing_the_trees_gives_the_same_as_scikit_learn():
    pytest.importorskip("sklearn")
    from threadpoolctl import threadpool_limits

    from tradelab import research_brain as r
    rng = np.random.default_rng(0)
    x = (rng.integers(0, 40, (8000, 6)) / 40 - .5).astype("float32")                               # many equal values, like ranks
    y, z = x[:, 0] * x[:, 1] + .1 * rng.normal(size=8000), x[:, 2] + .1 * rng.normal(size=8000)
    y[:50] = np.nan
    with threadpool_limits(1):
        models = [r.grow(x, y, (1, 2)), r.grow(x, z, (1,))]
    t = r.as_arrays(models, list("abcdef"), [1.0, 1.0])
    for i, group in enumerate(models):
        want = np.mean([h.predict(x[:200]) - h._baseline_prediction.item() for h in group], 0)
        assert np.allclose(b.climb(t, x[:200], i)[0], want, atol=1e-6)
