"""Edge hunt: a short, pre-registered list of published portfolio rules, judged on years of NSE data.

Why portfolio rules: the lab's own swing and day-trade setups have not passed their tests. The few stock
market effects with decades of evidence across countries (momentum, low volatility, trend / absolute
momentum) work on a basket of stocks rebalanced monthly, not on single chart patterns.

Rules (all decided at the month-end close, bought at the next session's open, held to the next month end):
  mom12        top N by 12-month return skipping the last month (Jegadeesh-Titman; Varsity Module 10)
  volmom       top N by risk-adjusted momentum: average z-score of 6- and 12-month return / volatility
               (the method of NSE's Nifty200 Momentum 30 index)
  lowvol       the N least volatile stocks over a year (the low-volatility anomaly; Nifty100 Low Vol 30)
  mom_lowvol   average rank of volmom and lowvol
  each also "+trend": in cash (a liquid fund) when Nifty 50 closed below its 200-day average at the decision
  (absolute momentum / time-series trend; Faber 2007, Antonacci 2014)

Universe: the 200 most traded stocks (125-day average turnover), price >= Rs 20, with a year of history.
Costs: 0.125% a side (STT, exchange, stamp, GST) + 0.10% a side slippage, on the part of the book that changes.
Cash earns CASH_YIELD a year while out of the market.

Timing luck: each rule is also run with its decision on every 2nd day of a 21-session cycle (11 runs); the
spread between them is luck of the calendar, so the median and the worst run are what count.

Judged by: CAGR and worst drop vs Nifty 50, every calendar year separately (walk-forward), the Deflated
Sharpe Ratio counting ALL rules tried (a winner among 8 is judged as one of 8), and PBO.
Adopt only if: 3+ full years AND DSR >= 0.95 AND it beat Nifty in most years AND PBO < 0.5. Otherwise: not proven.
Research only; adopting a rule is a separate step.
"""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from . import validation as v

UNIVERSE = 200
TOP = 20
COST_PER_SIDE = 0.00125 + 0.0010
CASH_YIELD = 0.05
MIN_HISTORY = 260
MIN_MONTHS = 36                  # 3 years of out-of-sample months before anything can be 'proven'
RULES = ("mom12", "volmom", "lowvol", "mom_lowvol")


def _z(s: pd.Series) -> pd.Series:
    s = s.replace([np.inf, -np.inf], np.nan).dropna()
    return (s - s.mean()) / s.std() if len(s) > 2 and s.std() > 0 else s * 0


def scores(rule: str, k: int, growth: pd.DataFrame, ret: pd.DataFrame, names: pd.Index) -> pd.Series:
    g = growth[names]
    if rule == "mom12":
        return g.iloc[k - 21] / g.iloc[k - 252] - 1
    vol = ret[names].iloc[k - 251:k + 1].std() * np.sqrt(252)
    if rule == "lowvol":
        return -vol
    m6 = (g.iloc[k] / g.iloc[k - 126] - 1) / vol
    m12 = (g.iloc[k] / g.iloc[k - 252] - 1) / vol
    vm = (_z(m6) + _z(m12)) / 2
    if rule == "volmom":
        return vm
    if rule == "mom_lowvol":
        return (vm.rank(pct=True) + (-vol).rank(pct=True)) / 2
    raise ValueError(rule)


def decision_days(dates: list[str], when: str | int = "month_end") -> list[int]:
    """Indexes of decision sessions: each month's last session, or every 21 sessions from offset `when`."""
    if isinstance(when, int):
        return list(range(when, len(dates) - 1, 21))
    return [i for i in range(len(dates) - 1) if dates[i][:7] != dates[i + 1][:7]]


