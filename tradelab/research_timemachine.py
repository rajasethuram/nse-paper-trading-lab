"""Time Machine check (idea from the open-source "day-trader-skill", rebuilt for this lab).

Before taking a trade, look back at THIS stock's own past days: every earlier day the SAME method fired on
the SAME stock. If it fired often enough and lost money overall, skip today's trade. Each stock is judged by
its own history instead of one rule for all.

Fair test (walk-forward): for a trade on day D, only trades from days before D count. Nothing from the future.
We compare "take every signal" with "take only signals whose own history is not losing", on:
  - India: the lab's ~120 F&O stocks, Yahoo 5-minute bars (about 60 days), full Indian intraday charges
  - US:    60 large, liquid US stocks + SPY, Yahoo 5-minute bars (about 60 days), US costs
            (no brokerage, 0.02% slippage + SEC/FINRA fees about 0.003% on sells)
The same setup code runs for both. For the US, clock times are shifted by -15 minutes so the US open
(09:30 New York) lands on the Indian open (09:15) and the same 15-minute opening range, entry window and
flat-by rules apply.

Rule from the lab: profit factor >= 1.10 in BOTH the first 70% and the last 30% of days, else it fails.
Paper trading research only.
"""
from __future__ import annotations

import json
import os
import time as _time
from datetime import date, datetime, time
from urllib.parse import quote

import httpx
import pandas as pd

from . import backtest_intraday as bt
from . import risk
from .config import path
from .market import flat_by
from .paper import _slip
from .setups import intraday as intra

US = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO", "NFLX", "JPM", "BAC", "WFC", "C",
      "GS", "MS", "XOM", "CVX", "UNH", "LLY", "JNJ", "PFE", "MRK", "ABBV", "KO", "PEP", "WMT", "COST", "HD", "LOW",
      "DIS", "NKE", "MCD", "SBUX", "BA", "CAT", "GE", "INTC", "CSCO", "ORCL", "CRM", "ADBE", "QCOM", "MU", "PYPL",
      "UBER", "SHOP", "COIN", "PLTR", "SOFI", "F", "GM", "T", "VZ", "PLUG", "RIVN", "SNAP", "MARA", "SMCI", "ARM"]
MIN_HISTORY = 4          # need at least this many earlier fires of the same method on the same stock


# ------------------------------------------------------------------ US data

