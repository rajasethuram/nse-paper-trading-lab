"""F&O desk (Zerodha Varsity modules 4-6, 10): option chain, put-call ratio, max pain, Greeks,
open-interest build-up, futures fair value and basis, calendar spread.

Data: NSE F&O Bhavcopy (end of day). Strike-level rows are kept for the last 30 sessions; one summary row per
underlying per day is kept for every day loaded, so PCR and basis history reach back years.
"""
from __future__ import annotations

import math
import sqlite3
from datetime import date

import numpy as np
import pandas as pd

RISK_FREE = 0.065            # annual, for fair value and Black-Scholes (approx. 91-day T-bill; edit if rates move)
INDEX_SPOT = {"NIFTY": "Nifty 50", "BANKNIFTY": "Nifty Bank", "FINNIFTY": "Nifty Financial Services",
              "MIDCPNIFTY": "Nifty Midcap Select", "NIFTYNXT50": "Nifty Next 50"}
OPT_TYPES = ("STO", "IDO")
FUT_TYPES = ("STF", "IDF")


# ------------------------------------------------------------------ Black-Scholes

def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _npdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def bs_price(spot: float, strike: float, t: float, vol: float, kind: str, r: float = RISK_FREE) -> float:
    if t <= 0 or vol <= 0:
        return max(0.0, spot - strike) if kind == "CE" else max(0.0, strike - spot)
    d1 = (math.log(spot / strike) + (r + vol * vol / 2) * t) / (vol * math.sqrt(t))
    d2 = d1 - vol * math.sqrt(t)
    if kind == "CE":
        return spot * _ncdf(d1) - strike * math.exp(-r * t) * _ncdf(d2)
    return strike * math.exp(-r * t) * _ncdf(-d2) - spot * _ncdf(-d1)


def implied_vol(price: float, spot: float, strike: float, t: float, kind: str, r: float = RISK_FREE) -> float | None:
    """Bisection; None when the price is below intrinsic value or the solve fails."""
    if not price or price <= 0 or t <= 0 or spot <= 0 or strike <= 0:
        return None
    intrinsic = max(0.0, spot - strike * math.exp(-r * t)) if kind == "CE" else \
        max(0.0, strike * math.exp(-r * t) - spot)
    if price < intrinsic:
        return None
    lo, hi = 0.005, 5.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if bs_price(spot, strike, t, mid, kind, r) > price:
            hi = mid
        else:
            lo = mid
    v = (lo + hi) / 2
    return None if v >= 4.99 else v


def greeks(spot: float, strike: float, t: float, vol: float, kind: str, r: float = RISK_FREE) -> dict:
    """Delta, gamma, theta (per day), vega (per 1 vol point)."""
    if t <= 0 or vol <= 0:
        return {"delta": None, "gamma": None, "theta": None, "vega": None}
    st = vol * math.sqrt(t)
    d1 = (math.log(spot / strike) + (r + vol * vol / 2) * t) / st
    d2 = d1 - st
    gamma = _npdf(d1) / (spot * st)
    vega = spot * _npdf(d1) * math.sqrt(t) / 100
    if kind == "CE":
        delta = _ncdf(d1)
        theta = (-spot * _npdf(d1) * vol / (2 * math.sqrt(t)) - r * strike * math.exp(-r * t) * _ncdf(d2)) / 365
    else:
        delta = _ncdf(d1) - 1
        theta = (-spot * _npdf(d1) * vol / (2 * math.sqrt(t)) + r * strike * math.exp(-r * t) * _ncdf(-d2)) / 365
    return {"delta": round(delta, 4), "gamma": round(gamma, 6), "theta": round(theta, 3), "vega": round(vega, 3)}


# ------------------------------------------------------------------ chain math

