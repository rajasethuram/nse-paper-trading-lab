"""Train and test the day-trade brain (tradelab/day_brain.py). Needs about 7 years of daily bars, ~8 GB of memory.

  python -m tradelab brain-train        (every quarter; NSE's futures, delivery and news history is downloaded first, about an hour the first time)

Honest test: for each year from 2021 the weights are learned from EARLIER years only, then trade that year. Two brains are tested side by
side: prices only, and prices plus the 80 facts of day_facts.py, where stocks with futures and options have their own weights on top.
A trade: short at the open, 3% stop-loss, buy back at the close, Rs 25,000 each, 4 a day, all charges. A stock locked
at its upper circuit cannot be bought back: it costs the next open plus 1%.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import day_brain as b
from . import day_facts
from . import validation as v
from .market import next_trading_day
from .research_day import cost_pct, describe

RIDGE, RIDGE_OWN, CAPITAL, FIRST_TEST, TRIED = 3000.0, 6000.0, 100_000, 2021, 170
_G: dict = {}


def _one(name: str):
    try:
        x = b.compute(name, _G["p"]).reindex(index=_G["ok"].index, columns=_G["ok"].columns).astype(float)
        x = x.replace([np.inf, -np.inf], np.nan).where(_G["ok"]).rank(axis=1, pct=True).to_numpy("float32") - 0.5
        return name, np.nan_to_num(np.vstack([np.zeros((1, x.shape[1]), "float32"), x[:-1]]))      # known before the open
    except Exception as exc:  # noqa: BLE001
        return name, repr(exc)


def outcome(p: dict, stop: float = b.STOP_PCT / 100) -> dict:
    """Return of a one-day short in every stock on every day, before charges."""
    o, h, l, c = (p[k].to_numpy() for k in ("open", "high", "low", "close"))
    pc = p["close"].ffill().shift(1).to_numpy()
    gap, up = o / pc - 1, c / pc - 1
    r = np.clip(1 - c / o, -0.25, 0.25)
    r = np.where(h / o - 1 >= stop, -stop - 0.001, r)
    band = ((up > .0485) & (up < .0502)) | ((up > .098) & (up < .1002)) | (up > .195)
    locked = (np.abs(c / h - 1) < 1e-4) & band | ((h == l) & (gap > .045))
    nxt = np.vstack([o[1:], o[-1:]]) / o - 1
    r = np.where(locked, np.minimum(np.minimum(1 - c / o, 0), -np.nan_to_num(nxt)) - 0.01, r)
    y = 1 - c / o
    y = np.where(np.abs(y) < .25, np.where(h / o - 1 >= stop, -stop, y), np.nan)      # what the weights learn
    return {"ret": r, "learn": y, "gap": gap, "open": o}


def next_day_target(p: dict, base: np.ndarray) -> np.ndarray:
    """Close to close, against the average stock that day, in that day's own spread. For the UP and DOWN calls."""
    c = p["close"]
    x = (c / c.ffill().shift(1) - 1).to_numpy()
    x = np.where(base & (np.abs(x) < .21), x, np.nan)
    return np.clip((x - np.nanmean(x, 1, keepdims=True)) / np.nanstd(x, 1, keepdims=True), -3, 3)


def trades(score: np.ndarray, out: dict, rank: np.ndarray, universe: int = b.TRADE_UNIVERSE, k: int = b.NAMES, fo: np.ndarray | None = None):
    """The k highest scores of each day. fo (stocks with futures): then at most LOCKABLE of the others, as in day_brain.safest."""
    ok = np.isfinite(score) & (rank <= universe) & np.isfinite(out["open"]) & (np.abs(out["gap"]) < b.MAX_GAP / 100)
    s = np.where(ok, score, -np.inf)
    if fo is not None:
        keep = fo.copy()
        np.put_along_axis(keep, np.argpartition(np.where(fo, np.inf, -s), b.LOCKABLE, axis=1)[:, :b.LOCKABLE], True, 1)
        s = np.where(keep, s, -np.inf)
    top = np.argpartition(-s, k, axis=1)[:, :k]
    m = np.zeros(s.shape, bool)
    np.put_along_axis(m, top, True, 1)
    return m & ok


