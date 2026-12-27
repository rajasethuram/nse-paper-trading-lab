"""Can Rs 1 lakh of day trades make a steady daily profit? Every rule here is fixed before looking at results.

Seven years of official NSE daily prices. A day trade is bought (or sold short) at or after the open and closed the
same day, so the day's open, high, low and close are enough to judge it. Signals use only what was known at the time:
yesterday's prices, and for gap rules the pre-open price that is public at 09:08.

Rules (N stocks, equal money, from the 100 most traded):
  gap_down_buy     biggest gap-downs, bought at the open (bounce)       gap_up_buy     biggest gap-ups (carry on)
  gap_up_short     biggest gap-ups, sold short (fade)                   gap_down_short biggest gap-downs (carry on)
  losers_buy       yesterday's biggest losers (bounce)                  winners_buy    yesterday's biggest winners
  winners_short    yesterday's biggest winners (fade)                   losers_short   yesterday's biggest losers
  strong_year_buy  the best 12-month performers, held only 09:15-close
  breakout_buy     buy when price passes open + 0.5 x yesterday's range breakdown_short  the same, downwards
each with no stop, and with a stop-loss 1% and 2% away (the two breakout rules only without a stop: daily prices
cannot show whether the stop or the entry came first).

Follow-up on the only family that survived, gap_up_short: 100 or 200 stocks, jump of at least 0-3%, stop none / 2% / 3%.
The setting is picked on the older 70% of days only, then judged on the newer 30% with fills 0, 0.1 and 0.2% worse.
TRIED counts every setting looked at, so the Deflated Sharpe judges the winner as the best of that many tries.

Rules that cannot flatter the result: if a day touched both the entry and the stop, the stop is assumed to have hit;
a gap past a price fills at the worse one; Zerodha charges and slippage are taken from the lab's own schedule.
Judged on the first 70% of days and, separately, on the last 30%, which play no part in choosing a rule.
"""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from . import charges as ch
from . import validation as v

CAPITAL, N, UNIVERSE = 100_000, 4, 100
TRIED = 60
STOPS = (None, 1.0, 2.0)
RULES = ("gap_down_buy", "gap_up_buy", "gap_up_short", "gap_down_short", "losers_buy", "winners_buy",
         "winners_short", "losers_short", "strong_year_buy", "breakout_buy", "breakdown_short")


def cost_pct(value: float) -> float:
    """Charges + slippage of one round trip, as a share of the position."""
    q = 100
    return ch.round_trip("equity_intraday", value / q, value / q, q).total / value \
        + 2 * ch.slippage_pct("equity_intraday") / 100


def frames(con: sqlite3.Connection) -> dict:
    df = pd.read_sql_query("SELECT symbol, date, open, high, low, close, prev_close, turnover FROM daily_bars "
                           "WHERE series='EQ' AND open>0 AND close>0 AND COALESCE(isin,'') NOT LIKE 'INF%' ORDER BY date", con)
    f = {c: df.pivot(index="date", columns="symbol", values=c)
         for c in ("open", "high", "low", "close", "prev_close", "turnover")}
    return f


def signals(f: dict) -> tuple[dict, pd.DataFrame]:
    """(score per rule: the N highest are traded, universe mask). Row d uses data up to d-1 plus d's open."""
    o, c, pc = f["open"], f["close"], f["prev_close"]
    liq = f["turnover"].rolling(60, min_periods=40).mean().shift(1)
    uni = (liq.rank(axis=1, ascending=False) <= UNIVERSE) & (c.shift(1) >= 20)
    day = (c / pc - 1)
    gap = (o / pc - 1)
    ok = gap.abs() < 0.18                               # a larger jump is a split or bonus, not a gap
    gap, prev = gap.where(ok), day.where(day.abs() < 0.21).shift(1)
    growth = (1 + day.where(day.abs() < 0.21)).fillna(1).cumprod()
    year = (growth.shift(21) / growth.shift(252) - 1).where(c.shift(252).notna())
    rng = ((f["high"] - f["low"]) / c).shift(1).where(ok)
    s = {"gap_down_buy": -gap, "gap_up_buy": gap, "gap_up_short": gap, "gap_down_short": -gap,
         "losers_buy": -prev, "winners_buy": prev, "winners_short": prev, "losers_short": -prev,
         "strong_year_buy": year, "breakout_buy": rng, "breakdown_short": rng}
    return {k: x.where(uni & ok) for k, x in s.items()}, uni


def trade_returns(rule: str, stop: float | None, f: dict) -> pd.DataFrame:
    """Gross return of the trade in every stock on every day (NaN = no entry)."""
    o, h, l, c = f["open"], f["high"], f["low"], f["close"]
    short = rule.endswith("_short")
    entry = o
    if rule in ("breakout_buy", "breakdown_short"):
        k = 0.5 * (h - l).shift(1)
        entry = (o - k).where(l <= o - k) if short else (o + k).where(h >= o + k)
    r = (entry - c) / entry if short else c / entry - 1
    if stop:
        hit = (h >= entry * (1 + stop / 100)) if short else (l <= entry * (1 - stop / 100))
        r = r.mask(hit & entry.notna(), -stop / 100)
    return r


