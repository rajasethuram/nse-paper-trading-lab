"""When should the swing book trade: at the open or at the close?

  python -m tradelab.research_buy_time            (a computer with several years of prices)

The book decides at one session's close and trades in the next session, so it can choose its moment:
  open         sell and buy at the open (the rule until 29 December 2026)
  close        sell and buy at the close
  open/close   sell at the open, buy at the close (the rule since then, momentum_book.BUY_AT_CLOSE)
Same stocks and the same charges on every traded rupee, for each of the 21 possible start days, so no lucky calendar decides.
Research only. Results: research/buy_at_the_close_2026-12-29.md
"""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from .research_edge import COST_PER_SIDE, TOP, UNIVERSE

WAYS = ("open", "close", "open/close")
CYCLE, FIRST = 21, 260


def picks(ret: pd.DataFrame, turn: pd.DataFrame, cls: pd.DataFrame, top: int = TOP) -> dict[int, np.ndarray]:
    """Column numbers of the strongest stocks (12-month growth without the last month) at every session's close."""
    growth, close, money, out = (1 + ret).cumprod().to_numpy(), cls.to_numpy(), turn.rolling(126, min_periods=100).mean().to_numpy(), {}
    for k in range(FIRST, len(ret) - 1):
        ok = np.isfinite(close[k]) & np.isfinite(close[k - 252]) & (close[k] >= 20) & np.isfinite(money[k])
        big = np.argsort(-np.where(ok, money[k], -1))[:UNIVERSE]
        big = big[ok[big]]
        out[k] = big[np.argsort(-(growth[k - 21, big] / growth[k - 252, big]))][:top]
    return out


def night_and_day(ret: pd.DataFrame, opn: pd.DataFrame, cls: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Each session's move cut in two: from the close before to the open, and from the open to the close. Splits are already out of ret."""
    r = ret.fillna(0).to_numpy()
    night = opn.to_numpy() / (cls.to_numpy() / (1 + r))
    night = np.where(np.isfinite(night) & (np.abs(night - 1) < .3), night, 1)
    return night, (1 + r) / night


def book(way: str, start: int, chosen: dict, r: np.ndarray, night: np.ndarray, day: np.ndarray, top: int = TOP) -> np.ndarray:
    """Daily returns of one book that decides at session FIRST + start and then every CYCLE sessions."""
    out, w, cash = np.zeros(len(r)), np.zeros(r.shape[1]), 1.0                      # w and cash: money in each stock and unused, any scale
    for k in range(FIRST + start, len(r) - 1):
        if (k - FIRST - start) % CYCLE:
            new = w * (1 + r[k + 1])
            out[k + 1], w = (new.sum() + cash) / (w.sum() + cash) - 1, new
            continue
        want = np.zeros(r.shape[1])
        want[chosen[k]] = 1 / top
        share = w / (w.sum() + cash)
        held = share * night[k + 1]
        opened = held.sum() + 1 - share.sum()                                       # the book at the open, 1 = the close before
        held = held / opened
        if way == "open":
            grown = want * day[k + 1]
            end = (1 - np.abs(want - held).sum() * COST_PER_SIDE) * (grown.sum() + 1 - want.sum())
            w = grown
        else:
            part = held if way == "close" else np.minimum(held, want)               # still held during the day
            grown = part * day[k + 1]
            value = grown.sum() + 1 - part.sum()
            end = (1 - (held - part).sum() * COST_PER_SIDE) * value * (1 - np.abs(want - grown / value).sum() * COST_PER_SIDE)
            w = want
        out[k + 1], cash = opened * end - 1, 1 - want.sum()
    return out


def compare(ret: pd.DataFrame, turn: pd.DataFrame, opn: pd.DataFrame, cls: pd.DataFrame, top: int = TOP, starts: range = range(CYCLE)) -> dict:
    ret = ret.fillna(0)
    chosen, (night, day), r = picks(ret, turn, cls, top), night_and_day(ret, opn, cls), ret.to_numpy()
    dates, first = np.array(ret.index), FIRST + CYCLE
    runs = {w: np.array([book(w, s, chosen, r, night, day, top)[first:] for s in starts]) for w in WAYS}
    years = pd.Series(dates[first:]).str[:4].to_numpy()
    yearly = {w: (np.prod(1 + x, axis=1) ** (250 / x.shape[1]) - 1) * 100 for w, x in runs.items()}
    out = {"from": str(dates[first]), "to": str(dates[-1]), "ways": {}}
    for w, x in runs.items():
        d = x.mean(0) - runs["open"].mean(0)
        out["ways"][w] = {"a_year_pct": round(float(yearly[w].mean()), 1), "points_better": round(float((yearly[w] - yearly["open"]).mean()), 2),
                          "starts_better": int((yearly[w] > yearly["open"]).sum()), "t": round(float(d.mean() / d.std() * np.sqrt(len(d))), 1) if d.std() > 0 else 0.0,
                          "by_year": {y: round(float(d[years == y].sum() * 100), 1) for y in np.unique(years)}}
    new = pd.Series({dates[k + 1]: (day[k + 1][[i for i in chosen[k] if i not in set(chosen[k - CYCLE])]] - 1).mean() * 100
                     for k in chosen if k - CYCLE in chosen and set(chosen[k]) - set(chosen[k - CYCLE])})
    out["new_stocks_open_to_close_pct"] = {"mean": round(float(new.mean()), 3), "by_year": new.groupby(new.index.str[:4]).mean().round(2).to_dict()}
    return out


def main() -> None:
    from .config import path
    from .momentum import _panel, _wide
    con = sqlite3.connect(f"file:{path('db')}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    ret, turn, opn, cls = _wide(_panel(con))
    print(json.dumps(compare(ret, turn, opn, cls), indent=1))


if __name__ == "__main__":
    main()
