"""Train and test the day-trade brain (tradelab/day_brain.py). Needs about 7 years of daily bars, ~8 GB of memory.

  python -m tradelab brain-train        (once a year, or the weights expire: see day_brain.panel)

Honest test: for each year from 2021 the weights are learned from EARLIER years only, then trade that year.
A trade: short at the open, 3% stop-loss, buy back at the close, Rs 25,000 each, 4 a day, all charges. A stock locked
at its upper circuit cannot be bought back: it costs the next open plus 1%.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from . import day_brain as b
from . import validation as v
from .research_day import cost_pct, describe

RIDGE, CAPITAL, FIRST_TEST, TRIED = 3000.0, 100_000, 2021, 100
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


def trades(score: np.ndarray, out: dict, rank: np.ndarray, universe: int = b.TRADE_UNIVERSE, k: int = b.NAMES):
    ok = np.isfinite(score) & (rank <= universe) & np.isfinite(out["open"]) & (np.abs(out["gap"]) < b.MAX_GAP / 100)
    s = np.where(ok, score, -np.inf)
    top = np.argpartition(-s, k, axis=1)[:, :k]
    m = np.zeros(s.shape, bool)
    np.put_along_axis(m, top, True, 1)
    return m & ok


def study(con: sqlite3.Connection, jobs: int = 4) -> dict:
    p, rank, growth = b.panel(con)
    days = p["close"].index
    base = np.vstack([np.zeros((1, rank.shape[1]), bool), (rank <= b.RANK_UNIVERSE).to_numpy()[:-1]])
    rk = np.vstack([np.full((1, rank.shape[1]), np.nan), rank.to_numpy()[:-1]])
    _G.update(p=p, ok=rank <= b.RANK_UNIVERSE)
    with mp.get_context("fork").Pool(jobs) as pool:
        res = dict(pool.imap_unordered(_one, b.formula_names(), chunksize=4))
    bad = {k: x for k, x in res.items() if isinstance(x, str)}
    names = sorted(k for k in res if k not in bad)
    F = np.stack([res.pop(k) for k in names])
    out = outcome(p)
    y = np.where(base, out["learn"], np.nan)
    y = np.clip(y - np.nanmean(y, 1, keepdims=True), -.08, .08)
    yr = np.array([int(d[:4]) for d in days])
    A, B, N = {}, {}, {}
    n1 = next_day_target(p, base)
    for Y in np.unique(yr):
        m = np.isfinite(y) & (yr == Y)[:, None]
        Z = F[:, m]
        A[Y], B[Y], N[Y] = Z @ Z.T, Z @ y[m].astype("float32"), Z @ np.nan_to_num(n1[m]).astype("float32")
    solve = lambda yy: np.linalg.solve(sum(A[q] for q in yy) + RIDGE * np.eye(len(names)), sum(B[q] for q in yy))  # noqa: E731
    score = np.full(base.shape, np.nan)
    for Y in range(FIRST_TEST, yr.max() + 1):
        w, d = solve([q for q in A if q < Y]).astype("float32"), yr == Y
        score[d] = np.where(base[d], np.tensordot(w, F[:, d], 1), np.nan)
    cost, runs = cost_pct(CAPITAL / b.NAMES), {}
    for nm, uni, extra in (("as traded", 200, 0), ("fills 0.1% worse", 200, .001), ("fills 0.2% worse", 200, .002),
                           ("100 most traded only", 100, 0), ("300 most traded", 300, 0)):
        m = trades(score, out, rk, uni)
        x = np.nan_to_num(np.where(m, out["ret"] - cost - extra, 0))
        every = pd.Series(x.sum(1) / b.NAMES * CAPITAL, index=days)[yr >= FIRST_TEST]
        r = every[every.index >= str(FIRST_TEST + 1)]         # 2021 is shown but not counted: only one year to learn from
        t = x[yr > FIRST_TEST][m[yr > FIRST_TEST]]
        runs[nm] = {**describe(r), "by_year": {str(Y): round(g.mean(), 1) for Y, g in every.groupby(every.index.str[:4])},
                    "trades": len(t), "won_pct": round((t > 0).mean() * 100, 1), "avg_trade_pct": round(t.mean() * 100, 3),
                    "profit_factor": round(t[t > 0].sum() / -t[t < 0].sum(), 2)}
        if nm == "as traded":
            runs[nm]["dsr"] = v.dsr(r.to_numpy(), n_trials=TRIED)["dsr"]
    final = solve(list(A))
    calls = np.linalg.solve(sum(A.values()) + RIDGE * np.eye(len(names)), sum(N.values()))
    lvl = growth.ffill().iloc[-1].dropna()
    wts = {"trained_to": days[-1], "anchor": {"date": days[-1], "level": {k: round(float(x), 5) for k, x in lvl.items()}},
           "columns": list(rank.columns), "weights": {n: round(float(w), 7) for n, w in zip(names, final)},
           "next_day": {n: round(float(w), 7) for n, w in zip(names, calls)}}
    return {"from": days[0], "to": days[-1], "formulas": len(names), "formula_errors": bad, "learned_from": "earlier years only",
            "tried": TRIED, "runs": runs}, wts


def train(con: sqlite3.Connection) -> dict:
    res, wts = study(con)
    b.WEIGHTS.write_text(json.dumps(wts, separators=(",", ":")))
    b.weights.cache_clear()
    (Path(__file__).parents[1] / "research" / "day_brain.json").write_text(json.dumps(res, indent=1))
    return res
