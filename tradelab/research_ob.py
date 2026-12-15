"""Order blocks and liquidity sweeps ("smart money" chart zones), tested fairly. Paper-trading research only.

Order block (OB), the usual definition:
  Bullish OB = the last DOWN candle just before a strong UP move that breaks the recent high.
               Its high..low is the "zone where big money bought". When price later comes back into the zone,
               buy; stop just under the zone; target 2x the risk.
  Bearish OB = mirror image (last UP candle before a strong DOWN move that breaks the recent low) -> short.
  "Strong move" = the next 3 candles travel >= 1.5 x the average candle range (ATR-14) AND close beyond the
               highest high / lowest low of the previous 12 candles.
  Entry only on the FIRST return to the zone, at least 3 candles after it formed.

Liquidity sweep (the "liquidity trap"):
  Price dips below the lowest low of the previous 12 candles (stops get hit) and the same candle closes back above
  it. Buy the next candle; stop = sweep candle low; target 2x risk. Mirror for shorts.

Tested on:
  A. 5-minute candles, ~120 liquid NSE stocks, 16 Sep - 14 Dec 2026, intraday (out by 15:10), Rs 20,000 per trade.
  B. Daily candles, 5 years, stocks with turnover >= Rs 200 cr, hold up to 10 days, delivery charges.
Same fair test as the rest of the lab: full charges + slippage, first 70% and last 30% of days must each have
profit factor >= 1.10 with >= 20 trades, and the method must beat a luck check (same stop/target sizes on a
random stock at a random time).

FINDINGS (15 Dec 2026):
  Intraday 5-min: every version loses badly (order-block long PF 0.46, short 0.55, sweeps 0.22-0.27) and is no
  better than the random luck check. Stops are tiny (~0.3%), so charges eat everything.
  Daily 5-year order block (long, hold <= 10 days): 751 trades, 43% wins, PF 1.16 (first 70% 1.13, last 30% 1.23),
  beats random (PF 0.69). But ~Rs 34,000 in 5 years at Rs 20,000/trade; 2023 made it all (2022 -11k, 2024 0,
  2025 +3k, 2026 +9k), and 5 stocks give 81% of the profit. Weak and fragile. Daily sweeps fail (PF 0.76).
  Entry-bar fix: when filled mid-candle, the target is not counted on that same candle (it may have come first).
"""
from __future__ import annotations

import json
import random
from datetime import time

import pandas as pd

from . import charges as ch
from .config import path
from .paper import _slip
from .research_new3 import _five_min, verdict
from . import backtest_intraday as bt

PER_TRADE = 20000.0
FLAT = time(15, 10)


