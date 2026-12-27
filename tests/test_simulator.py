"""The break-it simulator on a small made-up market: system faults must not change the money, crashes must show."""
import numpy as np
import pandas as pd
import pytest

from tradelab import momentum_book as mb, simulator as sim
from tradelab.db import connect


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    f = str(tmp_path_factory.mktemp("sim") / "m.sqlite")
    con, rng = connect(f), np.random.default_rng(2)
    days = [d.date().isoformat() for d in pd.bdate_range("2024-01-01", periods=350)]
    for i in range(24):
        c = 100 * np.cumprod(1 + rng.normal(0.0002 * i / 6, 0.012, 350))
        p = np.r_[c[0], c[:-1]]
        k = np.where(np.arange(350) >= 310, 0.5, 1.0) if i > 18 else np.ones(350)        # strong names split at session 310
        con.executemany("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover, trades, isin)"
                        " VALUES (?,?,'EQ',?,?,?,?,?,1000,?,10,?)",
                        [(f"S{i:02d}", d, p[j] * k[j], c[j] * k[j], c[j] * k[j], c[j] * k[j], p[j] * k[j], 1e8 + i, f"INE{i}") for j, d in enumerate(days)])
        if i > 18:
            con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES (?,?,0.5)", (f"S{i:02d}", days[310]))
    con.executemany("INSERT INTO index_bars(name, date, close) VALUES ('Nifty 50',?,100)", [(d,) for d in days])
    con.commit()
    con.close()
    return f, days[285]


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(mb, "cfg", lambda: {"enabled": True, "capital": 1000000, "top": 5, "universe": 24, "halves": 2, "cycle": 21,
                                            "offset": 10, "stop_pct": 25, "calm_capital": 1000000, "calm_keep": 0.67})


@pytest.mark.parametrize("how", ["evening job runs twice", "wrong price printed for a day", "split announced 2 days late",
                                 "phone dead on split days", "restart in the middle of saving"])
def test_system_faults_do_not_change_the_money(src, how):
    clean, broken = sim.replay(*src, "clean", sessions=60), sim.replay(*src, how, sessions=60)
    assert not broken["n_problems"] and abs(broken["pct"] - clean["pct"]) < 1
    if "split" in how or "price" in how:
        assert broken["hit"]                                          # the fault really happened


def test_a_crash_shows_up_as_a_loss(src):
    clean, crash = sim.replay(*src, "clean", sessions=60), sim.replay(*src, "three limit-down days", sessions=60)
    assert crash["pct"] < clean["pct"] - 10 and crash["fall"] < -15 and not crash["n_problems"]
