"""Smart predictor: honest split, pass rule, switch-off, and no look-ahead in the swing features."""
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd

from tradelab import smart
from tradelab.config import path


def _rows(n=1200, signal=True, seed=3):
    rng = np.random.default_rng(seed)
    d0 = date(2024, 1, 1)
    out = []
    for k in range(n):
        x = rng.normal(size=4)
        good = x[0] > 0.3 if signal else rng.random() < 0.4
        pnl = (900 if good else -600) * (1 + 0.1 * rng.random())
        out.append({"date": (d0 + timedelta(days=k // 3)).isoformat(), "feat": list(x), "pnl": pnl})
    return out


def test_passes_when_a_clue_is_real_and_saves_model():
    out = smart.train_and_test(_rows(), ["a", "b", "c", "d"], "unit")
    assert out["passes"] and out["kept"]["pf"] > out["all"]["pf"]
    assert out["top_features"][0]["feature"] == "a"
    assert (path("db").parent / "smart_unit.pkl").exists()
    p, th = smart.probability("unit", [2.0, 0, 0, 0])
    assert p > th


def test_noise_fails_and_switches_old_model_off():
    smart.train_and_test(_rows(), ["a", "b", "c", "d"], "unit2")
    assert (path("db").parent / "smart_unit2.pkl").exists()
    out = smart.train_and_test(_rows(signal=False, seed=4), ["a", "b", "c", "d"], "unit2")
    assert not out["passes"]
    assert not (path("db").parent / "smart_unit2.pkl").exists()
    assert smart.probability("unit2", [0, 0, 0, 0]) is None


def test_split_is_chronological():
    out = smart.train_and_test(_rows(), ["a", "b", "c", "d"], "unit3")
    assert out["train_trades"] + out["test_trades"] == 1200
    assert out["train_trades"] > out["test_trades"]


def test_swing_features_ignore_the_future(con):
    n = 300
    days = pd.bdate_range("2025-01-01", periods=n)
    c = 100 + np.cumsum(np.random.default_rng(1).normal(0, 1, n))
    g = pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "open": c, "high": c + 1, "low": c - 1, "close": c,
                      "volume": 1e6})
    con.executemany("INSERT INTO index_bars(name,date,open,high,low,close,prev_close) VALUES (?,?,?,?,?,?,?)",
                    [("Nifty 50", d, v, v, v, v, v) for d, v in zip(g["date"], c)])
    ctx = smart.Context(con)
    sig = SimpleNamespace(symbol="X", setup="swing_rsi2_dip", stop=float(c[249]) - 3, target=float(c[249]) + 6)
    a = smart.swing_features(smart.prep(g), 249, sig, ctx)
    g2 = g.copy()
    g2.loc[250:, ["open", "high", "low", "close"]] *= 3          # change only the future
    b = smart.swing_features(smart.prep(g2), 249, sig, ctx)
    assert len(a) == len(smart.SWING_NAMES)
    assert np.allclose(a, b, equal_nan=True)
