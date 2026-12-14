"""Two income ideas with outside evidence, tested on our own Indian data (paper-trading research only).

A. Overnight Nifty ETF ("most of Nifty's gain comes overnight": arXiv 2010.01727 and others)
   Buy NIFTYBEES / BANKBEES / JUNIORBEES at the close, sell at the next day's open. Rs 1 lakh per trade.
   Costs as an ETF delivery trade (BTST): stamp 0.015% on buy, STT 0.001% on sell, exchange + SEBI fees,
   GST, DP charge Rs 15.93 on the sell day, 0.01% slippage each side. Two brokerage cases: Rs 0 and Rs 20/order.

B. Weekly Nifty iron condor (option selling: wins often, rare big losses)
   At the close before expiry, sell a call ~X% above and a put ~X% below Nifty, buy protection 1% further out.
   Hold to expiry; settle on Nifty's closing value. 1 lot = 75. Prices = bhavcopy closing prices (no live
   bid/ask), 0.5 point slippage per leg, Rs 20 brokerage per leg, STT 0.1% on sold premium, 0.125% STT on
   in-the-money exercise, exchange fees + GST + stamp. Variants: 1 day before expiry (X=1%) and 3 days before (X=2%).

FINDINGS (14 Dec 2026):
  A. The ETF "open" price in the bhavcopy is often a stray first trade (open == day high on ~55% of days), which
     made overnight look like +0.6% a night. Re-tested on the clean index open: Nifty 50 overnight averages
     only +0.06% a night; after costs about Rs 0 (zero brokerage) or a loss (Rs 20/order). Nifty Bank: loss.
     Nifty Next 50 passed only with zero brokerage and earned ~0 in 2026. Not reliable.
  B. Weekly iron condor, 3 days before expiry at 2%: 84% winning weeks, passes the 70/30 test (PF 1.16 / 1.10),
     but only ~Rs 34,000 over 5 years for 1 lot, worst week -Rs 21,900, max drawdown -Rs 45,900; 2023-24 flat.
     1 day before at 1%: 83% wins but fails the last 30% (PF 1.08). Closing prices, not real bid/ask.

Fair test: profit factor >= 1.10 in both the first 70% and last 30% of the period, >= 20 trades each.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd

from .config import path


def stats(rows: list[dict]) -> dict:
    if not rows:
        return {"trades": 0}
    s = pd.Series([r["pnl"] for r in rows])
    w, l = s[s > 0].sum(), -s[s <= 0].sum()
    eq = s.cumsum()
    return {"trades": len(s), "win_rate": round((s > 0).mean() * 100, 1), "net": round(s.sum()),
            "avg": round(s.mean(), 1), "pf": round(w / l, 2) if l else None, "worst": round(s.min()),
            "max_drawdown": round((eq.cummax() - eq).max())}


def verdict(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: r["date"])
    if not rows:
        return {"passes": False}
    cut = rows[int(len(rows) * 0.7)]["date"]
    a, b = [r for r in rows if r["date"] < cut], [r for r in rows if r["date"] >= cut]
    sa, sb = stats(a), stats(b)
    ok = all((s.get("pf") or 0) >= 1.10 and s["trades"] >= 20 for s in (sa, sb))
    yrs = {}
    for r in rows:
        yrs.setdefault(r["date"][:4], []).append(r["pnl"])
    return {"all": stats(rows), "first_70": sa, "last_30": sb, "passes": ok,
            "per_year": {y: round(sum(v)) for y, v in yrs.items()}, "period": [rows[0]["date"], rows[-1]["date"]]}


# ------------------------------------------------------------------ A. overnight ETF

def _etf_cost(buy: float, sell: float, qty: int, brokerage_per_order: float) -> float:
    bv, sv = buy * qty, sell * qty
    exch = (bv + sv) * 0.0000297
    sebi = (bv + sv) * 0.000001
    brk = 2 * brokerage_per_order
    gst = 0.18 * (brk + exch + sebi)
    return bv * 0.00015 + sv * 0.00001 + exch + sebi + brk + gst + 15.93


def overnight(con) -> dict:
    out = {}
    for sym in ("NIFTYBEES", "BANKBEES", "JUNIORBEES"):
        px = pd.read_sql("SELECT date, open, close FROM daily_bars WHERE symbol=? AND series='EQ' ORDER BY date",
                         con, params=(sym,))
        for brk in (0, 20):
            rows = []
            for i in range(len(px) - 1):
                b = px.at[i, "close"] * 1.0001
                s = px.at[i + 1, "open"] * 0.9999
                q = int(100000 // b)
                rows.append({"date": px.at[i + 1, "date"], "pnl": (s - b) * q - _etf_cost(b, s, q, brk)})
            out[f"{sym}_brokerage_{brk}"] = verdict(rows)
        gross = [(px.at[i + 1, "open"] / px.at[i, "close"] - 1) * 100 for i in range(len(px) - 1)]
        out[f"{sym}_avg_overnight_move_pct"] = round(sum(gross) / len(gross), 4)
    return out


# ------------------------------------------------------------------ B. weekly iron condor

def _fo(d: date) -> pd.DataFrame:
    """Cached bhavcopy only (no downloads); NIFTY index options."""
    from .data import bhavcopy as bc
    c = path("cache_dir") / "bhav"
    if not ((c / f"fo_{d:%Y%m%d}.zip").exists() and (c / f"fo_{d:%Y%m%d}.zip").stat().st_size > 0) and \
            not (c / f"foold_{d:%Y%m%d}.zip").exists():
        return pd.DataFrame()
    try:
        df = bc.load_fo(d)
    except Exception:  # noqa: BLE001
        return pd.DataFrame()
    return df[(df["underlying"] == "NIFTY") & (df["instrument"] == "IDO")]


def _leg_cost(prem: float, sold: bool) -> float:
    v = prem * 75
    exch = v * 0.0003503
    return 20 + exch + 0.18 * (20 + exch) + (v * 0.001 if sold else v * 0.00003)


def iron_condor(con, days_before: int, x: float, wing: float = 0.01) -> dict:
    idx = pd.read_sql("SELECT date, close FROM index_bars WHERE name='Nifty 50' ORDER BY date", con)
    cal = list(idx["date"])
    close = dict(zip(idx["date"], idx["close"]))
    rows, seen = [], set()
    # likely weekly expiries: Thursday (Tuesday from Sep 2025), moved earlier on holidays
    likely = set()
    for c in cal:
        dd = date.fromisoformat(c)
        wd = 1 if dd >= date(2025, 9, 1) else 3
        tgt = dd + timedelta(days=(wd - dd.weekday()) % 7)
        on_or_before = [k for k in cal if tgt - timedelta(days=6) < date.fromisoformat(k) <= tgt]
        if on_or_before:
            likely.add(on_or_before[-1])
    entries = {cal.index(e) - days_before for e in likely if cal.index(e) - days_before >= 0}
    for i in sorted(entries):
        d = date.fromisoformat(cal[i])
        df = _fo(d)
        if df.empty:
            continue
        exp = sorted(e for e in df["expiry"].unique() if e > cal[i])
        if not exp:
            continue
        e = exp[0]
        if e not in close or e in seen:
            continue
        # entry must be exactly `days_before` trading days before expiry
        if e not in cal or cal.index(e) - i != days_before:
            continue
        seen.add(e)
        spot = close[cal[i]]
        ch = df[df["expiry"] == e]
        calls = ch[(ch["option_type"] == "CE") & (ch["close"] > 0)].set_index("strike")["close"]
        puts = ch[(ch["option_type"] == "PE") & (ch["close"] > 0)].set_index("strike")["close"]

        def pick(series, target, up):
            ks = sorted(k for k in series.index if (k >= target if up else k <= target))
            return (ks[0] if up else ks[-1]) if ks else None
        sc, sp = pick(calls, spot * (1 + x), True), pick(puts, spot * (1 - x), False)
        if sc is None or sp is None:
            continue
        lc, lp = pick(calls, sc + spot * wing, True), pick(puts, sp - spot * wing, False)
        if lc is None or lp is None:
            continue
        credit = calls[sc] + puts[sp] - calls[lc] - puts[lp] - 4 * 0.5
        if credit <= 0:
            continue
        st = close[e]
        payoff = -max(st - sc, 0) - max(sp - st, 0) + max(st - lc, 0) + max(lp - st, 0)
        itm_long = (max(st - lc, 0) + max(lp - st, 0)) * 75
        cost = _leg_cost(calls[sc], True) + _leg_cost(puts[sp], True) + _leg_cost(calls[lc], False) + \
            _leg_cost(puts[lp], False) + itm_long * 0.00125
        rows.append({"date": e, "pnl": (credit + payoff) * 75 - cost, "credit": round(credit, 1),
                     "max_loss": round(((lc - sc) - credit) * 75)})
    v = verdict(rows)
    v["avg_credit_points"] = round(sum(r["credit"] for r in rows) / len(rows), 1) if rows else None
    v["max_loss_per_trade"] = max((r["max_loss"] for r in rows), default=None)
    return v


def main():
    from .db import connect
    con = connect()
    res = {"overnight_etf": overnight(con),
           "iron_condor_1day_1pct": iron_condor(con, 1, 0.01),
           "iron_condor_3day_2pct": iron_condor(con, 3, 0.02)}
    (path("cache_dir") / "research_income.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
