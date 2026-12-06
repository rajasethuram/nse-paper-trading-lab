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
