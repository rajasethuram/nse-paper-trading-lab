"""Past-data test of the intraday setups ("try to kill it" before trusting it).

Data: Yahoo Finance 5-minute bars, about 60 trading days, for the most liquid F&O stocks and NIFTY 50
(personal use, fetched politely and cached). Our live engine uses 1-minute bars; on 5-minute bars the stop
is checked before the target inside a bar, so results lean cautious.

For every day and stock: the same setup functions the live engine runs, the same entry (open of the first
bar after the signal bar), the same exits (stop, 2R target, flat-by time), our position sizing on Rs 10L,
slippage and full intraday charges. Two variants:
  raw       every signal the setup gives
  filtered  only signals the live quality gate would allow (guards.quality >= min_quality)

Verdict (rule from the "test every strategy before deployment" checklist): on the last 30% of days, which
the rules never saw while being written, profit factor >= 1.10 and max drawdown <= 12%. Fewer than 20
out-of-sample trades = not enough evidence. A failing setup is switched off in live paper trading when
settings [backtest] gate = true. A backtest is evidence, not a promise.
"""
from __future__ import annotations

import json
import os
import time as _time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import httpx
import numpy as np
import pandas as pd

from . import charges as ch
from . import guards, risk
from .config import path, settings
from .db import kv_get, kv_set
from .market import flat_by
from .paper import _slip
from .setups import intraday as intra
from .setups.base import Signal

UA = {"User-Agent": "Mozilla/5.0 (personal research)"}
SETUPS = ("intra_orb15", "intra_vwap_pb", "intra_candle_sr")


def _yahoo(symbol: str) -> str:
    return "^NSEI" if symbol == "NIFTY 50" else f"{symbol}.NS"


def fetch_5m(symbol: str, max_age_hours: float = 12) -> pd.DataFrame:
    """About 60 days of 5-minute bars (dt = naive IST). Cached on disk."""
    f = path("cache_dir") / "yahoo5m" / f"{symbol.replace('&', '_').replace(' ', '_')}.csv.gz"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and _time.time() - f.stat().st_mtime < max_age_hours * 3600:
        return pd.read_csv(f, parse_dates=["dt"])
    if os.environ.get("TRADELAB_OFFLINE"):
        return pd.read_csv(f, parse_dates=["dt"]) if f.exists() else pd.DataFrame()
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(_yahoo(symbol))}"
    try:
        r = httpx.get(url, params={"interval": "5m", "range": "60d"}, headers=UA, timeout=30)
        j = r.json()["chart"]["result"][0]
        q = j["indicators"]["quote"][0]
        df = pd.DataFrame({"dt": pd.to_datetime(j["timestamp"], unit="s") + pd.Timedelta(hours=5, minutes=30),
                           "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
                           "volume": q["volume"]}).dropna(subset=["open", "high", "low", "close"])
        df["volume"] = df["volume"].fillna(0)
    except Exception:  # noqa: BLE001
        return pd.read_csv(f, parse_dates=["dt"]) if f.exists() else pd.DataFrame()
    df.to_csv(f, index=False)
    _time.sleep(0.3)
    return df


def _day(df: pd.DataFrame, d: date) -> pd.DataFrame:
    x = df[df["dt"].dt.date == d]
    t = x["dt"].dt.time
    return x[(t >= datetime.strptime("09:15", "%H:%M").time()) & (t < datetime.strptime("15:30", "%H:%M").time())
             ].reset_index(drop=True)


def _exit(sig: Signal, entry: float, entry_dt: pd.Timestamp, bars: pd.DataFrame, fb: pd.Timestamp):
    after = bars[bars["dt"] >= entry_dt]
    for i, b in enumerate(after.itertuples(index=False)):
        if b.dt >= fb:
            return b.open, "flat_by"
        if i > 0 and b.open <= sig.stop:
            return b.open, "stop_gap"
        if b.low <= sig.stop:
            return sig.stop, "stop"
        if b.high >= sig.target:
            return sig.target, "target"
    if len(after):
        return float(after["close"].iloc[-1]), "session_end"
    return None, None


