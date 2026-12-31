"""Day-trade brain: 452 published formulas and our own 80 facts, judged by two learners together, then short the 4 weakest-looking stocks for one day.

Before the open: every formula (tradelab/formulas) ranks the 300 most traded stocks from daily prices, and day_facts.py adds what
prices do not show (futures and options, delivery, trade sizes, industry, look-alike stocks, company news). Two learners turn these ranks
into one score, how likely the stock is to fall between the open and the close: weights (day_brain_weights.json; stocks with futures and
options have their own) and decision trees (day_brain_trees.npz), which also see combinations. Both are made by tradelab/research_brain.py from
the years since 2015 and count half each. If NSE's futures or delivery file is missing, the older weights for prices only are used and the
answer says so. Picks are fixed before the market opens.
Morning: the 4 highest scores among the 200 most traded are sold in NSE's opening auction (a market order between
9:00 and 9:05, so the fill is the opening price: research/opening_price_2026-12-28.md), with a 3% stop-loss, and bought back the same day.
Only stocks that brokers let us sell short for the day count (day_facts.refused): not on NSE's watch lists, price limit above 5%.
Safety: at most 2 of the picks are stocks without futures. Those have a daily price limit, and a stock locked at its upper limit cannot be bought back.

Evidence and its limits: research/day_brain_2026-12-27.md, research/new_facts_2026-12-29.md and research/years_never_seen_2026-12-29.md. The profit
sits in the exact opening price: every 0.1% worse costs about Rs 100 a day on Rs 1 lakh, and one minute late costs almost half of it. Paper only.
"""
from __future__ import annotations

import importlib
import json
import pkgutil
import sqlite3
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import charges
from .db import kv_get, kv_set
from .market import previous_trading_day, round_to_tick
from .setups.base import Signal

SETUP = "intra_brain_short"
CALLS = 10                             # next-day UP and DOWN calls, for learning only
NAMES, SPARES, TRADE_UNIVERSE, RANK_UNIVERSE = 4, 4, 200, 300
LOCKABLE = 2                           # at most so many picks in stocks without futures
STOP_PCT, FAR_TARGET_PCT, MAX_GAP = 3.0, 12.0, 18.0
KEEP_FROM, KEEP_AFTER, KEEP_PART = "2027-01-01", 1500, .5      # the day's profit is protected: once all day trades together stood at +1,500 rupees
#   on 1 lakh, all are bought back when half of the best is gone. Wished by the user on 31 December 2026 and tested minute by minute on 735 days
#   (research/scripts/day_exit): 9 rupees a day less, but no day that stood there ended in a loss (without it 10 of 213), worst month half as deep
WINDOW, MIN_WINDOW = 281, 270          # sessions; 270+ gives the same scores as the full 7-year history
ZOOS = ("academic", "alpha101", "gtja191", "qlib158")
# results depend on how much history is loaded (4), needs outside data (1), slow with no benefit (1)
SKIP = {"alpha101.alpha_045", "gtja191.alpha_113", "gtja191.alpha_143", "gtja191.alpha_149",
        "gtja191.alpha_030", "academic.corr_rewire"}
WEIGHTS = Path(__file__).with_name("day_brain_weights.json")
TREES = Path(__file__).with_name("day_brain_trees.npz")


def keep_profit(day: str, trades: list[dict]) -> int | None:
    """The minute of the day from which all day trades are bought back to keep the profit, or None. Each trade: sold, qty, out (the minute its own
    stop or 15:00 closed it, None while it runs), net (its result then) and bars (minute, open, high, low, close). One without prices: no rule."""
    if day < KEEP_FROM or not trades or not all(t["bars"] for t in trades):
        return None
    slip = 1 + charges.slippage_pct("equity_intraday") / 100
    at = [{b[0]: b[4] for b in t["bars"]} for t in trades]
    price, best = [t["sold"] for t in trades], 0.0
    for m in range(555, max(max(x) for x in at) + 1):
        total, running = 0.0, False
        for i, t in enumerate(trades):
            price[i] = at[i].get(m, price[i])
            if t["out"] is not None and m >= t["out"]:
                total += t["net"]
            else:
                running, back = True, price[i] * slip
                total += (t["sold"] - back) * t["qty"] - charges.round_trip("equity_intraday", t["sold"], back, t["qty"], "SHORT").total
        if not running:
            return None
        best = max(best, total)
        if best >= KEEP_AFTER and total <= best * KEEP_PART:
            return m + 1
    return None


