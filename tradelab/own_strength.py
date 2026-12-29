"""Own strength: the rule of the main swing book since 30 December 2026, and the test behind it.

  python -m tradelab.own_strength            (a computer with several years of prices: old rule against new rule)

The old rule bought what rose most in 12 months. After a good year for the market that is mostly a list of stocks which move more than the
market, and those fall hardest when the market turns (2008: -75%). The new rule asks how much a stock rose on its own:
  1. a year of daily moves is split into the stock's usual share of the market's move (market: the average of the 200 most traded) and the rest
  2. score = average daily rest / how much that rest swings; the 20 best of the 200 are held, equal money each
  3. share of the money in stocks = 25% / yearly swing of these 20 together over the last 60 sessions, never more than all of it, and half of
     that while Nifty closes below its 200-day average; looked at every 5 sessions, changed only by 20 points or more
Unchanged: two halves 10 sessions apart, a new list every 21 sessions, 25% stop-loss, sold at the open, bought at the close.
The live book (momentum_book) takes score() and share() from here, so what was tested is what is traded.
Research: research/swing_own_strength_2026-12-30.md. A test of the past, not a promise.
"""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from .research_buy_time import night_and_day
from .research_edge import COST_PER_SIDE

YEAR, SWING_DAYS, WEAK_DAYS = 252, 60, 200
FIRST = 260
GOLD_BAND = .05                          # the gold part is left alone until it is 5 points away from its goal
FUND_COST, PARK_COST = .001, .0003       # share of the money moved: a gold fund (no securities tax, but a wider price gap), an overnight fund