def run(con, n_symbols: int = 60, progress=None, stop_atr: float | None = None, save: bool = True) -> dict:
    from .engine import watchlist
    syms = watchlist(con, n_symbols)
    cas = set()
    try:
        from .data import store
        cas = set(store.fo_underlyings(con))
    except Exception:  # noqa: BLE001
        pass
    nifty = fetch_5m("NIFTY 50")
    if nifty.empty:
        return {"error": "no NIFTY 5-minute history (offline?)"}
    days = sorted(set(nifty["dt"].dt.date))
    minq = float(settings().get("guards", {}).get("min_quality", 60))
    cap = risk.book_start("intraday")
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0,
                        entries_today=0)
    trades = []
    for k, sym in enumerate(syms):
        if progress:
            progress(k, len(syms), sym)
        df = fetch_5m(sym)
        if df.empty:
            continue
        for d in days:
            bars = _day(df, d)
            nb = _day(nifty, d)
            if len(bars) < 20 or len(nb) < 20:
                continue
            pdl = con.execute("SELECT low FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                              "ORDER BY date DESC LIMIT 1", (sym, d.isoformat())).fetchone()
            sigs = [intra.orb15(sym, bars), intra.vwap_pullback(sym, bars, nb),
                    intra.candle_support(sym, bars, pdl[0] if pdl else None)]
            fb = pd.Timestamp(datetime.combine(d, flat_by(sym in cas)))
            k = settings().get("guards", {}).get("intraday_stop_atr", 0) if stop_atr is None else stop_atr
            for s in filter(None, sigs):
                s = intra.widen_stop(s, bars, k)
                end = pd.Timestamp(s.plan["signal_bar_end"])
                nxt = bars[bars["dt"] >= end]
                if nxt.empty:
                    continue
                entry_dt = nxt["dt"].iloc[0]
                entry = round(_slip(float(nxt["open"].iloc[0]), "equity_intraday", "BUY"), 2)
                if entry <= s.stop:
                    continue
                qty = risk.size(s, entry, acct)
                if qty <= 0:
                    continue
                raw_exit, reason = _exit(s, entry, entry_dt, bars, fb)
                if raw_exit is None:
                    continue
                exit_ = _slip(raw_exit, "equity_intraday", "SELL")
                cost = ch.round_trip("equity_intraday", entry, exit_, qty).total
                pnl = (exit_ - entry) * qty - cost
                q = guards.quality(con, s, bars, intra.index_above_vwap(nb[nb["dt"] < end]), d)["score"]
                from .candle_model import features
                trades.append({"feat": features(s, bars, nb),
                               "date": d.isoformat(), "symbol": sym, "setup": s.setup, "entry_dt": str(entry_dt),
                               "pnl": round(pnl, 2), "r": round(pnl / ((entry - s.stop) * qty), 3),
                               "cost": round(cost, 2), "reason": reason, "quality": q, "ok": q >= minq})
    res = summarize(trades, days)
    res["universe"] = len(syms)
    res["days"] = [days[0].isoformat(), days[-1].isoformat(), len(days)]
    res["run_at"] = datetime.now().isoformat(timespec="seconds")
    res["stop_atr"] = k if trades else stop_atr
    if save:
        kv_set(con, "intraday_backtest", json.dumps(res))
    res["_trades"] = trades                      # in memory only (features for the candle predictor)
    return res


def _stats(t: pd.DataFrame, cap: float) -> dict:
    if t.empty:
        return {"trades": 0}
    t = t.sort_values("entry_dt")
    eq = cap + t["pnl"].cumsum()
    peak = np.maximum.accumulate(np.concatenate([[cap], eq.to_numpy()]))[1:]
    dd = float(((peak - eq) / peak).max() * 100)
    gains, losses = t.loc[t["pnl"] > 0, "pnl"].sum(), -t.loc[t["pnl"] < 0, "pnl"].sum()
    return {"trades": int(len(t)), "win_pct": round(float((t["pnl"] > 0).mean() * 100), 1),
            "profit_factor": round(float(gains / losses), 2) if losses > 0 else None,
            "avg_r": round(float(t["r"].mean()), 3), "net": round(float(t["pnl"].sum()), 0),
            "costs": round(float(t["cost"].sum()), 0), "max_dd_pct": round(dd, 2)}


def summarize(trades: list[dict], days: list[date]) -> dict:
    cfg = settings().get("backtest", {})
    pf_min, dd_max, n_min = float(cfg.get("oos_pf_min", 1.10)), float(cfg.get("max_dd_pct", 12)), int(cfg.get("oos_min_trades", 20))
    cap = risk.book_start("intraday")
    t = pd.DataFrame([{k: v for k, v in x.items() if k != "feat"} for x in trades])
    split = days[int(len(days) * 0.7)].isoformat() if days else ""
    out = {"split_date": split, "rule": f"out-of-sample profit factor >= {pf_min}, max drawdown <= {dd_max}%, "
                                        f">= {n_min} out-of-sample trades", "setups": {}}
    for setup in SETUPS:
        row = {}
        for variant in ("raw", "filtered"):
            g = t[t["setup"] == setup] if len(t) else t
            if variant == "filtered" and len(g):
                g = g[g["ok"]]
            ins = _stats(g[g["date"] < split] if len(g) else g, cap)
            oos = _stats(g[g["date"] >= split] if len(g) else g, cap)
            if oos.get("trades", 0) < n_min:
                verdict = "not enough trades"
            elif (oos.get("profit_factor") or 0) >= pf_min and oos.get("max_dd_pct", 100) <= dd_max:
                verdict = "pass"
            else:
                verdict = "fail"
            row[variant] = {"in_sample": ins, "out_of_sample": oos, "verdict": verdict}
        out["setups"][setup] = row
    return out


def verdict(con, setup: str) -> str | None:
    """Verdict used by the live gate (the 'filtered' variant: it matches what live trading does)."""
    raw = kv_get(con, "intraday_backtest")
    if not raw:
        return None
    return ((json.loads(raw).get("setups", {}).get(setup) or {}).get("filtered") or {}).get("verdict")


def write_report(res: dict) -> str:
    lines = ["# Intraday past-data test (5-minute bars)\n",
             f"Days {res['days'][0]} to {res['days'][1]} ({res['days'][2]} sessions), {res['universe']} stocks. "
             f"Out-of-sample from {res['split_date']}. Rule: {res['rule']}.\n",
             "_Evidence, not a promise. 5-minute bars check the stop before the target inside a bar._\n",
             "| Setup | Variant | Sample | Trades | Win % | Profit factor | Avg R | Net Rs | Costs Rs | Max DD % | Verdict |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for setup, row in res["setups"].items():
        for variant, v in row.items():
            for name in ("in_sample", "out_of_sample"):
                s = v[name]
                lines.append(f"| {setup} | {variant} | {name.replace('_', ' ')} | {s.get('trades', 0)} | "
                             f"{s.get('win_pct', '')} | {s.get('profit_factor', '')} | {s.get('avg_r', '')} | "
                             f"{s.get('net', '')} | {s.get('costs', '')} | {s.get('max_dd_pct', '')} | "
                             f"{v['verdict'] if name == 'out_of_sample' else ''} |")
    f = path("reports_dir") / "intraday_backtest.md"
    f.write_text("\n".join(lines) + "\n")
    return str(f)
