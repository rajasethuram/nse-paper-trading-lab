"""Test four ideas for fewer losing trades, on past data, for both books (research only - changes nothing live).

1. Big moves only     - skip a trade whose target is too close to pay for charges
2. Strong stocks only - intraday: first hour, stock beating Nifty since the open on heavy volume;
                        swing: stock beating Nifty over the last 3 months
3. Good market mood   - skip days when Nifty is below its 50-day average (as known the evening before)
4. Let winners run    - no fixed target; stop moves to break-even at +1R, then trails behind the high

Every idea is judged the usual way: chronological 70/30 split, scored on the unseen 30% (profit factor =
gains / losses after charges).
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

INTRA_MIN_MOVE = 1.0     # % from entry to target
SWING_MIN_MOVE = 5.0


def _stats(x: pd.DataFrame, col: str) -> dict:
    if x.empty:
        return {"trades": 0}
    p = x[col].to_numpy()
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    return {"trades": int(len(p)), "win_pct": round(float((p > 0).mean() * 100), 1),
            "pf": round(float(g / l), 2) if l > 0 else None, "net": round(float(p.sum()), 0)}


def _table(t: pd.DataFrame, groups: dict, split: str) -> dict:
    out = {}
    for name, (mask, col) in groups.items():
        x = t[mask]
        out[name] = {"in_sample": _stats(x[x["date"] < split], col), "out_of_sample": _stats(x[x["date"] >= split], col)}
    return out


def _mood_ok(nifty: pd.Series, d: str) -> bool | None:
    n = nifty[nifty.index < d]
    if len(n) < 50:
        return None
    return bool(n.iloc[-1] > n.iloc[-50:].mean())


def _nifty(con) -> pd.Series:
    df = pd.read_sql_query("SELECT date, close FROM index_bars WHERE name='Nifty 50' ORDER BY date", con)
    return df.set_index("date")["close"].astype(float)


# ------------------------------------------------------------------ intraday
def _trail_exit_intra(entry: float, stop: float, after: pd.DataFrame, fb: pd.Timestamp):
    risk_ = entry - stop
    hi = entry
    for b in after.itertuples(index=False):
        if b.dt >= fb:
            return b.open, "flat_by"
        if b.open <= stop:
            return b.open, "stop_gap"
        if b.low <= stop:
            return stop, "stop"
        hi = max(hi, b.high)
        if hi >= entry + risk_:                          # +1R reached: never lose, then trail 1R behind the high
            stop = max(stop, entry, hi - risk_)
    return (float(after["close"].iloc[-1]), "session_end") if len(after) else (None, None)


def intraday(con, n_symbols: int = 60, progress=None) -> dict:
    from . import backtest_intraday as bi
    from . import guards
    from .data import store
    from .engine import watchlist
    from .setups import intraday as intra
    from .market import flat_by
    syms = watchlist(con, n_symbols)
    try:
        cas = set(store.fo_underlyings(con))
    except Exception:  # noqa: BLE001
        cas = set()
    nifty5 = bi.fetch_5m("NIFTY 50")
    if nifty5.empty:
        return {"error": "no NIFTY 5-minute history (offline?)"}
    days = sorted(set(nifty5["dt"].dt.date))
    nd = _nifty(con)
    cap = risk.book_start("intraday")
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0, entries_today=0)
    k_atr = settings().get("guards", {}).get("intraday_stop_atr", 0)
    rows = []
    for k, sym in enumerate(syms):
        if progress:
            progress(k, len(syms), sym)
        df = bi.fetch_5m(sym)
        if df.empty:
            continue
        for d in days:
            bars, nb = bi._day(df, d), bi._day(nifty5, d)
            if len(bars) < 20 or len(nb) < 20:
                continue
            ds = d.isoformat()
            prev = con.execute("SELECT low FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                               "ORDER BY date DESC LIMIT 1", (sym, ds)).fetchone()
            avgv = con.execute("SELECT AVG(volume) FROM (SELECT volume FROM daily_bars WHERE symbol=? AND series='EQ' "
                               "AND date<? ORDER BY date DESC LIMIT 20)", (sym, ds)).fetchone()[0]
            fb = pd.Timestamp(datetime.combine(d, flat_by(sym in cas)))
            for s in filter(None, [intra.orb15(sym, bars), intra.vwap_pullback(sym, bars, nb),
                                   intra.candle_support(sym, bars, prev[0] if prev else None)]):
                s = intra.widen_stop(s, bars, k_atr)
                end = pd.Timestamp(s.plan["signal_bar_end"])
                nxt = bars[bars["dt"] >= end]
                if nxt.empty:
                    continue
                entry_dt = nxt["dt"].iloc[0]
                entry = round(bi._slip(float(nxt["open"].iloc[0]), "equity_intraday", "BUY"), 2)
                if entry <= s.stop:
                    continue
                qty = risk.size(s, entry, acct)
                if qty <= 0:
                    continue
                after = bars[bars["dt"] >= entry_dt]
                res = {}
                for kind, (px, why) in (("fixed", bi._exit(s, entry, entry_dt, bars, fb)),
                                        ("trail", _trail_exit_intra(entry, s.stop, after, fb))):
                    if px is None:
                        break
                    ex = bi._slip(px, "equity_intraday", "SELL")
                    res[kind] = (ex - entry) * qty - ch.round_trip("equity_intraday", entry, ex, qty).total
                if len(res) < 2:
                    continue
                so_far = bars[bars["dt"] < end]
                nso = nb[nb["dt"] < end]
                stock_move = so_far["close"].iloc[-1] / so_far["open"].iloc[0] - 1
                nifty_move = nso["close"].iloc[-1] / nso["open"].iloc[0] - 1 if len(nso) else 0
                vol_pace = (so_far["volume"].sum() / (avgv * len(so_far) / 75)) if avgv else np.nan
                strong = (entry_dt.time() <= datetime.strptime("10:30", "%H:%M").time() and stock_move > nifty_move
                          and (vol_pace or 0) >= 1.5)
                day_open = float(bars["open"].iloc[0])
                pclose = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                                     "ORDER BY date DESC LIMIT 1", (sym, ds)).fetchone()
                rows.append({"date": ds, "symbol": sym, "setup": s.setup, "fixed": round(res["fixed"], 2),
                             "trail": round(res["trail"], 2), "move_pct": (s.target - entry) / entry * 100,
                             "strong": bool(strong), "mood": _mood_ok(nd, ds),
                             "time": entry_dt.strftime("%H:%M"), "weekday": d.weekday(),
                             "stock_move": stock_move * 100, "nifty_move": nifty_move * 100,
                             "vol_pace": float(vol_pace) if vol_pace == vol_pace else None,
                             "stop_pct": (entry - s.stop) / entry * 100,
                             "gap": (day_open / pclose[0] - 1) * 100 if pclose and pclose[0] else None})
    t = pd.DataFrame(rows)
    if t.empty:
        return {"error": "no trades"}
    split = days[int(len(days) * 0.7)].isoformat()
    big, strong, mood = t["move_pct"] >= INTRA_MIN_MOVE, t["strong"], t["mood"] == True  # noqa: E712
    allm = pd.Series(True, index=t.index)
    groups = {"now (all signals)": (allm, "fixed"),
              f"1 big moves only (target >= {INTRA_MIN_MOVE}%)": (big, "fixed"),
              "2 strong stocks, first hour": (strong, "fixed"),
              "3 good mood days only": (mood, "fixed"),
              "4 let winners run": (allm, "trail"),
              "1+3+4 combined": (big & mood, "trail"),
              "all four combined": (big & strong & mood, "trail")}
    return {"book": "intraday", "split_date": split, "days": [days[0].isoformat(), days[-1].isoformat(), len(days)],
            "groups": _table(t, groups, split), "_rows": rows}


# ------------------------------------------------------------------ swing
def _trail_exit_swing(entry: float, stop: float, atr: float, after: pd.DataFrame, max_days: int):
    hi = entry
    risk_ = entry - stop
    for n, b in enumerate(after.itertuples(index=False)):
        if b.open <= stop:
            return b.open, "stop_gap"
        if b.low <= stop:
            return stop, "stop"
        hi = max(hi, b.high)
        if hi >= entry + risk_:
            stop = max(stop, entry, hi - 2.5 * atr)      # break-even at +1R, then a 2.5-ATR chandelier
        if n + 1 >= max_days:
            return b.close, "time"
    return None, None


def swing(con, n_symbols: int = 120, sessions: int = 500, step: int = 1, progress=None) -> dict:
    # step=1: test every trading day. Every 3rd day (step=3) gave results that flipped from profit to loss when
    # a few new days shifted which third was sampled (14 Dec 2026: PF 1.20 -> 0.74 on the same code).
    from . import backtest_swing as bs
    from .data import store
    from .paper import daily_exit
    from .setups import swing as sw
    nd = _nifty(con)
    disabled = set(settings().get("swing", {}).get("disabled_setups", []))
    last = store.latest_date(con)
    start = pd.Timestamp(last) - pd.Timedelta(days=int(sessions * 1.5) + 400)
    syms = [r[0] for r in con.execute(
        "SELECT symbol FROM daily_bars WHERE date>=? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
        "GROUP BY symbol ORDER BY AVG(turnover) DESC LIMIT ?",
        ((pd.Timestamp(last) - pd.Timedelta(days=60)).date().isoformat(), n_symbols))]
    cap = risk.book_start("swing")
    acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0, entries_today=0)
    rows = []
    for k, sym in enumerate(syms):
        if progress:
            progress(k, len(syms), sym)
        df = pd.read_sql_query("SELECT * FROM daily_bars WHERE symbol=? AND series='EQ' AND date>=? ORDER BY date",
                               con, params=[sym, start.date().isoformat()])
        if len(df) < sw.WARMUP + 60:
            continue
        g = store.adjust(df).reset_index(drop=True)
        g["sma5"] = g["close"].rolling(5).mean()
        dv = pd.read_sql_query("SELECT date, deliv_pct FROM delivery WHERE symbol=? ORDER BY date", con,
                               params=[sym]).set_index("date")["deliv_pct"].astype(float)
        fo = pd.read_sql_query("SELECT date, fut_oi, pcr FROM fo_summary WHERE underlying=? AND kind='stock' "
                               "ORDER BY date", con, params=[sym]).set_index("date")
        first = max(sw.WARMUP, len(g) - sessions)
        for i in range(first, len(g) - 2, step):
            hist = g.iloc[: i + 1]
            ds = hist["date"].iloc[-1]
            dpast = dv[dv.index <= ds]
            deliv_spike = float(dpast.iloc[-1] / dpast.iloc[-21:-1].mean()) if len(dpast) > 21 and dpast.iloc[-21:-1].mean() else np.nan
            fpast = fo[fo.index <= ds]
            oi_chg5 = float(fpast["fut_oi"].iloc[-1] / fpast["fut_oi"].iloc[-6] - 1) * 100 \
                if len(fpast) > 6 and fpast["fut_oi"].iloc[-6] else np.nan
            pcr = float(fpast["pcr"].iloc[-1]) if len(fpast) and pd.notna(fpast["pcr"].iloc[-1]) else np.nan
            px5 = float(hist["close"].iloc[-1] / hist["close"].iloc[-6] - 1) * 100 if len(hist) > 6 else np.nan
            for s in sw.scan_symbol(sym, hist):
                if s.setup in disabled:
                    continue
                atr = (s.plan or {}).get("atr14")
                if not atr:
                    continue
                after = g.iloc[i + 1:]
                entry = float(after["open"].iloc[0])
                if entry <= s.stop:
                    continue
                qty = risk.size(s, entry, acct)
                if qty <= 0:
                    continue
                t = {"plan": json.dumps(s.plan, default=bs._np), "stop": s.stop, "target": s.target, "entry_price": entry}
                ex = daily_exit(t, after[["date", "open", "high", "low", "close"]], after["sma5"])
                px, _ = _trail_exit_swing(entry, s.stop, atr, after, int(s.plan.get("max_days", 20)) * 2)
                if not ex or px is None:
                    continue
                pf = (ex["price"] - entry) * qty - ch.round_trip("equity_delivery", entry, ex["price"], qty).total
                pt = (px - entry) * qty - ch.round_trip("equity_delivery", entry, px, qty).total
                n = nd[nd.index <= ds]
                rs = (hist["close"].iloc[-1] / hist["close"].iloc[-64] - 1) - (n.iloc[-1] / n.iloc[-64] - 1) \
                    if len(hist) > 64 and len(n) > 64 else np.nan
                rows.append({"date": ds, "symbol": sym, "setup": s.setup, "fixed": round(pf, 2), "trail": round(pt, 2),
                             "move_pct": (s.target - entry) / entry * 100, "strong": bool(rs > 0),
                             "mood": _mood_ok(nd, ds), "deliv_spike": deliv_spike, "oi_chg5": oi_chg5,
                             "px5": px5, "pcr": pcr})
    t = pd.DataFrame(rows)
    if t.empty:
        return {"error": "no trades"}
    dates = sorted(t["date"].unique())
    split = dates[int(len(dates) * 0.7)]
    big, strong, mood = t["move_pct"] >= SWING_MIN_MOVE, t["strong"], t["mood"] == True  # noqa: E712
    allm = pd.Series(True, index=t.index)
    groups = {"now (all signals, 3 methods off)": (allm, "fixed"),
              f"1 big moves only (target >= {SWING_MIN_MOVE}%)": (big, "fixed"),
              "2 strong stocks (beating Nifty, 3 months)": (strong, "fixed"),
              "3 good mood days only": (mood, "fixed"),
              "4 let winners run": (allm, "trail"),
              "1+3+4 combined": (big & mood, "trail"),
              "all four combined": (big & strong & mood, "trail")}
    return {"book": "swing", "split_date": split, "from": dates[0], "to": dates[-1], "groups": _table(t, groups, split),
            "_rows": rows}


def run(con, progress=None) -> dict:
    out = {"intraday": intraday(con, progress=progress), "swing": swing(con, progress=progress),
           "run_at": datetime.now().isoformat(timespec="seconds")}
    out["intraday"].pop("_rows", None)
    out["swing"].pop("_rows", None)
    kv_set(con, "research_ideas", json.dumps(out))
    return out
