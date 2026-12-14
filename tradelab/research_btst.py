"""BTST test (buy today, sell tomorrow) on ~60 days of 5-minute bars - research only, nothing here trades.

Candidate: at 13:00, a stock that passes the intraday buy rules - Nifty up since the open, and the stock
stronger than Nifty since the open by more than strength_margin_pct points. Buy at the 13:00 bar's open
(+ delivery slippage). Sell next session at its open, or (variant) at the 10:00 price. No overnight stop.
Size: one intraday-sized position (max_position_pct of the intraday book). Charges: equity_delivery.
Max 5 a day (strongest first). Older 70% / newer 30% of days. Luck check: random stocks at 13:00, same count.
"""
from __future__ import annotations

import json
from datetime import datetime

import numpy as np
import pandas as pd

from . import charges as ch
from . import risk
from .config import settings
from .db import kv_set


def _price_at(day: pd.DataFrame, hhmm: str) -> float | None:
    x = day[day["dt"].dt.strftime("%H:%M") >= hhmm]
    return float(x["open"].iloc[0]) if len(x) else None


def _move(day: pd.DataFrame, hhmm: str) -> float | None:
    x = day[day["dt"].dt.strftime("%H:%M") < hhmm]
    return (float(x["close"].iloc[-1]) / float(x["open"].iloc[0]) - 1) * 100 if len(x) else None


def _stats(p: np.ndarray, ndays: int) -> dict:
    if not len(p):
        return {"trades": 0}
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    return {"trades": int(len(p)), "win_pct": round(float((p > 0).mean() * 100), 1),
            "pf": round(float(g / l), 2) if l > 0 else None, "net": round(float(p.sum()), 0),
            "per_day": round(float(p.sum() / max(ndays, 1)), 0)}


def run(con, n_symbols: int = 60, per_day: int = 5, seed: int = 0) -> dict:
    from . import backtest_intraday as bi
    from .engine import watchlist
    from .paper import _slip
    ic = settings().get("intraday", {})
    margin = float(ic.get("strength_margin_pct", 0.75))
    notional = risk.book_start("intraday") * float(settings()["account"].get("max_position_pct", 10)) / 100
    nifty = bi.fetch_5m("NIFTY 50", max_age_hours=24 * 30)
    if nifty.empty:
        return {"error": "no NIFTY 5-minute history"}
    days = sorted(set(nifty["dt"].dt.date))
    nmove = {d: _move(bi._day(nifty, d), "13:00") for d in days}
    rows = []
    for sym in watchlist(con, n_symbols):
        df = bi.fetch_5m(sym, max_age_hours=24 * 30)
        if df.empty:
            continue
        for k in range(len(days) - 1):
            d, nxt = days[k], days[k + 1]
            day, tom = bi._day(df, d), bi._day(df, nxt)
            if len(day) < 40 or len(tom) < 10 or nmove[d] is None:
                continue
            sm, buy = _move(day, "13:00"), _price_at(day, "13:00")
            if sm is None or not buy:
                continue
            e = _slip(buy, "equity_delivery", "BUY")
            qty = int(notional // e)
            if qty <= 0:
                continue
            r = {"date": d.isoformat(), "symbol": sym, "stock_move": sm, "nifty_move": nmove[d]}
            for name, hhmm in (("open", "09:15"), ("10am", "10:00")):
                px = _price_at(tom, hhmm)
                if px is None:
                    r[name] = np.nan
                    continue
                x = _slip(px, "equity_delivery", "SELL")
                r[name] = (x - e) * qty - ch.round_trip("equity_delivery", e, x, qty).total
            rows.append(r)
    t = pd.DataFrame(rows).dropna()
    if t.empty:
        return {"error": "no rows"}
    t["edge"] = t["stock_move"] - t["nifty_move"]
    rule = t[(t["nifty_move"] > 0) & (t["edge"] > margin)]
    rule = rule.sort_values("edge", ascending=False).groupby("date").head(per_day)
    dates = sorted(t["date"].unique())
    split = dates[int(len(dates) * 0.7)]
    rng = np.random.default_rng(seed)
    res = {"split_date": split, "days": [dates[0], dates[-1], len(dates)], "notional": notional, "exits": {},
           "run_at": datetime.now().isoformat(timespec="seconds")}
    for col in ("open", "10am"):
        out = {}
        for half, sel, pool in (("older", rule["date"] < split, t[t["date"] < split]),
                                ("newer", rule["date"] >= split, t[t["date"] >= split])):
            x = rule[sel]
            nd = len([d for d in dates if (d < split) == (half == "older")])
            s = _stats(x[col].to_numpy(), nd)
            if len(x):
                sims = [rng.choice(pool[col].to_numpy(), len(x), replace=False).sum() for _ in range(2000)]
                s["random_beats_rule_pct"] = round(float(np.mean(np.array(sims) >= x[col].sum()) * 100), 1)
            s["all_stocks_13h"] = _stats(pool[col].to_numpy(), nd)
            out[half] = s
        res["exits"][col] = out
    kv_set(con, "btst_backtest", json.dumps(res))
    return res


if __name__ == "__main__":
    from .db import session
    with session() as c:
        r = run(c)
    for col, halves in r.get("exits", {}).items():
        for half, x in halves.items():
            print(col, half, {k: v for k, v in x.items() if k != "all_stocks_13h"})
