"""Trade check by replay ("Time Machine", india-day-trader-skill idea), on daily bars for swing setups.

For every past day in the window, enter at the next open with the same stop and target distances (in ATR
units) as the live signal and walk forward up to max_days: stop is checked before target inside a bar.
Report odds of target first / stop first / neither, average R gross and net, break-even win share 1/(1+R),
and a verdict band: within 5 points of break-even = coin flip, 5-15 = leans, 15+ = strongly.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind


def replay(d: pd.DataFrame, stop_atr: float, target_atr: float, max_days: int = 20, window: int = 500,
           cost_pct: float = 0.25) -> dict:
    """d: split-adjusted daily bars (date, open, high, low, close), oldest first."""
    d = d.tail(window + max_days + 20).reset_index(drop=True)
    atr = ind.atr(d).to_numpy()
    o, h, l, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    res, rs = [], []
    for i in range(14, len(d) - 1):
        a = atr[i]
        if not np.isfinite(a) or a <= 0:
            continue
        e = o[i + 1]
        stop, target = e - stop_atr * a, e + target_atr * a
        risk = e - stop
        out = None
        for j in range(i + 1, min(i + 1 + max_days, len(d))):
            if j > i + 1 and o[j] <= stop:
                out, px = "stop", o[j]
                break
            if l[j] <= stop:
                out, px = "stop", stop
                break
            if h[j] >= target:
                out, px = "target", max(o[j], target) if j > i + 1 else target
                break
        if out is None:
            j = min(i + max_days, len(d) - 1)
            if j - i < max_days:
                continue            # not enough future bars yet
            out, px = "neither", c[j]
        res.append(out)
        rs.append(((px - e) / risk, (px - e - e * cost_pct / 100) / risk))
    if not res:
        return {"error": "not enough history"}
    n = len(res)
    s = pd.Series(res).value_counts()
    tgt, stp, nei = (float(s.get(k, 0)) / n for k in ("target", "stop", "neither"))
    rr = target_atr / stop_atr
    be = 1 / (1 + rr)
    win = tgt / (tgt + stp) if tgt + stp else 0
    gap = (win - be) * 100
    verdict = ("coin flip" if abs(gap) < 5 else ("leans " if abs(gap) < 15 else "strongly ")
               + ("favourable" if gap > 0 else "unfavourable"))
    g, nt = np.array(rs).T
    return {"replays": n, "target_first_pct": round(tgt * 100, 1), "stop_first_pct": round(stp * 100, 1),
            "neither_pct": round(nei * 100, 1), "avg_r_gross": round(float(g.mean()), 3),
            "avg_r_net": round(float(nt.mean()), 3), "breakeven_win_pct": round(be * 100, 1),
            "win_pct_of_decided": round(win * 100, 1), "verdict": verdict.strip(),
            "flag": "over 40% of replays hit neither" if nei > 0.4 else None,
            "rule": f"stop {stop_atr}xATR, target {target_atr}xATR, max {max_days} days, cost {cost_pct}%"}