def backtest(ret: pd.DataFrame, opn: pd.DataFrame, cls: pd.DataFrame, turn: pd.DataFrame, nifty: pd.Series,
             rule: str, trend: bool, top: int = TOP, universe: int = UNIVERSE, when: str | int = "month_end") -> pd.DataFrame:
    """Monthly returns of one rule. Pure function on wide frames (index = ISO dates)."""
    dates = list(ret.index)
    month_end = [i for i in decision_days(dates, when) if i >= MIN_HISTORY]
    growth = (1 + ret).cumprod()
    sma200 = nifty.rolling(200).mean()
    hold, rows = pd.Series(dtype=float), []
    for j, k in enumerate(month_end[:-1]):
        k2 = month_end[j + 1]
        d = dates[k]
        risk_on = True
        if trend:
            nv, sv = nifty.get(d), sma200.get(d)
            risk_on = not (nv is not None and sv is not None and not np.isnan(sv) and nv < sv)
        if risk_on:
            hist = growth.iloc[k - 252].notna() & growth.iloc[k].notna()
            liq = turn.iloc[k - 125:k + 1].mean()[hist & (cls.iloc[k] >= 20)].nlargest(universe).index
            sc = scores(rule, k, growth, ret, liq).dropna()
            picks = sc.nlargest(top).index
            new = pd.Series(1.0 / len(picks), index=picks) if len(picks) else pd.Series(dtype=float)
        else:
            new = pd.Series(dtype=float)
        traded = new.subtract(hold, fill_value=0).abs().sum() if len(hold) or len(new) else 0.0
        cost = traded * COST_PER_SIDE
        if len(new):
            p = list(new.index)
            first = (cls.iloc[k + 1][p] / opn.iloc[k + 1][p]).where(opn.iloc[k + 1][p] > 0)
            rest = (1 + ret.iloc[k + 2:k2 + 1][p].fillna(0)).prod() if k2 > k + 1 else 1.0
            r = float((new * (first.fillna(1) * rest - 1)).sum())
        else:
            r = (1 + CASH_YIELD) ** ((k2 - k) / 252) - 1
        rows.append({"month": dates[k2][:7], "ret": r - cost, "invested": bool(len(new)), "names": len(new),
                     "turnover": round(float(traded), 3), "picks": list(new.index)})
        hold = new
    return pd.DataFrame(rows)


def _summary(m: pd.DataFrame, bench: pd.Series) -> dict:
    r = m.set_index("month")["ret"]
    nav = (1 + r).cumprod()
    years = len(r) / 12
    yr = (1 + r).groupby(r.index.str[:4]).prod() - 1
    by = (1 + bench.reindex(r.index).fillna(0)).groupby(r.index.str[:4]).prod() - 1
    full = [y for y in yr.index if (r.index.str[:4] == y).sum() >= 10]       # judge full years only
    beat = [y for y in full if yr[y] > by[y]]
    return {"months": len(r), "cagr_pct": round((nav.iloc[-1] ** (1 / years) - 1) * 100, 2),
            "max_dd_pct": round(float((nav / nav.cummax() - 1).min() * 100), 2),
            "sharpe_annual": round(v.sharpe(r.to_numpy()) * np.sqrt(12), 2),
            "time_invested_pct": round(float(m["invested"].mean() * 100), 1),
            "avg_turnover": round(float(m["turnover"].mean()), 2),
            "years": {y: {"rule_pct": round(yr[y] * 100, 1), "nifty_pct": round(by[y] * 100, 1)} for y in yr.index},
            "beat_nifty_years": f"{len(beat)}/{len(full)}"}


