"""Train and test the day-trade brain (tradelab/day_brain.py). Needs the daily bars since 2020, scikit-learn, about 10 GB of
memory and 45 minutes. The first time it also loads June 2015 to 2019 from NSE into a database of its own (old_years.sqlite, 40 minutes).

  python -m tradelab brain-train        (every quarter; NSE's futures, delivery and news history is downloaded first, about an hour the first time)

Honest test: for each year from 2021 the brain learns from EARLIER years only, then trades that year. Two learners see the same 532 inputs and decide half
each: weights (ridge regression; stocks with futures and options have their own on top) and boosted decision trees. Beside them: weights for prices only.
A trade: short at the open, 3% stop-loss, buy back at the close, Rs 25,000 each, 4 a day, all charges. Only stocks that brokers let us sell short.
A stock locked at its upper circuit cannot be bought back: it costs the next open plus 1%.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import day_brain as b
from . import day_facts
from . import validation as v
from .config import path
from .data import bhavcopy, corp_actions, store
from .db import session
from .market import next_trading_day
from .research_day import cost_pct, describe

RIDGE, RIDGE_OWN, CAPITAL, FIRST_TEST, TRIED = 3000.0, 6000.0, 100_000, 2021, 185
OLD_DB, SEEDS = "old_years.sqlite", (1, 2, 3)          # the trees depend a little on chance: three starts are averaged
TREE = dict(max_iter=150, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=1500, l2_regularization=50.0, max_features=.15, max_bins=63,
            early_stopping=False)                      # written down before the first test on 29 December 2026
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


def trades(score: np.ndarray, out: dict, rank: np.ndarray, universe: int = b.TRADE_UNIVERSE, k: int = b.NAMES, fo: np.ndarray | None = None,
           ban: np.ndarray | None = None):
    """The k highest scores of each day. fo (stocks with futures): then at most LOCKABLE of the others, as in day_brain.safest. ban: never these."""
    ok = np.isfinite(score) & (rank <= universe) & np.isfinite(out["open"]) & (np.abs(out["gap"]) < b.MAX_GAP / 100)
    if ban is not None:
        ok &= ~ban
    s = np.where(ok, score, -np.inf)
    if fo is not None:
        keep = fo.copy()
        np.put_along_axis(keep, np.argpartition(np.where(fo, np.inf, -s), b.LOCKABLE, axis=1)[:, :b.LOCKABLE], True, 1)
        s = np.where(keep, s, -np.inf)
    top = np.argpartition(-s, k, axis=1)[:, :k]
    m = np.zeros(s.shape, bool)
    np.put_along_axis(m, top, True, 1)
    return m & ok


def banned(con: sqlite3.Connection, days: list[str], cols: list[str]) -> np.ndarray:
    """Days x stocks: brokers would not have let us sell it short that day, by NSE's lists of the evening before. NSE's archive has the price limits
    since 2020 and the watch lists since 20 January 2024."""
    row, col, x = {d: i + 1 for i, d in enumerate(days[:-1])}, {s: i for i, s in enumerate(cols)}, day_facts.refused(con, days[0], days[-1])
    x = x[x["date"].isin(row) & x["symbol"].isin(col)]
    out = np.zeros((len(days), len(cols)), bool)
    out[x["date"].map(row).to_numpy(int), x["symbol"].map(col).to_numpy(int)] = True
    return out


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


def _inputs(con: sqlite3.Connection, jobs: int = 4, before: date | None = None) -> dict:
    """Everything the brain can know before each open (F: inputs x days x stocks) and what each day then brought."""
    p, rank, growth = b.panel(con, before)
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
    return {"p": p, "rank": rank, "growth": growth, "base": base, "rk": rk, "names": names, "bad": bad, "F": F, "fo": fo, "out": outcome(p),
            "yr": np.array([int(d[:4]) for d in rank.index])}


def _rows(q: dict) -> dict:
    """The same as one row per stock and day: X (inputs, then "has futures"), what the day and the next close brought. Frees q["F"]."""
    y = np.where(q["base"], q["out"]["learn"], np.nan)
    y = np.clip(y - np.nanmean(y, 1, keepdims=True), -.08, .08)
    R, C = np.nonzero(q["base"])
    X = np.empty((len(R), len(q["F"]) + 1), "float32")
    for i, f in enumerate(q["F"]):
        X[:, i] = f[R, C]
    X[:, -1] = q["fo"][R, C]
    del q["F"]
    return {"X": X, "R": R, "C": C, "year": q["yr"][R], "y": y[R, C], "next": np.nan_to_num(next_day_target(q["p"], q["base"])[R, C])}


# ------------------------------------------------------------------ learner 1: weights (ridge regression)

def _sums(X: np.ndarray, year: np.ndarray, y: np.ndarray, nxt: np.ndarray) -> dict:
    """Per year and group (1 = stocks with futures and options): inputs with inputs, with the day's result, with the next close."""
    out = {}
    for Y in np.unique(year):
        for g in (0, 1):
            m = np.isfinite(y) & (year == Y) & (X[:, -1] == g)
            Z = X[m][:, :-1]
            out[int(Y), g] = Z.T @ Z, Z.T @ y[m].astype("float32"), Z.T @ nxt[m].astype("float32")
    return out