def pnl(entry: float, exit_: float, side: str, product: str = "equity_intraday") -> float:
    if side == "LONG":
        e, x = _slip(entry, product, "BUY"), _slip(exit_, product, "SELL")
    else:
        e, x = _slip(entry, product, "SELL"), _slip(exit_, product, "BUY")
    q = int(PER_TRADE // e)
    if q <= 0:
        return 0.0
    gross = (x - e) * q if side == "LONG" else (e - x) * q
    return gross - ch.round_trip(product, e, x, q, direction=side).total


def walk(bars: pd.DataFrame, start: int, entry: float, stop: float, target: float, side: str,
         max_bars: int | None = None, intraday: bool = True) -> float | None:
    """Exit price: stop / target / time. Same-bar stop+target -> assume stop (worst case)."""
    for k in range(start, len(bars) if max_bars is None else min(len(bars), start + max_bars)):
        b = bars.iloc[k]
        mid_bar_entry = k == start and abs(entry - float(b["open"])) > 1e-9
        if intraday and b["dt"].time() >= FLAT:
            return float(b["open"])
        lo, hi = float(b["low"]), float(b["high"])
        if side == "LONG":
            if lo <= stop:
                return min(stop, float(b["open"])) if k > start else stop
            if hi >= target and not mid_bar_entry:   # filled mid-bar: the high may have come before the fill
                return target
        else:
            if hi >= stop:
                return max(stop, float(b["open"])) if k > start else stop
            if lo <= target and not mid_bar_entry:
                return target
    return float(bars["close"].iloc[min(len(bars), start + (max_bars or len(bars))) - 1])


def signals(b: pd.DataFrame, look: int = 12, impulse: int = 3, k_atr: float = 1.5, intraday: bool = True):
    """Yield (kind, side, entry_index, entry_price, stop, target) for order blocks and sweeps."""
    o, h, l, c = (b[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    rng = pd.Series(h - l).rolling(14, min_periods=5).mean().to_numpy()
    n = len(b)
    out = []
    # ---- order blocks
    used_until = {"LONG": -1, "SHORT": -1}
    for i in range(look, n - impulse - 1):
        if pd.isna(rng[i]):
            continue
        j = i + impulse
        for side in ("LONG", "SHORT"):
            if side == "LONG":
                ok = c[i] < o[i] and c[j] - c[i] >= k_atr * rng[i] and c[j] > h[i - look:i].max()
                top, bot = h[i], l[i]
            else:
                ok = c[i] > o[i] and c[i] - c[j] >= k_atr * rng[i] and c[j] < l[i - look:i].min()
                top, bot = h[i], l[i]
            if not ok or i <= used_until[side]:
                continue
            for t in range(j + 3, n - 1):
                if intraday and b["dt"].iloc[t].time() >= time(14, 45):
                    break
                if side == "LONG" and l[t] <= top:
                    e = min(top, o[t])
                    if e <= bot:
                        break
                    stop = bot * 0.999
                    out.append(("order_block", side, t, e, stop, e + 2 * (e - stop)))
                    used_until[side] = t
                    break
                if side == "SHORT" and h[t] >= bot:
                    e = max(bot, o[t])
                    if e >= top:
                        break
                    stop = top * 1.001
                    out.append(("order_block", side, t, e, stop, e - 2 * (stop - e)))
                    used_until[side] = t
                    break
    # ---- liquidity sweeps
    last = {"LONG": -99, "SHORT": -99}
    for i in range(look, n - 1):
        if intraday and b["dt"].iloc[i].time() >= time(14, 45):
            break
        lo_prev, hi_prev = l[i - look:i].min(), h[i - look:i].max()
        if l[i] < lo_prev and c[i] > lo_prev and i - last["LONG"] > look:
            e, stop = o[i + 1], l[i]
            if e > stop:
                out.append(("sweep", "LONG", i + 1, e, stop, e + 2 * (e - stop)))
                last["LONG"] = i
        if h[i] > hi_prev and c[i] < hi_prev and i - last["SHORT"] > look:
            e, stop = o[i + 1], h[i]
            if e < stop:
                out.append(("sweep", "SHORT", i + 1, e, stop, e - 2 * (stop - e)))
                last["SHORT"] = i
    return out


def _luck(rng, pool, risk_pct, side, intraday=True, max_bars=None, product="equity_intraday"):
    b = rng.choice(pool)
    lim = len(b) - 2
    if intraday:
        lim = int((b["dt"].dt.time < time(14, 45)).sum()) - 1
    if lim < 15:
        return None
    t = rng.randint(14, lim)
    e = float(b["open"].iloc[t])
    r = e * risk_pct
    stop, tgt = (e - r, e + 2 * r) if side == "LONG" else (e + r, e - 2 * r)
    x = walk(b, t, e, stop, tgt, side, max_bars, intraday)
    return None if x is None else pnl(e, x, side, product)


def intraday(con) -> dict:
    _, data = _five_min(con)
    days = sorted({d for df in data.values() for d in df["dt"].dt.date})
    rng = random.Random(11)
    rows = {k: [] for k in ("order_block_LONG", "order_block_SHORT", "sweep_LONG", "sweep_SHORT")}
    luck = {k: [] for k in rows}
    for d in days:
        pool = {s: bt._day(df, d).reset_index(drop=True) for s, df in data.items()}
        pool = {s: b for s, b in pool.items() if len(b) >= 40}
        pl = list(pool.values())
        for s, b in pool.items():
            for kind, side, t, e, stop, tgt in signals(b):
                x = walk(b, t, e, stop, tgt, side)
                if x is None:
                    continue
                key = f"{kind}_{side}"
                rows[key].append({"date": d.isoformat(), "symbol": s, "pnl": pnl(e, x, side),
                                  "risk_pct": abs(e - stop) / e * 100})
                lp = _luck(rng, pl, abs(e - stop) / e, side)
                if lp is not None:
                    luck[key].append({"date": d.isoformat(), "pnl": lp})
    out = {}
    for k in rows:
        v = verdict(rows[k], luck[k])
        v["avg_risk_pct"] = round(sum(r["risk_pct"] for r in rows[k]) / max(1, len(rows[k])), 2)
        out[k] = v
    both = [r for k in rows for r in rows[k] if k.startswith("order_block")]
    out["order_block_ALL"] = verdict(both, luck["order_block_LONG"] + luck["order_block_SHORT"])
    return out


def daily(con) -> dict:
    """5-year daily version, long only (swing shorts are not possible in Indian cash), delivery charges."""
    df = pd.read_sql("SELECT symbol, date, open, high, low, close, turnover FROM daily_bars WHERE series='EQ' "
                     "ORDER BY symbol, date", con)
    big = df.groupby("symbol")["turnover"].median()
    big = set(big[big >= 2e9].index)
    rng = random.Random(5)
    rows, luck = {"order_block": [], "sweep": []}, {"order_block": [], "sweep": []}
    groups = {s: g.reset_index(drop=True) for s, g in df[df["symbol"].isin(big)].groupby("symbol") if len(g) > 300}
    pl = list(groups.values())
    for s, g in groups.items():
        g = g.assign(dt=pd.to_datetime(g["date"]))
        for kind, side, t, e, stop, tgt in signals(g, look=20, intraday=False):
            if side != "LONG":
                continue
            x = walk(g, t, e, stop, tgt, side, max_bars=10, intraday=False)
            rows[kind].append({"date": g["date"].iloc[t], "symbol": s,
                               "pnl": pnl(e, x, side, "equity_delivery")})
            b = rng.choice(pl).assign(dt=lambda z: pd.to_datetime(z["date"]))
            if len(b) > 40:
                tt = rng.randint(20, len(b) - 12)
                ee = float(b["open"].iloc[tt]); r = abs(e - stop) / e * ee
                xx = walk(b, tt, ee, ee - r, ee + 2 * r, "LONG", 10, False)
                luck[kind].append({"date": b["date"].iloc[tt], "pnl": pnl(ee, xx, "LONG", "equity_delivery")})
    return {k: verdict(rows[k], luck[k]) for k in rows}


def main():
    from .db import connect
    con = connect()
    res = {"intraday_5min": intraday(con), "daily_5yr": daily(con)}
    (path("cache_dir") / "research_ob.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