def right_calls(score: np.ndarray, p: dict, rank: np.ndarray, yr: np.ndarray, n: int = b.CALLS) -> dict:
    """How many of the 20 calls (10 UP, 10 DOWN for the next close) were right, on average."""
    c = p["close"]
    mv = (c / c.shift(1) - 1).to_numpy()
    ok = (rank <= b.TRADE_UNIVERSE) & np.isfinite(mv) & (np.abs(mv) < .21) & np.isfinite(score)
    hit = 0
    for s, up in ((score, True), (-score, False)):
        x = np.where(ok, s, -np.inf)
        top = np.zeros(x.shape, bool)
        np.put_along_axis(top, np.argpartition(-x, n, axis=1)[:, :n], True, 1)
        hit = hit + (top & ok & (mv > 0 if up else mv < 0)).sum(1)
    use = yr > FIRST_TEST
    return {"right_of_20": round(float(hit[use].mean()), 2), "days_with_13_or_more_pct": round(float((hit[use] >= 13).mean() * 100), 1),
            "by_year": {str(Y): round(float(hit[yr == Y].mean()), 2) for Y in np.unique(yr[use])}}


WEAK_SHARE = 0.4                                    # the days with the lowest scores: 40%


def strength(score: np.ndarray, picked: np.ndarray, day_net: np.ndarray, yr: np.ndarray) -> dict:
    """Do the brain's own scores tell good days from bad ones? The average score of a day's picks against its own middle of the 250 days before."""
    with np.errstate(invalid="ignore"):
        top = pd.Series(np.nansum(np.where(picked, score, 0), 1) / np.maximum(picked.sum(1), 1)).where(picked.any(1))
    rel = (top / top.rolling(250, min_periods=60).median().shift(1)).to_numpy()
    use = (yr > FIRST_TEST) & np.isfinite(rel)
    cut = float(np.quantile(rel[use], WEAK_SHARE))
    say = lambda m: {"days": int(m.sum()), "avg_day": round(float(day_net[m].mean())), "won_pct": round(float((day_net[m] > 0).mean() * 100))}  # noqa: E731
    return {"strong_from": round(cut, 3), "strong": say(use & (rel >= cut)), "weak": say(use & (rel < cut)),
            "rank_correlation": round(float(pd.Series(rel[use]).rank().corr(pd.Series(day_net[use]).rank())), 3)}