@lru_cache(1)
def weights() -> dict:
    return json.loads(WEIGHTS.read_text())


@lru_cache(1)
def trees() -> dict:
    """Decision trees, one row per node: input (-1 = end of the branch), cut, left, right, mean; root and target of each tree."""
    if not TREES.exists():
        return {}
    with np.load(TREES) as z:
        return {k: z[k] for k in z.files}


def climb(t: dict, x: np.ndarray, target: int) -> tuple[np.ndarray, np.ndarray]:
    """(score of every row of x, how much each input moved it). target 0: the day trade, 1: the next close."""
    node = np.repeat(t["root"][t["target"] == target][None, :], len(x), 0)
    rows, share = np.broadcast_to(np.arange(len(x))[:, None], node.shape), np.zeros(x.shape)
    while (inner := t["input"][node] >= 0).any():
        r, k = rows[inner], node[inner]
        f = t["input"][k]
        to = np.where(x[r, f] <= t["cut"][k], t["left"][k], t["right"][k])
        np.add.at(share, (r, f), t["mean"][to] - t["mean"][k])
        node[inner] = to
    return t["mean"][node].sum(1), share


def formula_names() -> list[str]:
    base = Path(__file__).with_name("formulas")
    names = [f"{z}.{m.name}" for z in ZOOS for m in pkgutil.iter_modules([str(base / z)])]
    return sorted(n for n in names if n not in SKIP)


def compute(name: str, panel: dict) -> pd.DataFrame:
    return importlib.import_module(f"tradelab.formulas.{name}").compute(dict(panel))


def panel(con: sqlite3.Connection, before: date | None = None, sessions: int | None = None,
          anchor: dict | None = None, keep: set | None = None) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """(split-adjusted price panel, traded-value rank per day, growth index of every stock).

    anchor {"date", "level"}: puts the adjusted prices on the same scale as in training, because some formulas
    compare price levels between stocks."""
    from .momentum import _panel
    start = None
    if sessions:
        d = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<? ORDER BY date DESC LIMIT ?",
                                       ((before or date.max).isoformat(), sessions))]
        start = d[-1] if d else None
    df = _panel(con, start)
    hl = pd.read_sql_query("SELECT symbol, date, high, low FROM daily_bars WHERE series='EQ' AND date>=?", con,
                           params=[start or "0"])
    df = df.merge(hl, on=["symbol", "date"])
    df = df[(df["open"] > 0) & (df["close"] > 0)]
    if before:
        df = df[df["date"] < before.isoformat()]
    w = {k: df.pivot(index="date", columns="symbol", values=k).astype(float)
         for k in ("open", "high", "low", "close", "turnover", "ret")}
    rank = w["turnover"].fillna(0).rolling(60, min_periods=40).mean().rank(axis=1, ascending=False)
    ever = set(rank.columns[(rank <= RANK_UNIVERSE).any()])
    cols = sorted((ever | keep) & set(rank.columns)) if keep else sorted(ever)
    has = w["close"].notna()
    growth = (1 + w["ret"].fillna(0)).cumprod().where(has)
    if anchor:
        lvl = pd.Series(anchor["level"], dtype=float).reindex(growth.columns)
        at = growth.ffill().loc[:anchor["date"]]
        if at.empty:
            raise ValueError("the weights are older than the price window: retrain with `python -m tradelab brain-train`")
        growth = growth * (lvl / at.iloc[-1]).fillna(1.0)
    k = (growth / w["close"])[cols]
    o, h, l, c, t = (w[x][cols] for x in ("open", "high", "low", "close", "turnover"))
    tp = (h + l + c) / 3 * k
    p = {"open": o * k, "high": h * k, "low": l * k, "close": growth[cols], "volume": t / tp, "amount": t, "vwap": tp}
    return p, rank[cols], growth