def score(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """x: a year of daily moves, one column per stock (the 200 most traded). Returns (score, the stock's own average daily gain)."""
    m = x.mean(1)
    mm = m - m.mean()
    beta = (x * mm[:, None]).sum(0) / (mm ** 2).sum()
    own = x.mean(0) - beta * m.mean()
    rest = x - own - np.outer(m, beta)
    return own / (rest.std(0) + 1e-9), own


def swing(x: np.ndarray) -> float:
    """x: the last 60 daily moves of the chosen stocks. How much they swing together, as a yearly figure (0.25 = 25%)."""
    return float(x.mean(1).std() * 250 ** .5)


def share(yearly: float, weak: bool, target: float = .25, weak_share: float = .5) -> float:
    """The part of the money that may be in stocks."""
    return min(1.0, target / max(yearly, .05)) * (weak_share if weak else 1.0)


class Tables:
    """Prices as matrices (one row per session, one column per stock), splits taken out."""

    def __init__(self, ret: pd.DataFrame, turn: pd.DataFrame, opn: pd.DataFrame, cls: pd.DataFrame, nifty: pd.Series):
        ret = ret.fillna(0)
        self.dates, self.names = np.array(ret.index).astype(str), list(ret.columns)
        self.night, self.day = night_and_day(ret, opn, cls)
        self.r, self.growth, self.close = ret.to_numpy(), (1 + ret).cumprod().to_numpy(), cls.to_numpy()
        self.money = turn.rolling(126, min_periods=100).mean().to_numpy()
        n = nifty.reindex(ret.index).ffill()
        self.weak = (n < n.rolling(WEAK_DAYS, min_periods=150).mean()).to_numpy()

    def largest(self, k: int, n: int = 200) -> np.ndarray:
        c, m = self.close, self.money
        ok = np.isfinite(c[k]) & np.isfinite(c[k - YEAR]) & (c[k] >= 20) & np.isfinite(m[k])
        big = np.argsort(-np.where(ok, m[k], -1))[:n]
        return big[ok[big]]

    def plain(self, k: int, top: int = 20) -> np.ndarray:
        """The old rule: the biggest rise in 12 months, the last month left out."""
        u = self.largest(k)
        return u[np.argsort(-(self.growth[k - 21, u] / self.growth[k - YEAR, u]), kind="stable")][:top]

    def own(self, k: int, top: int = 20) -> np.ndarray:
        u = self.largest(k)
        s, _ = score(self.r[k - YEAR + 1:k + 1][:, u])
        return u[np.argsort(-np.nan_to_num(s, nan=-9), kind="stable")][:top]


def book(t: Tables, start: int, new: bool, top: int = 20, cycle: int = 21, check: int = 5, stop: float = .25, step: float = .2, band: float = .25,
         cost: float = COST_PER_SIDE, gold: np.ndarray | None = None, part: float = 0.0, idle: np.ndarray | None = None) -> np.ndarray:
    """Daily returns of one half that decides at session FIRST + start. new: own strength with the brakes; otherwise the old rule.
    gold: a gold fund's daily moves, `part` of the money is kept in it (put back to that part with a new list when it is GOLD_BAND or more
    away). idle: the daily moves of an overnight fund, in which unused money waits."""
    T, n = t.r.shape
    G, L = (np.zeros(T) if x is None else x for x in (gold, idle))
    out, w, cash, au = np.zeros(T), np.zeros(n), 1.0, 0.0                                    # money in each stock, unused, in gold: any scale
    names, now, stopped, gone, ref = np.array([], int), 1.0, set(), set(), FIRST

    def fallen(k: int) -> set:
        """Held stocks that closed `stop` or more below their price of the day the list was bought. Sold at the next open."""
        j = np.flatnonzero(w > 1e-9) if stop and k > ref else np.array([], int)
        return set(j[t.growth[k, j] / t.growth[ref, j] - 1 <= -(stop or 1)])

    for k in range(FIRST + start, T - 1):
        age = (k - FIRST - start) % cycle
        due = age == 0
        if due:
            names, gone = (t.own if new else t.plain)(k, top), set()
        f = share(swing(t.r[k - SWING_DAYS + 1:k + 1][:, names]), bool(t.weak[k])) if new and age % check == 0 else now
        change = due or abs(f - now) >= step
        if not change and not stopped:
            grown = w * (1 + t.r[k + 1]), cash * (1 + L[k + 1]), au * (1 + G[k + 1])
            out[k + 1], (w, cash, au) = (grown[0].sum() + grown[1] + grown[2]) / (w.sum() + cash + au) - 1, grown
            stopped = fallen(k + 1)
            continue
        total = w.sum() + cash + au
        held, cash, au = w / total * t.night[k + 1], cash / total, au / total
        opened = held.sum() + cash + au                                                      # the half at the open, 1 = the close before
        held, cash, au, want = held / opened, cash / opened, au / opened, held / opened
        near = np.zeros(n, bool)
        if due:
            want = np.zeros(n)
            want[names] = f * (1 - part) / top
            near = (held > 1e-9) & (want > 0) & (np.abs(held / np.where(want > 0, want, 1) - 1) <= band)
            want = np.where(near, held, want)
        else:
            for j in stopped:
                want[j] = 0
                gone.add(j)
            if change and want.sum() > 1e-6:
                want = want * (f * (1 - part) * len([j for j in names if j not in gone]) / top / want.sum())
        keep, had = np.minimum(held, want), cash
        cash = cash * (1 + L[k + 1]) + (held - keep).sum() * (1 - cost)
        w, au = keep * t.day[k + 1], au * (1 + G[k + 1])
        if change:
            everything, more = w.sum() + cash + au, 0.0
            if due and part and abs(au / everything - part) >= (GOLD_BAND if au else 0):
                more = part * everything - au
                if more < 0:
                    cash, au, more = cash - more * (1 - FUND_COST), au + more, 0.0
            buy = np.where(near | (want <= 0), 0, np.maximum(want * everything - w, 0))
            need = buy.sum() * (1 + cost) + more * (1 + FUND_COST)
            some = min(1, cash / need) if need > 0 else 0
            buy, more = buy * some, more * some
            w, au, cash, now = w + buy, au + more, cash - buy.sum() * (1 + cost) - more * (1 + FUND_COST), f
        if idle is not None:
            cash -= abs(cash - had) * PARK_COST
        out[k + 1], ref = opened * (w.sum() + cash + au) - 1, k + 1 if due else ref
        stopped = fallen(k + 1)
    return out


def numbers(x: np.ndarray) -> dict:
    """x: daily returns, one row per start day (each the average of two halves)."""
    nav, m = np.cumprod(1 + x, 1), x.mean(0)
    log = np.cumsum(np.log1p(x), 1)
    up = {name: round(float((log[:, h:] - log[:, :-h] > 0).mean() * 100)) for name, h in (("months", 21), ("years", 250)) if x.shape[1] > h}
    return {"a_year_pct": round(float(np.median(nav[:, -1] ** (250 / x.shape[1]) - 1) * 100), 1),
            "worst_fall_pct": round(float(np.median((nav / np.maximum.accumulate(nav, 1) - 1).min(1)) * 100), 1),
            "sharpe": round(float(m.mean() / m.std() * 250 ** .5), 2) if m.std() > 0 else 0.0, "in_profit_pct": up}


def beyond(y: np.ndarray, x: np.ndarray) -> tuple[float, float]:
    """What y earned that x does not explain: (points a year, t)."""
    X = np.c_[np.ones(len(x)), x]
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    return round(float(b[0] * 25000), 1), round(float(b[0] / np.sqrt(e.var() * np.linalg.inv(X.T @ X)[0, 0])), 1)


def study(t: Tables, starts: tuple = (0, 5), periods: list[tuple[str, str]] | None = None) -> dict:
    """Old rule against new rule; every start is the average of two halves 10 sessions apart."""
    runs = {n: np.array([(book(t, s, n == "new") + book(t, s + 10, n == "new")) / 2 for s in starts]) for n in ("old", "new")}
    first = str(t.dates[FIRST + max(starts) + 11])
    out = {}
    for a, b in periods or [(first, str(t.dates[-1]))]:
        g = (t.dates >= max(a, first)) & (t.dates <= b)
        o, n = runs["old"][:, g], runs["new"][:, g]
        points, tt = beyond(n.mean(0), o.mean(0))
        out[f"{max(a, first)} to {b}"] = {"old": numbers(o), "new": numbers(n), "beyond_the_old_rule": {"points_a_year": points, "t": tt}}
    return out


def tables(con: sqlite3.Connection) -> Tables:
    from .momentum import _panel, _wide, join_names, new_names
    nifty = pd.Series(dict(con.execute("SELECT date, close FROM index_bars WHERE name='Nifty 50' AND close>0 ORDER BY date").fetchall()), dtype=float)
    return Tables(*_wide(join_names(_panel(con), new_names(con))), nifty)


def main() -> None:
    import json
    from .config import path
    con = sqlite3.connect(f"file:{path('db')}?mode=ro", uri=True)
    print(json.dumps(study(tables(con)), indent=1))


if __name__ == "__main__":
    main()