def _solve(S: dict, years: list[int], k: int, n: int | None = None):
    """k: 1 = the day trade, 2 = the next close. n: only the first n inputs (prices only), one set of weights for all stocks."""
    a0, a1, t0, t1 = (sum(S[q, g][i] for q in years) for i in (0, k) for g in (0, 1))
    if n:
        return np.linalg.solve((a0 + a1)[:n, :n] + RIDGE * np.eye(n), (t0 + t1)[:n])
    e = np.eye(len(a0))
    w = np.linalg.solve(np.block([[a0 + a1 + RIDGE * e, a1], [a1, a1 + RIDGE_OWN * e]]), np.r_[t0 + t1, t1])
    return w[:len(e)], w[len(e):]


# ------------------------------------------------------------------ learner 2: boosted decision trees

def grow(X: np.ndarray, y: np.ndarray, seeds=SEEDS) -> list:
    from sklearn.ensemble import HistGradientBoostingRegressor
    m = np.isfinite(y)
    X, y = X[m], y[m]
    return [HistGradientBoostingRegressor(**TREE, random_state=s).fit(X, y) for s in seeds]


def as_arrays(targets: list[list], names: list[str], scale: list[float]) -> dict:
    """Fitted trees as the plain arrays day_brain.climb reads. targets: the models for the day trade and for the next close, averaged each."""
    parts, root, target, n = {k: [] for k in ("input", "cut", "left", "right", "mean")}, [], [], 0
    for i, models in enumerate(targets):
        for h in models:
            for (tree,) in h._predictors:
                t = tree.nodes
                leaf = t["is_leaf"].astype(bool)
                mean = np.where(leaf, t["value"], t["value"] * h.learning_rate) / len(models)      # only the leaves are stored already shrunk
                mean[0] = 0
                for k, x in (("input", np.where(leaf, -1, t["feature_idx"])), ("cut", t["num_threshold"]), ("left", t["left"] + n), ("right", t["right"] + n),
                             ("mean", mean)):
                    parts[k].append(x)
                root.append(n)
                target.append(i)
                n += len(t)
    kind = {"input": "int16", "cut": "float64", "left": "int32", "right": "int32", "mean": "float32"}
    return {**{k: np.concatenate(x).astype(kind[k]) for k, x in parts.items()}, "root": np.array(root, "int32"), "target": np.array(target, "int8"),
            "names": np.array(names), "scale": np.array(scale)}


# ------------------------------------------------------------------ the years before 2020

