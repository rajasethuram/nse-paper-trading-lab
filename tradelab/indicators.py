"""Technical indicators on pandas Series/DataFrames (no TA-Lib needed).

All functions use only past and current bars: no look-ahead.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(avg_loss != 0, 100.0)


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()],
                     axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder's ATR."""
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP from typical price; df is one session of intraday bars."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    vol = df["volume"].clip(lower=0)
    cum_vol = vol.cumsum()
    return (tp * vol).cumsum() / cum_vol.replace(0, np.nan)


def resample_minutes(df: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """1-minute bars (column dt, naive IST) -> N-minute bars aligned to 09:15. Keeps only complete info."""
    x = df.set_index("dt")
    agg = x.resample(f"{minutes}min", origin=x.index[0].normalize() + pd.Timedelta(hours=9, minutes=15),
                     label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return agg.dropna(subset=["close"]).reset_index()


def pct_rank_return(close: pd.Series, n: int) -> pd.Series:
    return close / close.shift(n) - 1


# ------------------------------------------------------------------ from the reference books
# NSE workbook settings: MACD 12/26/9, Bollinger 20/2, Stochastic 14 (80/20), Williams %R 14, MFI 14 (80/20).

def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    sig = line.ewm(span=signal, adjust=False).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    up, lo = mid + k * sd, mid - k * sd
    return pd.DataFrame({"mid": mid, "upper": up, "lower": lo,
                         "pct_b": (close - lo) / (up - lo).replace(0, np.nan),
                         "bandwidth": (up - lo) / mid})


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    return (np.sign(close.diff()).fillna(0) * volume).cumsum()


def stochastic(df: pd.DataFrame, n: int = 14, d: int = 3) -> pd.DataFrame:
    lo, hi = df["low"].rolling(n).min(), df["high"].rolling(n).max()
    k = 100 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)
    return pd.DataFrame({"k": k, "d": k.rolling(d).mean()})


def williams_r(df: pd.DataFrame, n: int = 14) -> pd.Series:
    lo, hi = df["low"].rolling(n).min(), df["high"].rolling(n).max()
    return -100 * (hi - df["close"]) / (hi - lo).replace(0, np.nan)


def mfi(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3
    flow = tp * df["volume"]
    pos = flow.where(tp > tp.shift(), 0.0).rolling(n).sum()
    neg = flow.where(tp < tp.shift(), 0.0).rolling(n).sum()
    return 100 - 100 / (1 + pos / neg.replace(0, np.nan))


def candles(df: pd.DataFrame, trend_n: int = 10) -> pd.DataFrame:
    """Candlestick patterns per the reference rules. Each column is True on the pattern's last bar.

    Prior trend = close vs its close `trend_n` bars ago. Confirmation (next-day follow-through) is NOT applied
    here; setups that use a pattern must wait for it.
    """
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    rng = (h - l).replace(0, np.nan)
    upper = h - pd.concat([o, c], axis=1).max(axis=1)
    lower = pd.concat([o, c], axis=1).min(axis=1) - l
    down = c.shift() < c.shift(trend_n + 1)
    up = c.shift() > c.shift(trend_n + 1)
    bull, bear = c > o, c < o
    po, pc = o.shift(), c.shift()
    out = pd.DataFrame(index=df.index)
    out["hammer"] = down & (lower >= 2 * body) & (upper <= 0.3 * body.clip(lower=rng * 0.05)) & (body > 0)
    out["shooting_star"] = up & (upper >= 2 * body) & (lower <= 0.3 * body.clip(lower=rng * 0.05)) & (body > 0)
    out["bull_engulfing"] = down & bull & (pc < po) & (o <= pc) & (c >= po)
    out["bear_engulfing"] = up & bear & (pc > po) & (o >= pc) & (c <= po)
    out["piercing"] = down & bull & (pc < po) & (o < l.shift()) & (c > (po + pc) / 2) & (c < po)
    small_mid = (o.shift() - c.shift()).abs() <= 0.3 * (h.shift() - l.shift())
    out["morning_star"] = down.shift().fillna(False).astype(bool) & (c.shift(2) < o.shift(2)) & small_mid & bull & \
        (c > (o.shift(2) + c.shift(2)) / 2)
    out["evening_star"] = up.shift().fillna(False).astype(bool) & (c.shift(2) > o.shift(2)) & small_mid & bear & \
        (c < (o.shift(2) + c.shift(2)) / 2)
    out["inside_bar"] = (h < h.shift()) & (l > l.shift())
    out["bull_pin"] = (lower >= 2 * (h - l - lower)) & (lower >= 0.6 * rng)
    out["bear_pin"] = (upper >= 2 * (h - l - upper)) & (upper >= 0.6 * rng)
    return out.fillna(False)


def regime(close: pd.Series, n_long: int = 200, n_mid: int = 50) -> pd.Series:
    """Market state for the regime toolkit: bull / bear / range.

    bull: close > SMA200 and SMA50 rising over 20 bars; bear: close < SMA200 and SMA50 falling; else range.
    """
    s200, s50 = close.rolling(n_long).mean(), close.rolling(n_mid).mean()
    slope = s50 / s50.shift(20) - 1
    out = pd.Series("range", index=close.index)
    out[(close > s200) & (slope > 0.01)] = "bull"
    out[(close < s200) & (slope < -0.01)] = "bear"
    out[s200.isna()] = "unknown"
    return out


def rsi_bands(reg: str) -> tuple[float, float]:
    """NSE workbook: RSI bands shift to 70/40 in bull markets and 60/30 in bear markets."""
    return {"bull": (40.0, 70.0), "bear": (30.0, 60.0)}.get(reg, (30.0, 70.0))


def support_resistance(df: pd.DataFrame, lookback: int = 120, tol: float = 0.015, min_touches: int = 3,
                       min_gap: int = 5) -> dict:
    """Levels touched at least `min_touches` times, spaced at least `min_gap` bars apart (Varsity checklist).

    Uses swing lows/highs (a bar lower/higher than 2 bars each side) clustered within `tol`.
    """
    x = df.tail(lookback).reset_index(drop=True)
    lows = [i for i in range(2, len(x) - 2) if x.low[i] == x.low[i - 2:i + 3].min()]
    highs = [i for i in range(2, len(x) - 2) if x.high[i] == x.high[i - 2:i + 3].max()]

    def cluster(idx, col):
        levels = []
        for i in sorted(idx, key=lambda j: x[col][j]):
            p = x[col][i]
            for lv in levels:
                if abs(p / lv["price"] - 1) <= tol:
                    if all(abs(i - t) >= min_gap for t in lv["bars"]):
                        lv["bars"].append(i)
                        lv["price"] = float(np.mean([x[col][t] for t in lv["bars"]]))
                    break
            else:
                levels.append({"price": float(p), "bars": [i]})
        return [round(lv["price"], 2) for lv in levels if len(lv["bars"]) >= min_touches]

    last = float(x.close.iloc[-1]) if len(x) else float("nan")
    sup = sorted([p for p in cluster(lows, "low") if p <= last], reverse=True)
    res = sorted([p for p in cluster(highs, "high") if p >= last])
    return {"support": sup[:3], "resistance": res[:3]}


def fibonacci(df: pd.DataFrame, lookback: int = 120) -> dict:
    """Retracement levels 23.6/38.2/50/61.8% of the lookback swing (up-swing if the high came after the low)."""
    x = df.tail(lookback)
    hi_i, lo_i = x["high"].idxmax(), x["low"].idxmin()
    hi, lo = float(x["high"].max()), float(x["low"].min())
    upswing = hi_i > lo_i
    levels = {}
    for f in (0.236, 0.382, 0.5, 0.618):
        levels[f"{f * 100:.1f}%"] = round(hi - (hi - lo) * f if upswing else lo + (hi - lo) * f, 2)
    return {"swing": "up" if upswing else "down", "high": hi, "low": lo, "levels": levels}


def volume_price(price_chg: float, vol_ratio: float) -> str:
    """Varsity volume-price table. vol_ratio = today's volume / 10-day average."""
    hi = vol_ratio >= 1.3
    if price_chg > 0:
        return "bullish (price up, volume up)" if hi else "weak rise (volume low) - be cautious"
    if price_chg < 0:
        return "bearish (price down, volume up)" if hi else "weak selling (volume low)"
    return "flat"


def volatility_stop(entry: float, daily_sd: float, days: int, side: str = "long") -> float:
    """Varsity: holding-period vol = daily SD x sqrt(days); stop = entry x (1 -/+ that)."""
    move = daily_sd * np.sqrt(days)
    return entry * (1 - move) if side == "long" else entry * (1 + move)


def expected_range(price: float, daily_log_returns: pd.Series, days: int = 1, k: float = 1.0) -> tuple[float, float]:
    """Varsity: price x e^(mean +/- k x SD) over `days` (k=1 ~68%, k=2 ~95%)."""
    r = daily_log_returns.dropna()
    mu, sd = r.mean() * days, r.std() * np.sqrt(days)
    return float(price * np.exp(mu - k * sd)), float(price * np.exp(mu + k * sd))
