"""Stock profile: one page per stock pulling everything together.

Sources: NSE Bhavcopy (prices, delivery), NSE announcements (events), Moneycontrol (fundamentals, analysts),
our own calls and paper trades. For personal research only - the research grade would count as a rating
under SEBI rules if shown to others.
"""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import date

import numpy as np
import pandas as pd

from . import indicators as ind
from .config import DISCLAIMER
from .data import store

WEIGHTS = {"business": 15, "growth": 20, "profitability": 15, "financial_health": 15, "valuation": 15,
           "industry_economy": 10, "momentum": 10}
GRADES = ((75, "Strong"), (62, "Good"), (48, "Average"), (35, "Weak"), (0, "Poor"))


def _f(x):
    try:
        v = float(x)
        return None if math.isnan(v) else v
    except (TypeError, ValueError):
        return None


def _ret(c: pd.Series, n: int) -> float | None:
    return round((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100, 2) if len(c) > n else None


# ------------------------------------------------------------------ research score (market-lab rules)

def _band(x, cuts):
    """cuts: [(threshold, score), ...] checked in order with x <= threshold."""
    for t, s in cuts:
        if x <= t:
            return s
    return cuts[-1][1]


def research_score(mc: dict, profits: list[dict], mom_pct: float | None, nifty_regime: str) -> dict:
    q = mc or {}
    parts, notes = {}, []
    pe, ind_pe = _f(q.get("PECONS") or q.get("PE")), _f(q.get("IND_PE"))
    if pe and ind_pe and pe > 0:
        r = pe / ind_pe
        parts["valuation"] = _band(r, [(0.7, 9), (0.9, 7.5), (1.1, 6), (1.5, 4.5), (2.0, 3), (9e9, 1.5)])
        notes.append(f"valuation: PE {pe:.1f} vs sector PE {ind_pe:.1f} (ratio {r:.2f})")
    bv, price_eps = _f(q.get("BVCONS") or q.get("BV")), None
    if pe and bv:
        # EPS = price / PE is not available without price here; ROE ~ (1/PE) x P/B
        pb = _f(q.get("PBCONS") or q.get("PB"))
        if pb:
            roe = pb / pe * 100
            parts["profitability"] = _band(-roe, [(-20, 9), (-15, 7.5), (-10, 6), (-5, 4), (9e9, 2)])
            notes.append(f"profitability: ROE ~ P/B / PE = {roe:.1f}%")
    act = [(p["date"], _f(p.get("actual"))) for p in profits if _f(p.get("actual"))]
    act = sorted(act, key=lambda x: int(x[0][-4:]))
    if len(act) >= 2 and act[0][1] > 0 and act[-1][1] > 0:
        yrs = int(act[-1][0][-4:]) - int(act[0][0][-4:])
        if yrs > 0:
            cagr = (act[-1][1] / act[0][1]) ** (1 / yrs) - 1
            parts["growth"] = _band(-cagr * 100, [(-25, 9.5), (-18, 8), (-12, 6.5), (-6, 5), (0, 3), (9e9, 1)])
            notes.append(f"growth: net profit CAGR {cagr * 100:.1f}% ({act[0][0]} to {act[-1][0]})")
    if mom_pct is not None:
        parts["momentum"] = round(mom_pct / 10, 1)
        notes.append(f"momentum: 12-month return beats {mom_pct:.0f}% of liquid NSE stocks")
    parts["industry_economy"] = {"bull": 7, "range": 5, "bear": 3}.get(nifty_regime, 5)
    notes.append(f"industry/economy: Nifty regime '{nifty_regime}' only (no sector or macro feed yet)")
    missing = [k for k in WEIGHTS if k not in parts]
    w = {k: WEIGHTS[k] for k in parts}
    total = sum(parts[k] * 10 * w[k] for k in parts) / sum(w.values()) if w else None
    grade = next(g for cut, g in GRADES if total is not None and total >= cut) if total is not None else "n/a"
    return {"score": round(total, 1) if total is not None else None, "grade": grade,
            "parts": parts, "missing": missing, "notes": notes,
            "rule": "market-lab weights renormalised over the parts we have data for; Strong >= 75, Good >= 62, "
                    "Average >= 48, Weak >= 35, else Poor"}


def momentum_percentile(con: sqlite3.Connection, symbol: str) -> float | None:
    r = _year(con, store.latest_date(con))
    return None if symbol not in r.index else round(float((r < r[symbol]).mean() * 100), 1)


_YEAR: dict = {}


def _year(con: sqlite3.Connection, last: str | None) -> pd.Series:
    """The gain of a year of every much traded stock. The same for every stock page, so it is worked out once per day of prices."""
    key = (con.execute("PRAGMA database_list").fetchone()[2] or id(con), last)
    if key not in _YEAR:
        start = con.execute("SELECT date FROM (SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC LIMIT 1 OFFSET 250)", (last,)).fetchone() if last else None
        if not start:
            return pd.Series(dtype=float)
        df = pd.read_sql_query("SELECT symbol, date, close, prev_close, turnover FROM daily_bars WHERE series='EQ' AND date>=? ORDER BY symbol, date", con, params=[start[0]])
        g = df.assign(grown=df["close"] / df["prev_close"]).groupby("symbol")
        r = (g["grown"].prod() - 1).where(g.size() > 200)
        _YEAR.clear()
        _YEAR[key] = r[g["turnover"].mean() >= 5e7].dropna()
    return _YEAR[key]


# ------------------------------------------------------------------ checklist (Varsity module 2)

def checklist(d: pd.DataFrame, sr: dict, rr: float | None = None) -> list[dict]:
    """Six checks for a long trade today. d: adjusted daily bars with volume."""
    last = d.iloc[-1]
    cd = ind.candles(d).tail(2)
    bull_pat = [c for c in ("hammer", "bull_engulfing", "piercing", "morning_star", "bull_pin") if cd[c].any()]
    vol10 = d["volume"].iloc[-11:-1].mean()
    reg = ind.regime(d["close"]).iloc[-1]
    m = ind.macd(d["close"]).iloc[-1]
    r14 = ind.rsi(d["close"], 14).iloc[-1]
    sup = sr.get("support") or []
    near_sup = bool(sup) and (last["close"] / sup[0] - 1) <= 0.03
    out = [
        {"check": "recognisable bullish candlestick (last 2 days)", "pass": bool(bull_pat),
         "detail": ", ".join(bull_pat) or "none"},
        {"check": "stop near support (3+ touches)", "pass": near_sup,
         "detail": f"nearest support {sup[0]}" if sup else "no 3-touch support in 120 days"},
        {"check": "volume >= 1.3x 10-day average", "pass": bool(vol10 and last["volume"] >= 1.3 * vol10),
         "detail": f"{last['volume'] / vol10:.2f}x" if vol10 else "n/a"},
        {"check": "Dow trend (primary trend up)", "pass": reg == "bull", "detail": f"regime {reg}"},
        {"check": "indicators confirm (MACD > signal, RSI14 > 50)", "pass": bool(m["hist"] > 0 and r14 > 50),
         "detail": f"MACD hist {m['hist']:.2f}, RSI14 {r14:.0f}"},
    ]
    if rr is not None:
        out.append({"check": "reward:risk >= 1.5", "pass": rr >= 1.5, "detail": f"{rr:.2f}"})
    return out


# ------------------------------------------------------------------ 5-year scenarios

def scenarios(price: float, mc: dict, profits: list[dict]) -> dict:
    """Bear / base / bull value in 5 years from EPS growth and exit PE. Assumptions shown; not a forecast."""
    q = mc or {}
    pe, ind_pe = _f(q.get("PECONS") or q.get("PE")), _f(q.get("IND_PE"))
    if not pe or pe <= 0:
        return {"error": "no positive PE (loss-making or missing): no earnings-based scenario"}
    eps = price / pe
    act = sorted([(int(p["date"][-4:]), _f(p.get("actual"))) for p in profits if _f(p.get("actual"))])
    hist_g = None
    if len(act) >= 2 and act[0][1] > 0 and act[-1][1] > 0 and act[-1][0] > act[0][0]:
        hist_g = (act[-1][1] / act[0][1]) ** (1 / (act[-1][0] - act[0][0])) - 1
    base_g = min(max(hist_g if hist_g is not None else 0.10, 0.0), 0.25)
    ind_pe = ind_pe or pe
    cases = {"bear": (max(base_g - 0.07, -0.05), min(pe, ind_pe) * 0.8),
             "base": (base_g, (pe + ind_pe) / 2),
             "bull": (base_g + 0.05, max(pe, ind_pe) * 1.1)}
    out = {}
    for k, (g, xpe) in cases.items():
        v = eps * (1 + g) ** 5 * xpe
        out[k] = {"eps_growth_pct": round(g * 100, 1), "exit_pe": round(xpe, 1), "value": round(v, 0),
                  "cagr_pct": round(((v / price) ** (1 / 5) - 1) * 100, 1)}
    return {"price": round(price, 2), "eps_ttm": round(eps, 2), "current_pe": pe, "sector_pe": ind_pe,
            "historic_profit_cagr_pct": round(hist_g * 100, 1) if hist_g is not None else None,
            "cases": out, "note": "Scenario arithmetic from stated assumptions, not a price prediction. "
                                  "Dividends excluded."}


# ------------------------------------------------------------------ the page

def build(con: sqlite3.Connection, symbol: str, online: bool = True) -> dict:
    symbol = symbol.upper().strip()
    d = store.adjusted_history(con, symbol, 1500)
    if d.empty:
        return {"error": f"{symbol}: no NSE data"}
    dl = pd.read_sql_query("SELECT date, deliv_pct FROM delivery WHERE symbol=? ORDER BY date DESC LIMIT 20",
                           con, params=[symbol])
    c = d["close"]
    last = d.iloc[-1]
    nifty = store.index_history(con, "Nifty 50", 1500)
    nifty = nifty.assign(ret=nifty["close"] / nifty["prev_close"] - 1)
    n_reg = ind.regime(nifty["close"]).iloc[-1] if len(nifty) > 200 else "unknown"
    logr = np.log(c / c.shift())
    sr = ind.support_resistance(d)
    bb = ind.bollinger(c).iloc[-1]
    m = ind.macd(c).iloc[-1]
    st = ind.stochastic(d).iloc[-1]
    vol10 = d["volume"].iloc[-11:-1].mean()
    tech = {
        "regime": ind.regime(c).iloc[-1],
        "sma": {n: round(float(c.rolling(n).mean().iloc[-1]), 2) for n in (20, 50, 200) if len(c) >= n},
        "rsi14": round(float(ind.rsi(c, 14).iloc[-1]), 1),
        "rsi_bands_for_regime": ind.rsi_bands(ind.regime(c).iloc[-1]),
        "macd": {k: round(float(v), 2) for k, v in m.items()},
        "bollinger": {k: round(float(v), 3) for k, v in bb.items()},
        "stochastic": {k: round(float(v), 1) for k, v in st.items()},
        "williams_r": round(float(ind.williams_r(d).iloc[-1]), 1),
        "mfi14": round(float(ind.mfi(d).iloc[-1]), 1),
        "atr14": round(float(ind.atr(d).iloc[-1]), 2),
        "candles_last_5d": {k: [str(x) for x in d.loc[v[v].index, "date"]]
                            for k, v in ind.candles(d).tail(5).items() if v.any()},
        "support_resistance": sr, "fibonacci": ind.fibonacci(d),
        "volume_price": ind.volume_price(float(last["ret"] or 0), float(last["volume"] / vol10) if vol10 else 1),
        "delivery_pct_20d_avg": round(float(dl["deliv_pct"].mean()), 1) if len(dl) else None,
        "delivery_pct_today": float(dl["deliv_pct"].iloc[0]) if len(dl) else None,
        "expected_range_1d_68": [round(x, 2) for x in ind.expected_range(c.iloc[-1], logr.tail(250), 1, 1)],
        "expected_range_5d_95": [round(x, 2) for x in ind.expected_range(c.iloc[-1], logr.tail(250), 5, 2)],
        "volatility_stop_5d": round(ind.volatility_stop(c.iloc[-1], float(logr.tail(250).std()), 5), 2),
    }
    out = {
        "symbol": symbol, "as_of": str(last["date"]), "close": round(float(last["close"]), 2),
        "disclaimer": DISCLAIMER + " Research grade for personal use only.",
        "returns_pct": {"1w": _ret(c, 5), "1m": _ret(c, 21), "3m": _ret(c, 63), "6m": _ret(c, 126),
                        "1y": _ret(c, 250), "3y": _ret(c, 750), "5y": _ret(c, 1240),
                        "history_from": str(d["date"].iloc[0])},
        "high_52w": round(float(d["high"].tail(250).max()), 2), "low_52w": round(float(d["low"].tail(250).min()), 2),
        "chart": d[["date", "close"]].iloc[::5].round(2).to_dict("records"),
        "technicals": tech,
        "checklist_long_now": checklist(d, sr),
        "our_calls": [dict(r) for r in con.execute(
            "SELECT session_date, side, prob, ref_close, close, ret_pct, hit FROM daily_calls WHERE symbol=? "
            "ORDER BY session_date DESC LIMIT 20", (symbol,))],
        "our_trades": [dict(r) for r in con.execute(
            "SELECT setup, entry_time, entry_price, exit_time, exit_price, exit_reason, net_pnl, r_net FROM trades "
            "WHERE symbol=? ORDER BY entry_time DESC LIMIT 20", (symbol,))],
    }
    mc = {}
    if online:
        from .data import moneycontrol, nse_events
        b = moneycontrol.profile_bundle(symbol)
        mc = b.get("quote", {})
        out["fundamentals"] = b
        ev = nse_events.announcements(symbol)
        out["events"] = nse_events.with_reaction(ev, d[["date", "ret"]].assign(date=d["date"].astype(str)),
                                                 nifty[["date", "ret"]])
        big = [e for e in out["events"] if e.get("react_1d_pct") is not None]
        if big:
            out["event_reaction_summary"] = {
                "events": len(big), "avg_abs_1d_pct": round(float(np.mean([abs(e["react_1d_pct"]) for e in big])), 2),
                "biggest": sorted(big, key=lambda e: -abs(e["react_1d_pct"]))[:5]}
    profits = (out.get("fundamentals") or {}).get("net_profit") or []
    out["research_score"] = research_score(mc, profits, momentum_percentile(con, symbol), n_reg)
    out["scenarios_5y"] = scenarios(float(last["close"]), mc, profits)
    return json.loads(json.dumps(out, default=lambda x: None if isinstance(x, float) and math.isnan(x) else str(x)))