def _with_facts(con: sqlite3.Connection, d: date, w: dict, p: dict, rank: pd.DataFrame, live: np.ndarray, v: np.ndarray,
                names: list[str]) -> tuple[np.ndarray, np.ndarray, dict] | dict:
    """(score, next-day score, reasons per stock) with the 80 facts, or what is missing."""
    from . import day_facts as f
    missing = f.prepare(con, list(rank.index), d, fetch=False)
    if "futures and options" in missing or "delivery" in missing:
        return missing
    t, fo, plain = f.table(con, p, rank, upcoming=d.isoformat(), last_only=True)
    m = np.hstack([v, np.column_stack([t[n][-1][live] for n in f.NAMES])])
    every = [*names, *("fact:" + n for n in f.NAMES)]
    a = np.array([w["full"].get(n, [0, 0, 0, 0]) for n in every], dtype=float)
    own = fo[-1][live][:, None]                                    # stocks with futures and options: own weights on top
    parts, tree = m * (a[:, 0] + own * a[:, 1]), trees()
    score, up = parts.sum(1), (m * (a[:, 2] + own * a[:, 3])).sum(1)
    if tree:
        if list(tree["names"]) != [*every, "has futures"]:
            raise ValueError("the decision trees do not fit these inputs: retrain with `python -m tradelab brain-train`")
        x, k = np.hstack([m, own]).astype("float32"), tree["scale"]                    # half weights, half trees, on the same scale
        (s0, moved), (s1, _) = climb(tree, x, 0), climb(tree, x, 1)
        score, up, parts = (score + k[0] * s0) / 2, (up + k[1] * s1) / 2, (parts + k[0] * moved[:, :-1]) / 2
    syms, facts = rank.columns[live], parts[:, len(names):]
    r = m[:, len(names):]                                          # [fact, share of the score, its rank (-0.5 lowest .. 0.5 highest), its value]
    why = {s: [[f.NAMES[j], round(float(facts[i, j]) * 100, 3), round(float(r[i, j]), 2), f.number(plain[f.NAMES[j]].get(s)) if f.NAMES[j] in plain else None]
               for j in np.argsort(-facts[i])[:12] if facts[i, j] > 0] for i, s in enumerate(syms)}
    return score, up, {"why": why, "missing": missing}


def futures_stocks(con: sqlite3.Connection, d: date) -> set[str]:
    """Stocks in NSE's newest futures file before d. Empty if there is none."""
    try:
        return {r[0] for r in con.execute("SELECT symbol FROM fo_facts WHERE foi>0 AND date=(SELECT MAX(date) FROM fo_facts WHERE date<?)", (d.isoformat(),))}
    except sqlite3.OperationalError:                               # table not there yet
        return set()


def refused(con: sqlite3.Connection, d: date) -> dict[str, str]:
    """{stock: why} brokers would not let us sell short on d, by NSE's newest lists before d."""
    from . import day_facts as f
    try:
        last = con.execute("SELECT MAX(date) FROM limits WHERE date<?", (d.isoformat(),)).fetchone()[0]
        return dict(f.refused(con, last, last)[["symbol", "why"]].itertuples(index=False, name=None)) if last else {}
    except (sqlite3.OperationalError, pd.errors.DatabaseError):    # tables not there yet
        return {}


def safest(ranked: list[str], futures: set[str], n: int) -> list[str]:
    """The first n of the ranking with at most LOCKABLE stocks without futures."""
    out, others = [], 0
    for s in ranked:
        if futures and s not in futures:
            others += 1
            if others > LOCKABLE:
                continue
        out.append(s)
        if len(out) == n:
            break
    return out