def daily_pnl(score: pd.DataFrame, ret: pd.DataFrame, n: int = N) -> pd.Series:
    """Net rupees a day on CAPITAL: n equal positions; a slot whose entry never came stays in cash."""
    top = score.rank(axis=1, ascending=False, method="first") <= n
    size = CAPITAL / n
    return ((ret - cost_pct(size)) * size).where(top).sum(axis=1)[score.notna().sum(axis=1) >= n]


def describe(p: pd.Series) -> dict:
    eq = p.cumsum()
    mon = p.groupby(p.index.str[:7]).sum()
    return {"days": len(p), "avg_day": round(p.mean(), 1), "green_days_pct": round((p > 0).mean() * 100, 1),
            "days_100_pct": round((p >= 100).mean() * 100, 1), "days_500_pct": round((p >= 500).mean() * 100, 1),
            "worst_day": round(p.min()), "worst_fall": round((eq - eq.cummax()).min()),
            "green_months_pct": round((mon > 0).mean() * 100, 1),
            "t": round(p.mean() / p.std() * np.sqrt(len(p)), 2) if p.std() > 0 else 0.0}


def study(f: dict) -> dict:
    sc, _ = signals(f)
    runs = {}
    for rule in RULES:
        for stop in STOPS if not rule.startswith("break") else (None,):
            runs[f"{rule}{f' stop {stop:g}%' if stop else ''}"] = daily_pnl(sc[rule], trade_returns(rule, stop, f))
    tab = pd.DataFrame(runs).dropna()
    cut = int(len(tab) * 0.7)
    out = {}
    for k in tab:
        old, new = tab[k].iloc[:cut], tab[k].iloc[cut:]
        d = v.dsr(tab[k].to_numpy(), n_trials=TRIED)
        passed = old.mean() > 0 and new.mean() > 0 and (d["dsr"] or 0) >= 0.95
        out[k] = {"older": describe(old), "newer": describe(new), "all": describe(tab[k]), "dsr": d["dsr"],
                  "last_year_avg_day": round(tab[k].iloc[-250:].mean(), 1),
                  "verdict": "failed" if not passed else "passed"
                  if describe(new)["t"] >= 2 and tab[k].iloc[-250:].mean() > 0 else "fading"}
    return {"from": tab.index[0], "to": tab.index[-1], "capital": CAPITAL, "positions": N, "tried": len(runs),
            "cost_per_trade_pct": round(cost_pct(CAPITAL / N) * 100, 3), "rules": out}


def gap_short(f: dict, universe: int, min_gap: float, stop: float | None, extra_pct: float = 0.0) -> pd.Series:
    """Daily net rupees of shorting the N biggest opening jumps. extra_pct: fills this much worse than the open."""
    o, h, l, c, pc = f["open"], f["high"], f["low"], f["close"], f["prev_close"]
    liq = f["turnover"].rolling(60, min_periods=40).mean().shift(1).rank(axis=1, ascending=False)
    gap = (o / pc - 1).where((liq <= universe) & (c.shift(1) >= 20))
    gap = gap.where(gap.abs() < 0.18)
    ret = (o - c) / o
    if stop:
        ret = ret.mask(h >= o * (1 + stop / 100), -stop / 100)
    locked = (h == l) | ((c >= h * 0.9999) & (c / pc - 1 > 0.095))       # shut at the upper circuit: cannot buy back
    ret = ret.where(~(locked & (ret < 0)), ret - 0.02)
    top = gap.where(gap >= min_gap / 100).rank(axis=1, ascending=False, method="first") <= N
    size = CAPITAL / N
    return ((ret - cost_pct(size) - extra_pct / 100) * size).where(top).sum(axis=1)[gap.notna().sum(axis=1) > 20]


def follow_up(f: dict) -> dict:
    grid = {(u, g, s): gap_short(f, u, g, s) for u in (100, 200) for g in (0, 1, 2, 3) for s in (None, 2.0, 3.0)}
    cut = int(len(next(iter(grid.values()))) * 0.7)
    best = max((k for k in grid if k[2]), key=lambda k: grid[k].iloc[:cut].mean())       # the owner wants a stop-loss
    out = {"picked_on_older_days": {"universe": best[0], "min_gap_pct": best[1], "stop_pct": best[2]},
           "settings_profitable_older": sum(p.iloc[:cut].mean() > 0 for p in grid.values()),
           "settings_profitable_newer": sum(p.iloc[cut:].mean() > 0 for p in grid.values()), "settings": len(grid), "fills": {}}
    for x in (0.0, 0.1, 0.2):
        p = gap_short(f, *best, x)
        y = p.groupby(p.index.str[:4])
        out["fills"][f"{x:g}% worse"] = {"older": describe(p.iloc[:cut]), "newer": describe(p.iloc[cut:]), "all": describe(p),
                                         "dsr": v.dsr(p.to_numpy(), n_trials=TRIED)["dsr"],
                                         "avg_day_by_year": y.mean().round().astype(int).to_dict()}
    out["newer_from"] = p.index[cut]
    return out
