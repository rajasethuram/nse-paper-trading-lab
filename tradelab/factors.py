"""Factor ranking on a NIFTY-100-like universe (idea borrowed from HKUDS/Vibe-Trading's "Alpha Zoo").

Setups wait for a pattern on one stock. A factor instead SCORES every stock in a universe each week and asks:
do the top-scored stocks beat the rest over the following week?

Universe: the 100 most traded NSE stocks (125-day average turnover), a proxy for NIFTY 100, re-picked weekly.
Timing  : scores use data up to the last session of the week (close); the holding starts at the next session's
          open and ends at the next week's last close. Nothing from the future is used.
Factors : a few classic, published ones (higher score = expected better):
  mom_12_1      12-month return skipping the last month (Jegadeesh-Titman momentum)
  rev_1m        minus the last month's return (short-term reversal)
  low_vol       minus 60-day volatility (low-volatility anomaly)
  near_52w_high price / 52-week high (George-Hwang)
  alpha006      minus the 10-day correlation of close and turnover (WorldQuant Alpha#6, turnover for volume)
Measures per factor:
  IC            weekly Spearman rank correlation between score and next-week return; mean, t-stat, % weeks > 0
  walk-forward  the weekly IC split into 5 consecutive folds: is it positive in most of them?
  top 20%       equal-weight the top fifth each week, charged delivery costs on turnover; compared with
                equal-weighting the whole universe (so the edge is the excess, not the market's move)
  DSR / PBO     across all factors tried, so a winner among five is judged as one of five
Research only: nothing here places trades.
"""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from . import validation as v

UNIVERSE = 100
TOP_SHARE = 0.2
COST_PER_SIDE = 0.00125          # delivery: STT 0.1% + exchange/stamp/GST, as in momentum.py
MIN_HISTORY = 260                # sessions before the first decision (252 for 12-month factors + margin)


def _scores(k: int, growth: pd.DataFrame, ret: pd.DataFrame, cls: pd.DataFrame, turn: pd.DataFrame,
            names: pd.Index) -> pd.DataFrame:
    g = growth[names]
    out = {
        "mom_12_1": g.iloc[k - 21] / g.iloc[k - 252] - 1,
        "rev_1m": -(g.iloc[k] / g.iloc[k - 21] - 1),
        "low_vol": -ret[names].iloc[k - 59:k + 1].std(),
        "near_52w_high": g.iloc[k] / g.iloc[k - 251:k + 1].max(),
        "alpha006": -cls[names].iloc[k - 9:k + 1].corrwith(turn[names].iloc[k - 9:k + 1]),
    }
    return pd.DataFrame(out)


