"""Varsity momentum portfolio (Module 10, chapter 16).

Universe: top 200 NSE stocks by 6-month average traded value (proxy for the 150-200 large-cap list).
Rank by 12-month return on split/bonus-adjusted closes; hold the top 10 equal-weight; decide at the month-end
close, buy at the next session's open (first trading day of the month); rebalance monthly.
Costs: delivery round trip ~0.25% of turnover (brokerage 0 + STT 0.1% each side + exchange/stamp/GST), on the
part of the book that changes.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date

import numpy as np
import pandas as pd

from . import validation as v
from .data.corp_actions import factors, fix_prev_close

UNIVERSE = 200
COST_PER_SIDE = 0.00125


def _panel(con: sqlite3.Connection, start: str | None = None, symbols: list[str] | None = None) -> pd.DataFrame:
    q = ("SELECT symbol, date, open, close, prev_close, turnover, volume FROM daily_bars WHERE series='EQ' "
         "AND (isin IS NULL OR isin NOT LIKE 'INF%')"
         + (" AND date>=?" if start else "") + (f" AND symbol IN ({','.join('?' * len(symbols))})" if symbols else "") + " ORDER BY symbol, date")
    df = pd.read_sql_query(q, con, params=([start] if start else []) + list(symbols or []))
    df = fix_prev_close(df, factors(con))
    df["ret"] = (df["close"] / df["prev_close"] - 1).where(df["prev_close"] > 0).fillna(0)
    hidden = (df["open"] < 0.75 * df["prev_close"]) & (df["close"] < 0.85 * df["prev_close"])      # no stock may open that low: a demerger, rights issue or
    df.loc[hidden, "ret"] = 0.0                                                                   # unlisted split (momentum_book.GAP), no gain and no loss
    crash = (df["ret"] < -0.4) & (df["open"] > 0.8 * df["prev_close"]) & (df["turnover"] < 0.85 * df["prev_close"] * df["volume"])   # momentum_book.crashed
    df.loc[(df["ret"].abs() > 0.4) & ~crash, "ret"] = 0.0          # other unexplained jumps are splits or data errors, not returns
    return df.drop(columns="volume")


def new_names(con: sqlite3.Connection, upto: str = "9999", since: str = "0") -> dict[str, tuple[str, str]]:
    """{old symbol: (new symbol, its first day)} of companies that changed their symbol. The ISIN stays the same and the new symbol was not used before."""
    x = con.execute("SELECT symbol, isin, MIN(date), MAX(date) FROM daily_bars WHERE isin<>'' AND isin NOT LIKE 'INF%' AND date>=? AND date<=? "
                    "GROUP BY symbol, isin ORDER BY 3", (since, upto)).fetchall()
    first: dict = {}
    by_isin: dict = {}
    for s, i, a, b in x:
        first.setdefault(s, a)
        by_isin.setdefault(i, []).append((s, a, b))
    out: dict = {}
    for rows in by_isin.values():
        for (old, _, last), (new, start, _) in zip(rows, rows[1:]):
            if old != new and last < start == first[new]:
                out.setdefault(old, (new, start))
    return out


def join_names(df: pd.DataFrame, new: dict[str, tuple[str, str]]) -> pd.DataFrame:
    """A company that changed its symbol keeps its history: the old rows get the new symbol. Otherwise it would count as a new company for a year."""
    df, name, start = df.copy(), {k: v[0] for k, v in new.items()}, {k: v[1] for k, v in new.items()}
    for _ in range(5):                                                       # A became B, later C
        old = df.loc[df["symbol"].isin(list(new)), ["symbol", "date"]]
        old = old[old["date"] < old["symbol"].map(start)] if len(old) else old
        if old.empty:
            break
        df.loc[old.index, "symbol"] = old["symbol"].map(name)
    return df.drop_duplicates(["symbol", "date"], keep="last")


def _wide(df: pd.DataFrame):
    ret = df.pivot(index="date", columns="symbol", values="ret").sort_index()
    turn = df.pivot(index="date", columns="symbol", values="turnover").sort_index()
    opn = df.pivot(index="date", columns="symbol", values="open").sort_index()
    cls = df.pivot(index="date", columns="symbol", values="close").sort_index()
    return ret, turn, opn, cls


def backtest(con: sqlite3.Connection, lookback: int = 250, top: int = 10, start: str | None = None) -> dict:
    df = _panel(con, start)
    ret, turn, opn, cls = _wide(df)
    dates = list(ret.index)
    month_end = [d for i, d in enumerate(dates[:-1]) if d[:7] != dates[i + 1][:7]]
    growth = (1 + ret).cumprod()
    nav, hold, rows = 1.0, pd.Series(dtype=float), []
    navs = []
    for i, me in enumerate(month_end):
        k = dates.index(me)
        if k < lookback:
            continue
        liq = turn.iloc[max(0, k - 125):k + 1].mean().nlargest(UNIVERSE).index
        g = growth.loc[me, liq] / growth.iloc[k - lookback][liq] - 1
        picks = g.dropna().nlargest(top).index
        new = pd.Series(1.0 / len(picks), index=picks)
        turnover = (new.subtract(hold, fill_value=0).abs().sum()) if len(hold) else 1.0
        nav *= 1 - turnover * COST_PER_SIDE
        # hold from next session's open to the next month end close
        k1 = k + 1
        k2 = dates.index(month_end[i + 1]) if i + 1 < len(month_end) else len(dates) - 1
        if k1 > k2:
            break
        first = cls.iloc[k1][picks] / opn.iloc[k1][picks]              # open -> close of the first day
        rest = (1 + ret.iloc[k1 + 1:k2 + 1][picks]).prod() if k2 > k1 else 1.0
        period = float((new * (first * rest - 1)).fillna(0).sum())
        nav *= 1 + period
        navs.append({"month": dates[k2][:7], "nav": nav, "ret": period, "picks": list(picks)})
        hold = new
    if not navs:
        return {"error": "not enough history (needs 12+ months)"}
    m = pd.DataFrame(navs)
    years = len(m) / 12
    dd = (m["nav"] / m["nav"].cummax() - 1).min()
    return {"lookback": lookback, "top": top, "months": len(m), "cagr_pct": round((nav ** (1 / years) - 1) * 100, 2),
            "max_dd_pct": round(dd * 100, 2), "monthly": m, "sharpe_monthly": round(v.sharpe(m["ret"]), 3)}


def research(con: sqlite3.Connection) -> dict:
    """The recipe plus its variants (lookback 6/12 months x top 5/10/12), with DSR and PBO across all tried."""
    variants = {}
    for lb in (125, 250):
        for top in (5, 10, 12):
            r = backtest(con, lb, top)
            if "error" not in r:
                variants[f"lb{lb}_top{top}"] = r
    if not variants:
        return {"error": "not enough history"}
    rets = pd.DataFrame({k: r["monthly"].set_index("month")["ret"] for k, r in variants.items()})
    nifty = pd.read_sql_query("SELECT date, close FROM index_bars WHERE name='Nifty 50' ORDER BY date", con)
    nifty["month"] = nifty["date"].str[:7]
    nm = nifty.groupby("month")["close"].last().pct_change()
    main = variants.get("lb250_top10") or next(iter(variants.values()))
    srs = [v.sharpe(rets[c]) for c in rets]
    d = v.dsr(main["monthly"]["ret"].to_numpy(), n_trials=len(variants), var_sr=float(np.var(srs)) or None)
    p = v.pbo(rets, n_splits=8) if len(rets) >= 16 else {"error": "too few months for PBO"}
    summary = [{"variant": k, "cagr_pct": r["cagr_pct"], "max_dd_pct": r["max_dd_pct"], "months": r["months"],
                "sharpe_monthly": r["sharpe_monthly"]} for k, r in variants.items()]
    nifty_cagr = None
    common = nm.reindex(main["monthly"]["month"]).dropna()
    if len(common):
        nifty_cagr = round(((1 + common).prod() ** (12 / len(common)) - 1) * 100, 2)
    return {"variants": summary, "main": "lb250_top10 (Varsity recipe)", "nifty_cagr_pct_same_months": nifty_cagr,
            "dsr": d, "pbo": p, "latest_picks": main["monthly"]["picks"].iloc[-1],
            "equity_curve": main["monthly"][["month", "nav"]].round(4).to_dict("records")}


def current_picks(con: sqlite3.Connection, asof: str | None = None, lookback: int = 250, top: int = 10) -> list[dict]:
    df = _panel(con)
    ret, turn, _, cls = _wide(df)
    if ret.empty:
        return []
    asof = asof or ret.index[-1]
    k = list(ret.index).index(asof)
    if k < lookback:
        return []                                # not a year of prices on this device yet
    growth = (1 + ret).cumprod()
    liq = turn.iloc[max(0, k - 125):k + 1].mean().nlargest(UNIVERSE).index
    g = (growth.loc[asof, liq] / growth.iloc[k - lookback][liq] - 1).dropna().nlargest(top)
    return [{"rank": i + 1, "symbol": s, "ret_12m_pct": round(x * 100, 1), "close": float(cls.loc[asof, s]),
             "weight_pct": round(100 / top, 1)} for i, (s, x) in enumerate(g.items())]


def save_research(con: sqlite3.Connection, res: dict) -> None:
    from .db import kv_set
    kv_set(con, "momentum_research", json.dumps(res, default=str))
