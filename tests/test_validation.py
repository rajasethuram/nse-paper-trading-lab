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


def test_walk_forward_separates_steady_edge_from_one_lucky_stretch():
    rng = np.random.default_rng(11)
    steady = rng.normal(0.3, 1, 200)
    lucky = np.concatenate([rng.normal(-0.05, 1, 160), rng.normal(2.0, 1, 40)])
    assert v.walk_forward(steady)["positive_share"] >= 0.8
    assert v.walk_forward(lucky)["positive_share"] <= 0.6
    assert "error" in v.walk_forward(np.ones(5))


def test_max_drawdown_and_monte_carlo():
    assert v.max_drawdown(np.array([1, -2, 1, -1, 3])) == -2
    assert v.max_drawdown(np.array([-1, -1])) == -2           # a fall from the start counts
    r = np.array([1.5] * 40 + [-1.0] * 40)
    mc = v.monte_carlo(r)
    assert mc["total"] == 20 and mc["actual_max_dd"] == -40
    assert mc["dd_median"] > mc["actual_max_dd"]              # this order is about the worst possible
    assert 0 <= mc["p_total_below_zero"] < 0.5


def test_decay_flags_a_fading_edge():
    rng = np.random.default_rng(2)
    fading = np.concatenate([rng.normal(0.5, 0.5, 60), rng.normal(-0.4, 0.5, 20)])
    steady = rng.normal(0.4, 0.5, 80)
    assert v.decay(fading)["flag"] == "losing"
    assert v.decay(steady)["flag"] == ""
    assert v.decay(steady[:30])["flag"] == ""                 # too short to judge
