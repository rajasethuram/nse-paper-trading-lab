"""Next-day model: no look-ahead, split adjustment, calls and scoring."""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from tradelab import model
from tradelab.data import store
from tradelab.market import next_trading_day, previous_trading_day


def _sessions(n, end=date(2026, 12, 4)):
    out, d = [], end
    while len(out) < n:
        out.append(d)
        d = previous_trading_day(d)
    return out[::-1]


def _seed(con, n_days=320, n_sym=40, split_sym="S0", split_day=200):
    rng = np.random.default_rng(1)
    days = _sessions(n_days)
    rows = []
    for i in range(n_sym):
        px = 200.0 + i
        for k, d in enumerate(days):
            prev = px
            px = px * (1 + rng.normal(0.0005, 0.015))
            prev_adj = prev
            if f"S{i}" == split_sym and k == split_day:     # 1:1 bonus: price halves, NSE prev_close adjusted
                px, prev_adj = px / 2, prev / 2
            rows.append({"symbol": f"S{i}", "series": "EQ", "date": d.isoformat(), "open": prev_adj,
                         "high": max(px, prev_adj) * 1.01, "low": min(px, prev_adj) * 0.99, "close": px,
                         "prev_close": prev_adj, "volume": 1_000_000, "turnover": 5e8, "trades": 1000,
                         "isin": f"IN{i}"})
            if f"S{i}" == split_sym and k == split_day:
                px = px
    store.save_daily(con, pd.DataFrame(rows))
    idx = []
    nx = 25000.0
    for d in days:
        p = nx
        nx *= 1 + rng.normal(0, 0.008)
        idx += [{"name": "Nifty 50", "date": d.isoformat(), "open": p, "high": nx, "low": p, "close": nx,
                 "prev_close": p},
                {"name": "India VIX", "date": d.isoformat(), "open": 14, "high": 15, "low": 13, "close": 14,
                 "prev_close": 14}]
    store.save_index(con, pd.DataFrame(idx))
    con.commit()
    return days


def test_features_have_no_lookahead_and_split_is_adjusted(con):
    days = _seed(con)
    df = model.build_features(con)
    s0 = df[df.symbol == "S0"].reset_index(drop=True)
    # the bonus day is not a -50% return
    assert s0["r1"].abs().max() < 0.2
    # changing the future must not change today's features
    cut = days[250].isoformat()
    before = s0[s0.date == cut][model.FEATURES].to_numpy()
    con.execute("UPDATE daily_bars SET close=close*3, high=high*3 WHERE symbol='S0' AND date>?", (cut,))
    df2 = model.build_features(con)
    after = df2[(df2.symbol == "S0") & (df2.date == cut)][model.FEATURES].to_numpy()
    # adjusted series are re-anchored to the latest close, so compare scale-free features only
    cols = [model.FEATURES.index(c) for c in ("r1", "r5", "r20", "d_sma20", "d_sma50", "rsi14", "gap", "clv")]
    assert np.allclose(before[0, cols], after[0, cols], equal_nan=True)


def test_walk_forward_runs_and_reports(con):
    _seed(con)
    res = model.walk_forward(model.build_features(con), min_train_days=200)
    assert "overall" in res and res["quarters"]
    assert 0.3 < res["overall"]["UP"]["hit_rate"] < 0.7     # random data: no edge expected


def test_calls_are_made_once_and_scored(con):
    days = _seed(con)
    d = days[-2]
    n = model.make_calls(con, d)
    assert n == 2 * model.TOP_N
    assert model.make_calls(con, d) == 0                     # never overwritten
    assert next_trading_day(d) == days[-1]
    scored = model.score_calls(con, days[-1])
    assert scored == n
    sc = model.calls_scorecard(con)
    assert sc["ALL"]["calls"] == n and sc["ALL"]["sessions"] == 1


def test_etfs_excluded_from_model_universe():
    from tradelab.db import connect
    from tradelab import model
    con = connect()
    con.execute("INSERT OR REPLACE INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,turnover,"
                "trades,isin) VALUES ('LIQUIDX','2030-01-02','EQ',1000,1000,1000,1000.1,1000,1,1,1,'INF000000001')")
    assert "LIQUIDX" not in set(model._load(con, start="2030-01-01")["symbol"])
