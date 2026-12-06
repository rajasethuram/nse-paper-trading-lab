"""Swing setups on daily bars. Signal at the close; entry at the next session's open.

Starter set (chosen 6 Dec 2026; see product outline):
  swing_breakout20  close above the prior 20-day high close, volume >= 1.5x 50-day average, uptrend
  swing_ema20_pullback  uptrend, low touches EMA20 and close holds above it
  swing_rsi2_dip    uptrend (close > SMA200), RSI(2) < 10; exit when close > SMA5 or after 10 days

Uptrend filter (market-lab): close > SMA200, SMA50 > SMA200, EMA20 > SMA50.
Liquidity: price >= min_price and 20-day average turnover >= min_turnover_cr.
"""
from __future__ import annotations

import pandas as pd

from ..config import settings
from ..indicators import atr, ema, pct_rank_return, rsi, sma
from ..market import round_to_tick
from .base import Signal

WARMUP = 210


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Add the indicator columns every swing setup needs. df: one symbol, sorted by date."""
    d = df.copy()
    c = d["close"]
    d["sma5"] = sma(c, 5)
    d["ema20"] = ema(c, 20)
    d["sma50"] = sma(c, 50)
    d["sma200"] = sma(c, 200)
    d["atr14"] = atr(d, 14)
    d["rsi2"] = rsi(c, 2)
    d["rsi14"] = rsi(c, 14)
    d["hh20_prev"] = c.shift(1).rolling(20, min_periods=20).max()
    d["vol50"] = d["volume"].shift(1).rolling(50, min_periods=50).mean()
    d["turn20_cr"] = d["turnover"].rolling(20, min_periods=20).mean() / 1e7
    d["rs63"] = pct_rank_return(c, 63)
    d["uptrend"] = (c > d["sma200"]) & (d["sma50"] > d["sma200"]) & (d["ema20"] > d["sma50"])
    return d


def _liquid(row: pd.Series) -> bool:
    lq = settings()["liquidity"]
    return row["close"] >= lq["min_price"] and (row["turn20_cr"] or 0) >= lq["min_turnover_cr"]


def scan_symbol(symbol: str, df: pd.DataFrame) -> list[Signal]:
    """Evaluate the last bar of df. df must hold at least WARMUP bars of one symbol."""
    if len(df) < WARMUP:
        return []
    d = enrich(df)
    row = d.iloc[-1]
    prev = d.iloc[-2]
    if pd.isna(row["sma200"]) or pd.isna(row["atr14"]) or not _liquid(row):
        return []
    out: list[Signal] = []
    close, a = float(row["close"]), float(row["atr14"])
    rs = float(row["rs63"]) if pd.notna(row["rs63"]) else 0.0

    if (row["uptrend"] and close > row["hh20_prev"] and pd.notna(row["vol50"])
            and row["volume"] >= 1.5 * row["vol50"]):
        stop = round_to_tick(close - 2 * a, "down")
        out.append(Signal(
            symbol, "swing", "swing_breakout20", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round(rs * 100 + min(row["volume"] / row["vol50"], 5), 2),
            reasons=[f"close {close:.2f} above 20-day high close {row['hh20_prev']:.2f}",
                     f"volume {row['volume'] / row['vol50']:.1f}x 50-day average",
                     "uptrend: close > SMA200, SMA50 > SMA200, EMA20 > SMA50",
                     f"63-day return {rs * 100:.1f}%"],
            plan={"exit": "target_stop", "max_days": 20, "stop_rule": "close - 2xATR14", "target_rule": "2R"}))

    if (row["uptrend"] and row["low"] <= row["ema20"] * 1.003 and close > row["ema20"]
            and prev["close"] > prev["ema20"]):
        swing_low = float(d["low"].iloc[-3:].min())
        stop = round_to_tick(min(swing_low, close - 1.0 * a), "down")
        out.append(Signal(
            symbol, "swing", "swing_ema20_pullback", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round(rs * 100, 2),
            reasons=[f"low {row['low']:.2f} touched EMA20 {row['ema20']:.2f}, close held above",
                     "uptrend: close > SMA200, SMA50 > SMA200, EMA20 > SMA50",
                     f"63-day return {rs * 100:.1f}%"],
            plan={"exit": "target_stop", "max_days": 20, "stop_rule": "min(3-day low, close - 1xATR14)",
                  "target_rule": "2R"}))

    if close > row["sma200"] and pd.notna(row["rsi2"]) and row["rsi2"] < 10:
        stop = round_to_tick(close - 2.5 * a, "down")
        out.append(Signal(
            symbol, "swing", "swing_rsi2_dip", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 1.5 * (close - stop), "down"), ref_price=close,
            score=round(10 - float(row["rsi2"]), 2),
            reasons=[f"RSI(2) {row['rsi2']:.1f} below 10", f"close {close:.2f} above SMA200 {row['sma200']:.2f}"],
            plan={"exit": "mean_reversion", "max_days": 10, "exit_rule": "close > SMA5",
                  "stop_rule": "close - 2.5xATR14", "target_rule": "1.5R cap"}))
    return out


def scan_panel(panel: pd.DataFrame) -> list[Signal]:
    """Scan every symbol in a multi-symbol panel (columns incl. symbol, date, OHLCV, turnover)."""
    signals: list[Signal] = []
    for sym, g in panel.groupby("symbol", sort=False):
        if g["series"].iloc[-1] != "EQ":
            continue
        signals.extend(scan_symbol(sym, g.reset_index(drop=True)))
    return signals