def max_pain(chain: pd.DataFrame) -> float | None:
    """Strike where total payout to option buyers (= loss to writers) is smallest. chain: strike, option_type, oi."""
    if chain.empty:
        return None
    strikes = np.sort(chain["strike"].unique())
    calls = chain[chain["option_type"] == "CE"]
    puts = chain[chain["option_type"] == "PE"]
    best, best_loss = None, None
    for k in strikes:
        loss = float((np.clip(k - calls["strike"], 0, None) * calls["oi"]).sum()
                     + (np.clip(puts["strike"] - k, 0, None) * puts["oi"]).sum())
        if best_loss is None or loss < best_loss:
            best, best_loss = float(k), loss
    return best


def buildup(price_chg: float | None, oi_chg: float | None) -> str:
    """Varsity price/OI table."""
    if price_chg is None or oi_chg is None or pd.isna(price_chg) or pd.isna(oi_chg):
        return "n/a"
    if price_chg > 0 and oi_chg > 0:
        return "long build-up (bullish)"
    if price_chg < 0 and oi_chg > 0:
        return "short build-up (bearish)"
    if price_chg > 0 and oi_chg < 0:
        return "short covering (bullish trend may end)"
    if price_chg < 0 and oi_chg < 0:
        return "long unwinding (bearish trend may end)"
    return "flat"


def fair_value(spot: float, days: int, dividend: float = 0.0, r: float = RISK_FREE) -> float:
    """Varsity: Spot x (1 + rf x days/365) - dividend."""
    return spot * (1 + r * days / 365) - dividend


def pcr_reading(pcr: float | None, history: pd.Series | None = None) -> str:
    """Varsity fixed bands, or the instrument's own 1-2 year 5th/95th percentiles when history is long enough."""
    if pcr is None or pd.isna(pcr):
        return "n/a"
    if history is not None and len(history.dropna()) >= 120:
        lo, hi = history.quantile(0.05), history.quantile(0.95)
        if pcr >= hi:
            return f"extreme put writing/bearish crowd (>= own 95th pct {hi:.2f}) - contrarian bullish"
        if pcr <= lo:
            return f"extreme call side/bullish crowd (<= own 5th pct {lo:.2f}) - contrarian bearish"
        return f"normal for this instrument ({lo:.2f}-{hi:.2f})"
    if pcr >= 1.3:
        return "extreme bearishness (>= 1.3) - contrarian bullish"
    if pcr <= 0.5:
        return "extreme bullishness (<= 0.5) - contrarian bearish"
    return "normal (0.5-1.3)"


# ------------------------------------------------------------------ daily summary

def summarize(fo: pd.DataFrame, d: date, spot_of: dict[str, float]) -> pd.DataFrame:
    """One row per underlying for day d. spot_of: underlying -> spot close (CM close or index close)."""
    if fo.empty:
        return pd.DataFrame()
    rows = []
    for und, g in fo.groupby("underlying"):
        fut = g[g["instrument"].isin(FUT_TYPES)].sort_values("expiry")
        opt = g[g["instrument"].isin(OPT_TYPES)]
        kind = "index" if (g["instrument"].isin(("IDF", "IDO"))).any() else "stock"
        up = g["underlying_price"].dropna()
        spot = float(up.iloc[0]) if len(up) and up.iloc[0] > 0 else spot_of.get(und)
        near = fut["expiry"].iloc[0] if len(fut) else (opt["expiry"].min() if len(opt) else None)
        dte = (date.fromisoformat(near) - d).days if near else None
        fut_close = float(fut["close"].iloc[0]) if len(fut) else None
        fut_next = float(fut["close"].iloc[1]) if len(fut) > 1 else None
        near_opt = opt[opt["expiry"] == opt["expiry"].min()] if len(opt) else opt
        call_oi = int(opt.loc[opt["option_type"] == "CE", "oi"].sum())
        put_oi = int(opt.loc[opt["option_type"] == "PE", "oi"].sum())
        atm, atm_iv = None, None
        if spot and len(near_opt):
            strikes = near_opt["strike"].unique()
            atm = float(strikes[np.argmin(np.abs(strikes - spot))])
            opt_exp = near_opt["expiry"].iloc[0]
            t = max((date.fromisoformat(opt_exp) - d).days, 0.5) / 365
            ivs = []
            for _, r in near_opt[near_opt["strike"] == atm].iterrows():
                v = implied_vol(r["close"], spot, atm, t, r["option_type"])
                if v:
                    ivs.append(v)
            atm_iv = round(float(np.mean(ivs)) * 100, 2) if ivs else None
        lots = g["lot"][g["lot"] > 0]
        rows.append({
            "date": d.isoformat(), "underlying": und, "kind": kind, "spot": spot, "near_expiry": near,
            "days_to_expiry": dte, "fut_close": fut_close, "fut_next_close": fut_next,
            "fut_oi": int(fut["oi"].sum()), "fut_chg_oi": int(fut["chg_oi"].sum()),
            "basis_pct": round((fut_close / spot - 1) * 100, 3) if fut_close and spot else None,
            "call_oi": call_oi, "put_oi": put_oi, "pcr": round(put_oi / call_oi, 3) if call_oi else None,
            "max_pain": max_pain(near_opt[["strike", "option_type", "oi"]]) if len(near_opt) else None,
            "atm_strike": atm, "atm_iv": atm_iv, "lot": int(lots.max()) if len(lots) else None,
        })
    return pd.DataFrame(rows)