def study(con: sqlite3.Connection, jobs: int = 4, before: date | None = None) -> tuple[dict, dict]:
    """before: learn only from days before this date."""
    p, rank, growth = b.panel(con, before)
    days = p["close"].index
    base = np.vstack([np.zeros((1, rank.shape[1]), bool), (rank <= b.RANK_UNIVERSE).to_numpy()[:-1]])
    rk = np.vstack([np.full((1, rank.shape[1]), np.nan), rank.to_numpy()[:-1]])
    _G.update(p=p, ok=rank <= b.RANK_UNIVERSE)
    with mp.get_context("fork").Pool(jobs) as pool:
        res = dict(pool.imap_unordered(_one, b.formula_names(), chunksize=4))
    bad = {k: x for k, x in res.items() if isinstance(x, str)}
    names = sorted(k for k in res if k not in bad)
    F = np.empty((len(names) + len(day_facts.NAMES), *base.shape), "float32")
    for i, k in enumerate(names):
        F[i] = res.pop(k)
    facts, fo, _ = day_facts.table(con, p, rank)
    for i, k in enumerate(day_facts.NAMES):
        F[len(names) + i] = facts.pop(k)
    n = len(names)                                             # the first n rows are the price formulas
    out = outcome(p)
    y = np.where(base, out["learn"], np.nan)
    y = np.clip(y - np.nanmean(y, 1, keepdims=True), -.08, .08)
    yr = np.array([int(d[:4]) for d in days])
    A, B, N = {}, {}, {}
    n1 = next_day_target(p, base)
    for Y in np.unique(yr):
        for g in (0, 1):                                       # 1 = stocks with futures and options
            m = np.isfinite(y) & (yr == Y)[:, None] & (fo == bool(g))
            Z = F[:, m]
            A[Y, g], B[Y, g], N[Y, g] = Z @ Z.T, Z @ y[m].astype("float32"), Z @ np.nan_to_num(n1[m]).astype("float32")
    years = sorted({q for q, _ in A})

    def solve(yy, T):
        """Prices only: one set of weights."""
        a, t = (sum(X[q, g] for q in yy for g in (0, 1)) for X in (A, T))
        return np.linalg.solve(a[:n, :n] + RIDGE * np.eye(n), t[:n])

    def solve_full(yy, T):
        """Everything: weights for all stocks, and an own part for stocks with futures and options."""
        a0, a1, t0, t1 = (sum(X[q, g] for q in yy) for X in (A, T) for g in (0, 1))
        e = np.eye(len(a0))
        w = np.linalg.solve(np.block([[a0 + a1 + RIDGE * e, a1], [a1, a1 + RIDGE_OWN * e]]), np.r_[t0 + t1, t1])
        return w[:len(e)], w[len(e):]
    score, old, up, up_old = (np.full(base.shape, np.nan) for _ in range(4))
    for Y in range(FIRST_TEST, yr.max() + 1):
        yy, d = [q for q in years if q < Y], yr == Y
        for S, T, S0 in ((score, B, old), (up, N, up_old)):
            (wa, wo), w0 = solve_full(yy, T), solve(yy, T)
            f = F[:, d]
            S[d] = np.where(base[d], np.tensordot(wa.astype("float32"), f, 1) + fo[d] * np.tensordot(wo.astype("float32"), f, 1), np.nan)
            S0[d] = np.where(base[d], np.tensordot(w0.astype("float32"), f[:n], 1), np.nan)
    cost, runs = cost_pct(CAPITAL / b.NAMES), {}
    for nm, uni, extra, S, safe in (("as traded", 200, 0, score, fo), ("prices only", 200, 0, old, None), ("without the safety rule", 200, 0, score, None),
                                    ("fills 0.1% worse", 200, .001, score, fo), ("fills 0.2% worse", 200, .002, score, fo),
                                    ("100 most traded only", 100, 0, score, fo), ("300 most traded", 300, 0, score, fo),
                                    ("only stocks with futures and options", 200, 0, np.where(fo, score, np.nan), None)):
        m = trades(S, out, rk, uni, fo=safe)
        x = np.nan_to_num(np.where(m, out["ret"] - cost - extra, 0))
        every = pd.Series(x.sum(1) / b.NAMES * CAPITAL, index=days)[yr >= FIRST_TEST]
        r = every[every.index >= str(FIRST_TEST + 1)]         # 2021 is shown but not counted: only one year to learn from
        t = x[yr > FIRST_TEST][m[yr > FIRST_TEST]]
        runs[nm] = {**describe(r), "by_year": {str(Y): round(g.mean(), 1) for Y, g in every.groupby(every.index.str[:4])},
                    "trades": len(t), "won_pct": round((t > 0).mean() * 100, 1), "avg_trade_pct": round(t.mean() * 100, 3),
                    "profit_factor": round(t[t > 0].sum() / -t[t < 0].sum(), 2)}
        if nm == "as traded":
            runs[nm]["dsr"] = v.dsr(r.to_numpy(), n_trials=TRIED)["dsr"]
            power = strength(S, m, every.reindex(days).fillna(0).to_numpy(), yr)
    final, calls, full, full_calls = solve(years, B), solve(years, N), solve_full(years, B), solve_full(years, N)
    every_name = [*names, *("fact:" + k for k in day_facts.NAMES)]
    last = np.arange(len(days)) >= len(days) - 250                 # the same scores with the final weights: what is a normal day now?
    f = F[:, last]
    now_ = np.where(base[last], np.tensordot(full[0].astype("float32"), f, 1) + fo[last] * np.tensordot(full[1].astype("float32"), f, 1), np.nan)
    m = trades(now_, {k: x[last] for k, x in out.items()}, rk[last], fo=fo[last])
    power["middle"] = round(float(np.median(np.where(m, now_, 0).sum(1) / np.maximum(m.sum(1), 1))), 7)
    lvl = growth.ffill().iloc[-1].dropna()
    wts = {"trained_to": days[-1], "anchor": {"date": days[-1], "level": {k: round(float(x), 5) for k, x in lvl.items()}},
           "columns": list(rank.columns), "weights": {k: round(float(w), 7) for k, w in zip(names, final)},
           "next_day": {k: round(float(w), 7) for k, w in zip(names, calls)},
           "full": {k: [round(float(w), 7) for w in ws] for k, *ws in zip(every_name, *full, *full_calls)}, "strength": power}
    return {"from": days[0], "to": days[-1], "formulas": n, "facts": len(day_facts.NAMES), "formula_errors": bad,
            "learned_from": "earlier years only", "tried": TRIED, "runs": runs, "strength": power,
            "calls": {"as made": right_calls(up, p, rk, yr), "prices only": right_calls(up_old, p, rk, yr)}}, wts


def train(con: sqlite3.Connection, before: date | None = None) -> dict:
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars ORDER BY date")]
    gaps = day_facts.prepare(con, days, next_trading_day(date.fromisoformat(days[-1])), everything=True)
    if gaps:
        print(f"history not complete: {gaps}")
    res, wts = study(con, before=before)
    b.WEIGHTS.write_text(json.dumps(wts, separators=(",", ":")))
    b.weights.cache_clear()
    (Path(__file__).parents[1] / "research" / "day_brain.json").write_text(json.dumps(res, indent=1))
    return res