def fetch_us_5m(symbol: str, max_age_hours: float = 12) -> pd.DataFrame:
    """About 60 days of US 5-minute bars. dt = New York time shifted -15 min (09:30 NY -> 09:15)."""
    f = path("cache_dir") / "yahoo5m_us" / f"{symbol}.csv.gz"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and _time.time() - f.stat().st_mtime < max_age_hours * 3600:
        return pd.read_csv(f, parse_dates=["dt"])
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}"
    try:
        r = httpx.get(url, params={"interval": "5m", "range": "60d"}, headers=bt.UA, timeout=30)
        j = r.json()["chart"]["result"][0]
        q = j["indicators"]["quote"][0]
        ny = pd.to_datetime(j["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None)
        df = pd.DataFrame({"dt": ny - pd.Timedelta(minutes=15), "open": q["open"], "high": q["high"],
                           "low": q["low"], "close": q["close"], "volume": q["volume"]}
                          ).dropna(subset=["open", "high", "low", "close"])
        df["volume"] = df["volume"].fillna(0)
    except Exception:  # noqa: BLE001
        return pd.read_csv(f, parse_dates=["dt"]) if f.exists() else pd.DataFrame()
    df.to_csv(f, index=False)
    _time.sleep(0.4)
    return df


def _us_cost(entry: float, exit_: float, qty: int) -> float:
    return exit_ * qty * 0.00003            # SEC + FINRA fees on the sell (slippage is in the prices)


def run_us(progress=None) -> list[dict]:
    idx = fetch_us_5m("SPY")
    if idx.empty:
        return []
    days = sorted(set(idx["dt"].dt.date))
    cap = 100000.0
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0,
                        entries_today=0)
    fb_t = flat_by(False)
    trades = []
    for k, sym in enumerate(US):
        if progress:
            progress(k, len(US), sym)
        df = fetch_us_5m(sym)
        if df.empty:
            continue
        prev_low = None
        for d in days:
            bars = bt._day(df, d)
            nb = bt._day(idx, d)
            if len(bars) < 20 or len(nb) < 20:
                continue
            sigs = [intra.orb15(sym, bars), intra.vwap_pullback(sym, bars, nb),
                    intra.candle_support(sym, bars, prev_low)]
            prev_low = float(bars["low"].min())
            fb = pd.Timestamp(datetime.combine(d, fb_t))
            for s in filter(None, sigs):
                end = pd.Timestamp(s.plan["signal_bar_end"])
                nxt = bars[bars["dt"] >= end]
                if nxt.empty:
                    continue
                entry_dt = nxt["dt"].iloc[0]
                entry = round(float(nxt["open"].iloc[0]) * 1.0002, 2)
                if entry <= s.stop:
                    continue
                qty = risk.size(s, entry, acct)
                if qty <= 0:
                    continue
                raw_exit, reason = bt._exit(s, entry, entry_dt, bars, fb)
                if raw_exit is None:
                    continue
                exit_ = raw_exit * 0.9998
                pnl = (exit_ - entry) * qty - _us_cost(entry, exit_, qty)
                trades.append({"date": d.isoformat(), "symbol": sym, "setup": s.setup, "entry_dt": str(entry_dt),
                               "pnl": round(pnl, 2), "reason": reason})
    return trades


def run_india(con, progress=None) -> list[dict]:
    os.environ.setdefault("TRADELAB_OFFLINE", "1")      # use the cached bars, no new downloads
    res = bt.run(con, n_symbols=150, progress=progress, save=False)
    return [{k: t[k] for k in ("date", "symbol", "setup", "entry_dt", "pnl", "reason")} for t in res.get("_trades", [])]


# ------------------------------------------------------------------ the Time Machine gate

def gate(trades: list[dict], min_history: int = MIN_HISTORY) -> list[dict]:
    """Mark each trade: would the Time Machine have allowed it? Uses only earlier days of the same stock+method."""
    out = []
    hist: dict[tuple, list[float]] = {}
    for t in sorted(trades, key=lambda x: x["entry_dt"]):
        key = (t["symbol"], t["setup"])
        past = [p for p in hist.get(key, [])]
        allowed = len(past) < min_history or sum(past) > 0
        out.append({**t, "allowed": allowed, "history_n": len(past),
                    "history_win": round(sum(p > 0 for p in past) / len(past), 2) if past else None})
        hist.setdefault(key, []).append(t["pnl"])           # added AFTER the decision: no peeking
    return out


def stats(rows: list[dict]) -> dict:
    if not rows:
        return {"trades": 0}
    p = pd.Series([r["pnl"] for r in rows])
    win, loss = p[p > 0].sum(), -p[p <= 0].sum()
    days = sorted({r["date"] for r in rows})
    return {"trades": len(p), "win_rate": round((p > 0).mean() * 100, 1), "net": round(p.sum()),
            "pf": round(win / loss, 2) if loss else None, "per_day": round(p.sum() / max(len(days), 1))}


def halves(rows: list[dict]) -> dict:
    days = sorted({r["date"] for r in rows})
    if not days:
        return {}
    cut = days[int(len(days) * 0.7)]
    a = [r for r in rows if r["date"] < cut]
    b = [r for r in rows if r["date"] >= cut]
    sa, sb = stats(a), stats(b)
    ok = all((s.get("pf") or 0) >= 1.10 and s.get("trades", 0) >= 20 for s in (sa, sb))
    return {"first_70": sa, "last_30": sb, "passes": ok}


def report(trades: list[dict]) -> dict:
    g = gate(trades)
    out = {}
    for name, rows in (("all", g), ("before_1130", [r for r in g if r["entry_dt"][11:16] < "11:30"])):
        took = [r for r in rows if r["allowed"]]
        out[name] = {"every_signal": {**stats(rows), **halves(rows)},
                     "time_machine": {**stats(took), **halves(took)},
                     "skipped": stats([r for r in rows if not r["allowed"]])}
    by_setup = {}
    for s in sorted({r["setup"] for r in g}):
        rows = [r for r in g if r["setup"] == s]
        by_setup[s] = {"every_signal": stats(rows), "time_machine": stats([r for r in rows if r["allowed"]])}
    out["by_setup"] = by_setup
    return out


def main():
    from .db import connect
    con = connect()
    res = {"run_at": datetime.now().isoformat(timespec="seconds")}
    india = run_india(con)
    res["india"] = report(india)
    us = run_us()
    res["us"] = report(us)
    f = path("cache_dir") / "research_timemachine.json"
    f.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
