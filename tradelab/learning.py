"""Setup scorecard: is each setup earning its keep after costs?

Judgement rules (product outline): a setup needs >= 30 closed trades before it is judged.
- disabled: expectancy (mean net R) < 0 after 30+ trades
- promoted: mean net R > 0 and t-stat >= 3.0 (Harvey-Liu-Zhu hurdle) after 30+ trades
- learning: fewer than 30 trades
Every setup variant tried is counted (multiple-testing honesty).
"""
from __future__ import annotations

import json
import math
import sqlite3

import pandas as pd

from .db import kv_get, kv_set

MIN_TRADES = 30
T_HURDLE = 3.0


def setup_stats(con: sqlite3.Connection) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT setup, style, r_net, r_gross, net_pnl, exit_time FROM trades "
                           "WHERE status='closed' ORDER BY exit_time", con)
    rows = []
    for setup, g in df.groupby("setup"):
        r = g["r_net"].dropna()
        n = len(r)
        mean = r.mean() if n else 0.0
        sd = r.std(ddof=1) if n > 1 else 0.0
        t = mean / (sd / math.sqrt(n)) if n > 1 and sd > 0 else 0.0
        eq = g["net_pnl"].cumsum()
        dd = (eq - eq.cummax()).min() if n else 0.0
        wins = (r > 0).sum()
        status = "learning"
        if n >= MIN_TRADES:
            status = "disabled" if mean < 0 else ("promoted" if t >= T_HURDLE else "active")
        from . import validation as v
        n_trials = max(df["setup"].nunique(), 1)
        d = v.dsr(r.to_numpy(), n_trials) if n >= 3 else {"psr0": None, "dsr": None}
        avg_win = r[r > 0].mean() if wins else 0.0
        avg_loss = -r[r <= 0].mean() if n - wins else 0.0
        k = v.kelly(wins / n, avg_win, avg_loss) if n and avg_loss else {"half_kelly": None}
        rows.append({"setup": setup, "style": g["style"].iloc[0], "trades": n,
                     "psr": d["psr0"], "dsr": d["dsr"], "half_kelly": k["half_kelly"],
                     "win_rate": round(wins / n * 100, 1) if n else 0.0,
                     "avg_r_net": round(mean, 3), "avg_r_gross": round(g["r_gross"].mean(), 3) if n else 0.0,
                     "net_pnl": round(g["net_pnl"].sum(), 2), "max_drawdown": round(dd, 2),
                     "t_stat": round(t, 2), "status": status})
    return pd.DataFrame(rows)


def update_statuses(con: sqlite3.Connection) -> dict:
    stats = setup_stats(con)
    status = {r.setup: r.status for r in stats.itertuples()}
    old = json.loads(kv_get(con, "setup_status", "{}"))
    kv_set(con, "setup_status", json.dumps(status))
    return {k: (old.get(k), v) for k, v in status.items() if old.get(k) != v}


def is_enabled(con: sqlite3.Connection, setup: str) -> bool:
    return json.loads(kv_get(con, "setup_status", "{}")).get(setup) != "disabled"