def load_old(con: sqlite3.Connection, first: date = date(2015, 6, 1), last: date = date(2019, 12, 31)) -> dict:
    """The years before 2020 from NSE's archive (about 40 minutes the first time): prices, indices, splits, futures and options, company news.
    NSE's delivery files of those years cannot be downloaded at the moment; the brain then sees delivery as unknown."""
    have, todo = set(store.daily_dates(con)), [first + timedelta(days=i) for i in range((last - first).days + 1)]
    todo = [d for d in todo if d.weekday() < 5 and d.isoformat() not in have]

    def day(d):
        try:
            return bhavcopy.load_cm(d), bhavcopy.load_index_close(d)
        except bhavcopy.NotPublished:                              # a holiday
            return None
    with ThreadPoolExecutor(4) as pool:                            # files are read side by side, stored one after the other
        for x in pool.map(day, todo):
            if x:
                store.save_daily(con, x[0])
                store.save_index(con, x[1])
                con.commit()
    corp_actions.fetch(con, first, last + timedelta(days=31))
    days = store.daily_dates(con)
    return {"sessions": len(days), "missing": day_facts.prepare(con, days, last + timedelta(days=5), everything=True)}


def study(con: sqlite3.Connection, old: sqlite3.Connection, jobs: int = 4, before: date | None = None) -> tuple[dict, dict, dict, dict]:
    """(results, weights, trees, scores of the unseen years). old: the years before 2020 (load_old). before: learn only from days before this date."""
    a = _inputs(old, jobs)
    same = a["names"]
    a = _rows(a)
    q = _inputs(con, jobs, before)
    if q["names"] != same:                                         # a column of one period would stand for another formula in the other
        raise ValueError(f"formulas that work in only one of the two periods: {sorted(set(same) ^ set(q['names']))}")
    p, rank, growth, base, rk, names, bad, fo, out, yr = (q[k] for k in ("p", "rank", "growth", "base", "rk", "names", "bad", "fo", "out", "yr"))
    c, days, n, k0 = _rows(q), rank.index, len(names), len(a["X"])
    R, C = c["R"], c["C"]
    X, year, y, nxt = (np.concatenate([a.pop(k), c.pop(k)]) for k in ("X", "year", "y", "next"))
    S = _sums(X, year, y, nxt)
    years, own = sorted({q for q, _ in S}), X[:, -1]

    def grid(x):
        """One value per row of the newer years, back as days x stocks."""
        g = np.full(base.shape, np.nan)
        g[R, C] = x[k0:]
        return g
    s = {k: np.full(len(X), np.nan) for k in ("weights", "trees", "prices", "next weights", "next trees", "next prices")}
    for Y in range(FIRST_TEST, int(year.max()) + 1):
        te, tr, yy = year == Y, year < Y, [q for q in years if q < Y]
        for k, t, lab in ((1, y, ""), (2, nxt, "next ")):
            (wa, wo), w0 = _solve(S, yy, k), _solve(S, yy, k, n)
            s[lab + "weights"][te] = X[te][:, :-1] @ wa + own[te] * (X[te][:, :-1] @ wo)
            s[lab + "prices"][te] = X[te][:, :n] @ w0
            models = grow(X[tr], np.where(np.isfinite(y), t, np.nan)[tr], SEEDS if k == 1 else SEEDS[:1])
            s[lab + "trees"][te] = np.mean([h.predict(X[te]) - h._baseline_prediction.item() for h in models], 0)
            print(Y, lab or "trade", flush=True)
    s = {k: grid(x) for k, x in s.items()}
    spread = lambda x: np.nanstd(np.where(base, x, np.nan)[yr > FIRST_TEST], 1)  # noqa: E731
    scale = [float(np.nanmedian(spread(s[lab + "weights"]) / spread(s[lab + "trees"]))) for lab in ("", "next ")]      # both learners count the same
    both, up = ((s[lab + "weights"] + k * s[lab + "trees"]) / 2 for lab, k in zip(("", "next "), scale))
    ban = banned(con, list(days), list(rank.columns))
    cost, runs = cost_pct(CAPITAL / b.NAMES), {}
    for nm, uni, extra, z, safe, no in (("as traded", 200, 0, both, fo, ban), ("weights only", 200, 0, s["weights"], fo, ban), ("trees only", 200, 0, s["trees"], fo, ban),
                                        ("prices only", 200, 0, s["prices"], fo, ban), ("also stocks that brokers refuse", 200, 0, both, fo, None),
                                        ("without the safety rule", 200, 0, both, None, ban),
                                        ("fills 0.1% worse", 200, .001, both, fo, ban), ("fills 0.2% worse", 200, .002, both, fo, ban),
                                        ("100 most traded only", 100, 0, both, fo, ban), ("300 most traded", 300, 0, both, fo, ban),
                                        ("only stocks with futures and options", 200, 0, np.where(fo, both, np.nan), None, ban)):
        m = trades(z, out, rk, uni, fo=safe, ban=no)
        x = np.nan_to_num(np.where(m, out["ret"] - cost - extra, 0))
        every = pd.Series(x.sum(1) / b.NAMES * CAPITAL, index=days)[yr >= FIRST_TEST]
        r = every[every.index >= str(FIRST_TEST + 1)]         # 2021 is shown but not counted, as in the tests before
        t = x[yr > FIRST_TEST][m[yr > FIRST_TEST]]
        runs[nm] = {**describe(r), "by_year": {str(Y): round(g.mean(), 1) for Y, g in every.groupby(every.index.str[:4])},
                    "trades": len(t), "won_pct": round((t > 0).mean() * 100, 1), "avg_trade_pct": round(t.mean() * 100, 3),
                    "profit_factor": round(t[t > 0].sum() / -t[t < 0].sum(), 2)}
        if nm == "as traded":
            runs[nm]["dsr"] = v.dsr(r.to_numpy(), n_trials=TRIED)["dsr"]
            power = strength(z, m, every.reindex(days).fillna(0).to_numpy(), yr)
            top = pd.Series(np.nansum(np.where(m, z, 0), 1) / np.maximum(m.sum(1), 1))
            power["middle"] = round(float(top.tail(250).median()), 7)                  # a normal day now
    final, calls, full, full_calls = _solve(S, years, 1, n), _solve(S, years, 2, n), _solve(S, years, 1), _solve(S, years, 2)
    lvl = growth.ffill().iloc[-1].dropna()
    every_name = [*names, *("fact:" + k for k in day_facts.NAMES)]
    wts = {"trained_to": days[-1], "anchor": {"date": days[-1], "level": {k: round(float(x), 5) for k, x in lvl.items()}},
           "columns": list(rank.columns), "weights": {k: round(float(w), 7) for k, w in zip(names, final)},
           "next_day": {k: round(float(w), 7) for k, w in zip(names, calls)},
           "full": {k: [round(float(w), 7) for w in ws] for k, *ws in zip(every_name, *full, *full_calls)}, "strength": power}
    print("final trees", flush=True)
    t = as_arrays([grow(X, y), grow(X, np.where(np.isfinite(y), nxt, np.nan))], [*every_name, "has futures"], scale)
    return {"learned_from": "2015-06-01, always only from years before the tested one", "from": days[0], "to": days[-1], "formulas": n, "facts": len(day_facts.NAMES),
            "trees": len(t["root"]), "formula_errors": bad, "tried": TRIED, "runs": runs, "strength": power,
            "calls": {"as made": right_calls(up, p, rk, yr), "weights only": right_calls(s["next weights"], p, rk, yr),
                      "prices only": right_calls(s["next prices"], p, rk, yr)}}, wts, t, {"score": both, "next": up, **s}


def train(con: sqlite3.Connection, before: date | None = None) -> dict:
    days = store.daily_dates(con)
    gaps = day_facts.prepare(con, days, next_trading_day(date.fromisoformat(days[-1])), everything=True)
    if gaps:
        print(f"history not complete: {gaps}")
    with session(path("db").with_name(OLD_DB)) as old:
        if len(store.daily_dates(old)) < 1000:
            print("first the years before 2020, about 40 minutes")
            print(load_old(old))
            old.commit()
        res, wts, t, s = study(con, old, before=before)
    b.WEIGHTS.write_text(json.dumps(wts, separators=(",", ":")))
    np.savez_compressed(b.TREES, **t)
    np.savez_compressed(path("db").with_name("brain_scores.npz"), **{k: x.astype("float32") for k, x in s.items()})      # to try out other rules in minutes
    b.weights.cache_clear()
    b.trees.cache_clear()
    (Path(__file__).parents[1] / "research" / "day_brain.json").write_text(json.dumps(res, indent=1))
    return res
