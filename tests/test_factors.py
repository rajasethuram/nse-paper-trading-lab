import numpy as np
import pandas as pd

from tradelab import factors


def _panel(drift_sd: float, seed: int = 1, n_sym: int = 60, n_days: int = 520):
    """Stocks with persistent drifts: past winners keep winning, so momentum must show a positive IC."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n_days).strftime("%Y-%m-%d")
    syms = [f"S{i}" for i in range(n_sym)]
    mu = rng.normal(0, drift_sd, n_sym)
    ret = pd.DataFrame(rng.normal(mu, 0.01, (n_days, n_sym)), index=dates, columns=syms)
    cls = 100 * (1 + ret).cumprod()
    opn = cls.shift(1).fillna(100)                                  # open = previous close (no gaps)
    turn = pd.DataFrame(rng.uniform(1e7, 2e7, (n_days, n_sym)), index=dates, columns=syms)
    return ret, opn, cls, turn


def test_planted_momentum_is_found_and_noise_is_not_promoted():
    ret, opn, cls, turn = _panel(drift_sd=0.002)
    res = factors.study(ret, opn, cls, turn, universe=60)
    rows = {r["factor"]: r for r in res["factors"]}
    assert res["weeks"] > 30
    assert rows["mom_12_1"]["ic_t"] > 3 and rows["mom_12_1"]["mean_ic"] > 0.1
    assert rows["near_52w_high"]["mean_ic"] > 0

    ret, opn, cls, turn = _panel(drift_sd=0.0, seed=4)
    res = factors.study(ret, opn, cls, turn, universe=60)
    assert all(r["verdict"] != "candidate: paper-test it" for r in res["factors"])


def test_short_history_is_refused():
    ret, opn, cls, turn = _panel(drift_sd=0.001, n_days=200)
    assert "error" in factors.study(ret, opn, cls, turn)