def study(ret: pd.DataFrame, opn: pd.DataFrame, cls: pd.DataFrame, turn: pd.DataFrame,
          universe: int = UNIVERSE, top_share: float = TOP_SHARE) -> dict:
    """Pure function on wide frames (index = ISO dates, columns = symbols). ret = adjusted close-to-close."""
    dates = list(ret.index)
    week_end = [i for i in range(len(dates) - 1)
                if pd.Timestamp(dates[i]).isocalendar()[:2] != pd.Timestamp(dates[i + 1]).isocalendar()[:2]]
    week_end = [i for i in week_end if i >= MIN_HISTORY]
    if len(week_end) < 12:
        return {"error": f"not enough history (needs {MIN_HISTORY} sessions + 12 weeks)"}
    growth = (1 + ret.fillna(0)).cumprod()
    ics: dict[str, list] = {}
    port: dict[str, list] = {}
    hold: dict[str, pd.Series] = {}
    bench = []
    weeks = []
    for j, k in enumerate(week_end[:-1]):
        k1, k2 = k + 1, week_end[j + 1]
        liq = turn.iloc[max(0, k - 124):k + 1].mean().dropna()
        names = liq[liq > 0].nlargest(universe).index
        names = names[cls.iloc[k1][names].notna() & opn.iloc[k1][names].notna()]
        if len(names) < 20:
            continue
        first = cls.iloc[k1][names] / opn.iloc[k1][names]
        rest = (1 + ret.iloc[k1 + 1:k2 + 1][names].fillna(0)).prod() if k2 > k1 else 1.0
        fwd = (first * rest - 1).clip(-0.5, 0.5)
        sc = _scores(k, growth, ret, cls, turn, names)
        bench.append(float(fwd.mean()))
        weeks.append(dates[k2])
        n_top = max(int(len(names) * top_share), 1)
        for f in sc.columns:
            s = sc[f].replace([np.inf, -np.inf], np.nan).dropna()
            ok = s.index.intersection(fwd.dropna().index)
            ic = s[ok].rank().corr(fwd[ok].rank()) if len(ok) >= 20 else np.nan
            ics.setdefault(f, []).append(ic)
            picks = s[ok].nlargest(n_top).index
            new = pd.Series(1.0 / len(picks), index=picks) if len(picks) else pd.Series(dtype=float)
            old = hold.get(f, pd.Series(dtype=float))
            turnover = new.subtract(old, fill_value=0).abs().sum() if len(old) else 1.0
            gross = float((new * fwd.reindex(new.index)).fillna(0).sum())
            port.setdefault(f, []).append(gross - turnover * COST_PER_SIDE)
            hold[f] = new
    if len(weeks) < 12:
        return {"error": "too few usable weeks"}
    bench_s = pd.Series(bench, index=weeks)
    excess = pd.DataFrame({f: pd.Series(p, index=weeks) - bench_s for f, p in port.items()})
    srs = [v.sharpe(excess[c].to_numpy()) for c in excess]
    var_sr = float(np.nanvar(srs)) or None
    rows = []
    for f in excess.columns:
        ic = np.array(ics[f], dtype=float)
        ic = ic[~np.isnan(ic)]
        ic_t = ic.mean() / (ic.std(ddof=1) / np.sqrt(len(ic))) if len(ic) > 2 and ic.std(ddof=1) > 0 else 0.0
        wf = v.walk_forward(ic, n_folds=5, min_per_fold=4)
        nav = float((1 + pd.Series(port[f])).prod())
        bnav = float((1 + bench_s).prod())
        years = len(weeks) / 52
        d = v.dsr(excess[f].to_numpy(), n_trials=len(excess.columns), var_sr=var_sr)
        rows.append({"factor": f, "weeks": len(ic), "mean_ic": round(float(ic.mean()), 4),
                     "ic_t": round(float(ic_t), 2), "ic_pos_pct": round(float((ic > 0).mean() * 100), 1),
                     "wf_pos_folds": wf.get("positive_share"),
                     "top_cagr_pct": round((nav ** (1 / years) - 1) * 100, 2),
                     "universe_cagr_pct": round((bnav ** (1 / years) - 1) * 100, 2),
                     "excess_sharpe_wk": round(v.sharpe(excess[f].to_numpy()), 3), "dsr": d["dsr"],
                     "verdict": _verdict(ic_t, wf.get("positive_share") or 0, d["dsr"])})
    p = v.pbo(excess, n_splits=8) if len(excess) >= 16 else {"error": "too few weeks for PBO"}
    table = pd.DataFrame(rows).sort_values("ic_t", ascending=False)
    return {"weeks": len(weeks), "from": weeks[0], "to": weeks[-1], "universe": universe,
            "factors": table.to_dict("records"), "pbo": p,
            "note": "IC t >= 3 and DSR >= 0.95 and most walk-forward folds positive = worth paper-testing"}


def _verdict(ic_t: float, wf_share: float, dsr: float) -> str:
    if ic_t >= 3 and wf_share >= 0.8 and dsr >= 0.95:
        return "candidate: paper-test it"
    if ic_t >= 2 and wf_share >= 0.6:
        return "promising: needs more weeks"
    if ic_t <= -2:
        return "works in reverse (sign flipped)"
    return "no reliable edge"


def research(con: sqlite3.Connection, start: str | None = None) -> dict:
    from .momentum import _panel, _wide
    ret, turn, opn, cls = _wide(_panel(con, start))
    return study(ret, opn, cls, turn)


def save_research(con: sqlite3.Connection, res: dict) -> None:
    from .db import kv_set
    kv_set(con, "factor_research", json.dumps(res, default=str))