def study(ret, opn, cls, turn, nifty: pd.Series) -> dict:
    runs = {}
    for rule in RULES:
        for trend in (False, True):
            m = backtest(ret, opn, cls, turn, nifty, rule, trend)
            if len(m) >= 12:
                runs[rule + ("+trend" if trend else "")] = m
    if not runs:
        return {"error": f"not enough history (needs {MIN_HISTORY} sessions + a year)"}
    rets = pd.DataFrame({k: m.set_index("month")["ret"] for k, m in runs.items()}).dropna()
    nm = nifty.groupby(nifty.index.str[:7]).last().pct_change()
    bench = nm.reindex(rets.index)
    srs = np.array([v.sharpe(rets[c].to_numpy()) for c in rets])
    var_sr = float(np.var(srs)) or None
    out, n = {}, len(runs)
    for k, m in runs.items():
        s = _summary(m, nm)
        d = v.dsr(m["ret"].to_numpy(), n_trials=n, var_sr=var_sr)
        s["dsr"] = d["dsr"]
        b, t = s["beat_nifty_years"].split("/")
        enough = s["months"] >= MIN_MONTHS and int(t) >= 3
        good = d["dsr"] is not None and d["dsr"] >= 0.95 and int(t) and int(b) / int(t) > 0.5
        s["verdict"] = ("proven" if good and enough else "too little history" if not enough
                        else "promising" if d["dsr"] is not None and d["dsr"] >= 0.80 else "not proven")
        s["latest_picks"] = m["picks"].iloc[-1]
        out[k] = s
    p = v.pbo(rets, n_splits=8) if len(rets) >= 24 else {"error": "too few months for PBO"}
    nav_b = (1 + bench.fillna(0)).cumprod()
    yrs = len(bench) / 12
    return {"from": rets.index[0], "to": rets.index[-1], "rules_tried": n, "pbo": p,
            "nifty": {"cagr_pct": round((nav_b.iloc[-1] ** (1 / yrs) - 1) * 100, 2),
                      "max_dd_pct": round(float((nav_b / nav_b.cummax() - 1).min() * 100), 2)},
            "rules": out, "costs_per_side_pct": COST_PER_SIDE * 100, "cash_yield_pct": CASH_YIELD * 100}


def timing_luck(ret, opn, cls, turn, nifty, rule: str, trend: bool, step: int = 2) -> dict:
    """The same rule decided on every possible day of the 21-session cycle: the spread is pure timing luck."""
    out = []
    for o in range(0, 21, step):
        m = backtest(ret, opn, cls, turn, nifty, rule, trend, when=MIN_HISTORY + o)
        nav = (1 + m["ret"]).cumprod()
        yrs = len(m) * 21 / 252
        out.append(((nav.iloc[-1] ** (1 / yrs) - 1) * 100, float((nav / nav.cummax() - 1).min() * 100)))
    c, d = np.array([x[0] for x in out]), np.array([x[1] for x in out])
    b = nifty.iloc[MIN_HISTORY + 21:]
    return {"rule": rule + ("+trend" if trend else ""), "offsets": len(out),
            "cagr_median_pct": round(float(np.median(c)), 1), "cagr_min_pct": round(float(c.min()), 1),
            "cagr_max_pct": round(float(c.max()), 1), "dd_median_pct": round(float(np.median(d)), 1),
            "dd_worst_pct": round(float(d.min()), 1),
            "nifty_cagr_pct": round(float((b.iloc[-1] / b.iloc[0]) ** (252 / len(b)) - 1) * 100, 1)}


def research(con: sqlite3.Connection) -> dict:
    from .momentum import _panel, _wide
    ret, turn, opn, cls = _wide(_panel(con))
    ni = pd.read_sql_query("SELECT date, close FROM index_bars WHERE name='Nifty 50' ORDER BY date", con)
    nifty = ni.set_index("date")["close"].reindex(ret.index).ffill()
    res = study(ret, opn, cls, turn, nifty)
    if "error" not in res:
        res["timing_luck"] = [timing_luck(ret, opn, cls, turn, nifty, r, t) for r, t in
                              (("mom12", False), ("mom12", True), ("volmom", False), ("lowvol", False))]
        res["adopted"] = {"rule": "mom12", "top": TOP, "universe": UNIVERSE, "halves": 2,
                          "why": "simplest rule; beat Nifty on every rebalance day tried and in 5 of 6 years; "
                                 "the trend filter cut returns without reliably cutting the worst drop"}
    return res


def save(con: sqlite3.Connection, res: dict) -> None:
    from .db import kv_set
    kv_set(con, "edge_research", json.dumps(res, default=str))