def spot_lookup(con: sqlite3.Connection, d: date) -> dict[str, float]:
    ds = d.isoformat()
    out = {r[0]: r[1] for r in con.execute("SELECT symbol, close FROM daily_bars WHERE date=? AND series='EQ'", (ds,))}
    for und, name in INDEX_SPOT.items():
        r = con.execute("SELECT close FROM index_bars WHERE date=? AND lower(name)=lower(?)", (ds, name)).fetchone()
        if r:
            out[und] = r[0]
    return out


# ------------------------------------------------------------------ desk views

def chain(con: sqlite3.Connection, underlying: str, d: str | None = None, width: int = 12) -> dict:
    """Near-expiry option chain around ATM with IV and Greeks, from the latest stored day."""
    d = d or con.execute("SELECT MAX(date) FROM fo_bars WHERE underlying=?", (underlying,)).fetchone()[0]
    if not d:
        return {"error": f"no F&O data for {underlying}"}
    s = con.execute("SELECT * FROM fo_summary WHERE date=? AND underlying=?", (d, underlying)).fetchone()
    df = pd.read_sql_query("SELECT * FROM fo_bars WHERE date=? AND underlying=? AND instrument IN ('STO','IDO')",
                           con, params=[d, underlying])
    if df.empty or not s:
        return {"error": f"no option chain for {underlying} on {d}"}
    near = df["expiry"].min()
    df = df[df["expiry"] == near]
    spot = s["spot"]
    strikes = np.sort(df["strike"].unique())
    i = int(np.argmin(np.abs(strikes - spot)))
    keep = set(strikes[max(0, i - width): i + width + 1])
    t = max((date.fromisoformat(near) - date.fromisoformat(d)).days, 0.5) / 365
    rows = []
    for k in sorted(keep):
        row = {"strike": float(k)}
        for kind in ("CE", "PE"):
            r = df[(df["strike"] == k) & (df["option_type"] == kind)]
            if r.empty:
                continue
            r = r.iloc[0]
            iv = implied_vol(r["close"], spot, k, t, kind)
            g = greeks(spot, k, t, iv, kind) if iv else {}
            row[kind] = {"close": r["close"], "oi": int(r["oi"]), "chg_oi": int(r["chg_oi"]),
                         "volume": int(r["volume"]), "iv": round(iv * 100, 2) if iv else None, **g}
        rows.append(row)
    hist = pd.read_sql_query("SELECT date, pcr FROM fo_summary WHERE underlying=? ORDER BY date DESC LIMIT 500",
                             con, params=[underlying])
    return {"underlying": underlying, "date": d, "expiry": near, "spot": spot, "summary": dict(s),
            "pcr_reading": pcr_reading(s["pcr"], hist["pcr"]), "rows": rows}