def pick(con: sqlite3.Connection, d: date, refresh: bool = False) -> dict:
    """Ranked picks for trading day d, from what was known before its open. Saved, so it is worked out once.
    refresh: work it out again if the saved picks came before NSE's futures and delivery files (the morning job)."""
    done = json.loads(kv_get(con, f"day_brain:{d.isoformat()}") or "null")
    if done and not (refresh and done.get("brain") == "prices only"):
        return done
    w = weights()
    p, rank, _ = panel(con, d, WINDOW, w["anchor"], keep=set(w["columns"]))
    last = p["close"].index[-1]
    if last != previous_trading_day(d).isoformat():
        return {"error": f"newest prices are {last}, not the last session before {d}"}
    if len(p["close"]) < MIN_WINDOW:
        return {"error": f"only {len(p['close'])} sessions of prices, {MIN_WINDOW} needed"}
    live = (rank.iloc[-1] <= RANK_UNIVERSE).to_numpy()
    names, failed = list(w["weights"]), []
    v = np.zeros((live.sum(), len(names)), "float32")
    for i, name in enumerate(names):
        try:
            x = compute(name, p).reindex(columns=rank.columns).iloc[-1].astype(float).replace([np.inf, -np.inf], np.nan)
            v[:, i] = np.nan_to_num(x[live].rank(pct=True).to_numpy("float32") - 0.5)         # no value = neutral; exactly as in the training
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name}: {exc!r}"[:120])
    used, nxt = len(names) - len(failed), w.get("next_day") or {}
    if used < 0.98 * len(names):
        return {"error": f"{len(failed)} formulas failed, e.g. {failed[:2]}"}
    score, up = v @ np.array(list(w["weights"].values())), v @ np.array([nxt.get(n, 0.0) for n in names])   # up: next close against today's
    more = _with_facts(con, d, w, p, rank, live, v, names) if w.get("full") else {"weights": "trained on prices only"}
    extra = {"brain": "prices only", "missing": more}
    if isinstance(more, tuple):
        score, up, extra = more[0], more[1], {"brain": "prices, futures and options, delivery and news", **more[2]}
    s = pd.Series(score, index=rank.columns[live])
    s = s[rank.iloc[-1][s.index] <= TRADE_UNIVERSE].sort_values(ascending=False)
    futures, no = futures_stocks(con, d), refused(con, d)
    out = {"day": d.isoformat(), "prices_to": last, "formulas": used, "failed": failed, "brain": extra["brain"], "missing": extra["missing"],
           "picks": [[k, round(float(s[k]) * 100, 3)] for k in safest([k for k in s.index if k not in no], futures, NAMES + SPARES)],
           "refused": {k: no[k] for k in s.index[:NAMES] if k in no}}
    out["with_futures"] = [k for k, _ in out["picks"] if k in futures]
    if "why" in extra:
        out["facts"] = {k: extra["why"][k] for k, _ in out["picks"]}
        if w.get("strength"):                                      # does the brain see a strong day? Won_pct and avg_day come from the 5-year test
            g = w["strength"]
            r = float(np.mean([s[k] for k, _ in out["picks"][:NAMES]])) / g["middle"]
            out["strength"] = {"against_normal": round(r, 2), **({"day": "strong", **g["strong"]} if r >= g["strong_from"] else {"day": "weak", **g["weak"]})}
    if nxt:
        u = pd.Series(up, index=rank.columns[live]).reindex(s.index).sort_values(ascending=False)
        out["calls"] = {"up": list(u.index[:CALLS]), "down": list(u.index[::-1][:CALLS])}
    kv_set(con, f"day_brain:{d.isoformat()}", json.dumps(out))
    return out


def signals(d: date, picks: list, opens: dict[str, dict], source: str) -> list[Signal]:
    """Short orders at the opening price. opens = {symbol: {"iep": price, "gap_pct": %}}."""
    out = []
    for i, (s, score) in enumerate(picks):
        q = opens.get(s) or {}
        o = float(q.get("iep") or 0)
        if o <= 0 or abs(float(q.get("gap_pct") or 0)) >= MAX_GAP:       # no opening price, or a split/bonus
            continue
        out.append(Signal(s, "intraday", SETUP, "SHORT", "equity_intraday", "market_open",
                          stop=round_to_tick(o * (1 + STOP_PCT / 100), "up"),
                          target=round_to_tick(o * (1 - FAR_TARGET_PCT / 100), "down"), ref_price=o, score=score,
                          reasons=[f"number {i + 1} of {TRADE_UNIVERSE}: {len(weights()['weights'])} formulas and the market's other facts together expect it "
                                   "to slip between the open and the close",
                                   "picked before the market opened, sold at the opening price (paper trial)"],
                          plan={"exit": "intraday", "signal_bar_end": f"{d.isoformat()}T09:15:00", "open_source": source,
                                "stop_rule": f"{STOP_PCT:g}% above the open", "target_rule": "none: closed at day end"}))
    return out
