import numpy as np
import pandas as pd

from tradelab import validation as v


def test_psr_and_dsr_separate_edge_from_noise():
    rng = np.random.default_rng(3)
    edge = rng.normal(0.15, 1, 500)
    noise = rng.normal(0.0, 1, 500)
    assert v.psr(edge) > 0.99 and v.psr(noise) < 0.95
    d = v.dsr(edge, n_trials=20)
    assert d["sr0"] > 0 and d["dsr"] <= d["psr0"]


def test_pbo_high_for_pure_noise_low_for_one_real_edge():
    rng = np.random.default_rng(5)
    noise = pd.DataFrame(rng.normal(0, 1, (640, 10)))
    assert v.pbo(noise)["pbo"] > 0.3
    good = noise.copy()
    good[0] = rng.normal(0.4, 1, 640)
    assert v.pbo(good)["pbo"] < 0.1


def test_var_cvar_and_kelly():
    r = np.linspace(-0.05, 0.05, 101)
    out = v.var_cvar(r)
    assert out["cvar"] <= out["var"] < 0
    assert v.kelly(0.55, 2.0, 1.0)["kelly"] == 0.325
    assert v.kelly(0.3, 1.0, 1.0)["half_kelly"] == 0