def desk(con: sqlite3.Connection, d: str | None = None) -> dict:
    """Market-wide F&O view for one day: index PCR/max pain, stock OI build-ups, basis, calendar spreads."""
    d = d or con.execute("SELECT MAX(date) FROM fo_summary").fetchone()[0]
    if not d:
        return {"error": "no F&O data loaded"}
    prev = con.execute("SELECT MAX(date) FROM fo_summary WHERE date<?", (d,)).fetchone()[0]
    cur = pd.read_sql_query("SELECT * FROM fo_summary WHERE date=?", con, params=[d])
    out = {"date": d, "prev": prev, "indices": [], "buildups": {}, "calendar": []}
    if prev:
        pv = pd.read_sql_query("SELECT underlying, spot, fut_close, fut_oi FROM fo_summary WHERE date=?",
                               con, params=[prev])
        cur = cur.merge(pv.rename(columns={"spot": "p_spot", "fut_close": "p_fut", "fut_oi": "p_oi"}),
                        on="underlying", how="left")
        cur["price_chg_pct"] = (cur["fut_close"] / cur["p_fut"] - 1) * 100
        cur["oi_chg_pct"] = (cur["fut_oi"] / cur["p_oi"] - 1) * 100
        cur["buildup"] = [buildup(a, b) for a, b in zip(cur["price_chg_pct"], cur["oi_chg_pct"])]
        stocks = cur[cur["kind"] == "stock"].dropna(subset=["price_chg_pct", "oi_chg_pct"])
        for label in ("long build-up (bullish)", "short build-up (bearish)",
                      "short covering (bullish trend may end)", "long unwinding (bearish trend may end)"):
            g = stocks[stocks["buildup"] == label].assign(score=lambda x: x["oi_chg_pct"].abs())
            out["buildups"][label] = g.sort_values("score", ascending=False).head(10)[
                ["underlying", "fut_close", "price_chg_pct", "oi_chg_pct", "pcr"]].round(2).to_dict("records")
    for _, r in cur[cur["kind"] == "index"].iterrows():
        hist = pd.read_sql_query("SELECT pcr FROM fo_summary WHERE underlying=? ORDER BY date DESC LIMIT 500",
                                 con, params=[r["underlying"]])["pcr"]
        fv = fair_value(r["spot"], r["days_to_expiry"] or 0) if r["spot"] else None
        out["indices"].append({**{k: (None if pd.isna(v) else v) for k, v in r.items()
                                  if k in ("underlying", "spot", "fut_close", "basis_pct", "pcr", "max_pain",
                                           "atm_iv", "near_expiry", "days_to_expiry")},
                               "fair_value": round(fv, 2) if fv else None,
                               "pcr_reading": pcr_reading(r["pcr"], hist)})
    out["calendar"] = calendar_spreads(con, d)
    return out


def calendar_spreads(con: sqlite3.Connection, d: str, lookback: int = 200, top: int = 10) -> list[dict]:
    """Varsity ch.15: (near - next) futures spread vs its 200-day mean +/- 1 SD. Needs 60+ days of summaries."""
    df = pd.read_sql_query(
        "SELECT underlying, date, fut_close - fut_next_close AS spread FROM fo_summary "
        "WHERE date<=? AND fut_next_close IS NOT NULL ORDER BY date", con, params=[d])
    out = []
    for und, g in df.groupby("underlying"):
        g = g.tail(lookback)
        if len(g) < 60 or g["date"].iloc[-1] != d:
            continue
        hist = g["spread"].iloc[:-1]
        mu, sd = hist.mean(), hist.std()
        if not sd or pd.isna(sd):
            continue
        now = g["spread"].iloc[-1]
        z = (now - mu) / sd
        if abs(z) >= 1:
            out.append({"underlying": und, "spread": round(now, 2), "mean": round(mu, 2), "sd": round(sd, 2),
                        "z": round(z, 2), "days": len(g),
                        "signal": "sell spread (sell near, buy next)" if z > 0 else "buy spread (buy near, sell next)",
                        "exit": "at the mean"})
    return sorted(out, key=lambda x: -abs(x["z"]))[:top]
