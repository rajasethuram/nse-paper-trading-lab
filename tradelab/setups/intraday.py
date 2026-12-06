"""Intraday setups on 1-minute bars, evaluated on completed 5-minute bars. Long only to start.

  intra_orb15     15-minute opening range (09:15-09:30). First completed 5-minute bar that CLOSES
                  above the range high (a wick or equal close does not count). Stop = range midpoint
                  rounded down to tick; target 2R. Optional volume filter: bar volume >= 1.5x range bars' average.
  intra_vwap_pb   Trend: 5-minute close > VWAP, EMA21 > EMA50 (5-minute), NIFTY 50 above its own VWAP.
                  Pullback bar's low within 0.08% of VWAP and closes back above it. Stop = lowest low of the
                  last 3 five-minute bars rounded down; target 2R.

Entries only inside the entry window (config market.intraday_first_entry..last_entry).
Entry = open of the NEXT 1-minute bar after the signal bar completes (no fills at untraded prices).
"""
from __future__ import annotations

from datetime import time

import pandas as pd

from ..indicators import ema, resample_minutes, vwap
from ..market import entry_window, round_to_tick
from .base import Signal


def _in_window(ts: pd.Timestamp) -> bool:
    first, last = entry_window()
    return first <= ts.time() <= last


def orb15(symbol: str, bars1: pd.DataFrame, min_volume_x: float = 1.5) -> Signal | None:
    """bars1: one session of 1-minute bars up to 'now' (column dt), regular session only."""
    if bars1.empty:
        return None
    b5 = resample_minutes(bars1, 5)
    # a 5-minute bar is complete only if a later 1-minute bar exists past its end
    last_minute = bars1["dt"].iloc[-1]
    b5 = b5[b5["dt"] + pd.Timedelta(minutes=5) <= last_minute + pd.Timedelta(minutes=1)]
    rng = b5[b5["dt"].dt.time < time(9, 30)]
    if len(rng) < 3:
        return None
    hi, lo = float(rng["high"].max()), float(rng["low"].min())
    avg_vol = rng["volume"][rng["volume"] > 0].mean()
    for _, bar in b5[b5["dt"].dt.time >= time(9, 30)].iterrows():
        if bar["close"] > hi:
            bar_end = bar["dt"] + pd.Timedelta(minutes=5)
            if not _in_window(bar_end):
                return None
            vol_ok = pd.isna(avg_vol) or avg_vol == 0 or bar["volume"] >= min_volume_x * avg_vol
            if not vol_ok:
                return None  # first close above the range failed the volume check: no trade today
            entry_ref = float(bar["close"])
            stop = round_to_tick((hi + lo) / 2, "down")
            if stop >= entry_ref:
                return None
            target = round_to_tick(entry_ref + 2 * (entry_ref - stop), "down")
            return Signal(symbol, "intraday", "intra_orb15", "LONG", "equity_intraday", "next_bar_open",
                          stop=stop, target=target, ref_price=entry_ref,
                          score=round((entry_ref - hi) / hi * 100, 3),
                          reasons=[f"opening range {lo:.2f}-{hi:.2f} (09:15-09:30)",
                                   f"5-min bar closed {entry_ref:.2f} above range high at {bar_end:%H:%M}",
                                   f"volume {bar['volume'] / avg_vol:.1f}x range average" if avg_vol else "volume n/a"],
                          plan={"exit": "intraday", "signal_bar_end": bar_end.isoformat(), "target_rule": "2R",
                                "stop_rule": "opening range midpoint"})
    return None


def vwap_pullback(symbol: str, bars1: pd.DataFrame, nifty1: pd.DataFrame) -> Signal | None:
    """nifty1: NIFTY 50 1-minute bars of the same session (checked at each signal time, no look-ahead)."""
    if bars1.empty or nifty1.empty:
        return None
    b5 = resample_minutes(bars1, 5)
    last_minute = bars1["dt"].iloc[-1]
    b5 = b5[b5["dt"] + pd.Timedelta(minutes=5) <= last_minute + pd.Timedelta(minutes=1)].reset_index(drop=True)
    if len(b5) < 12:
        return None
    b5["vwap"] = vwap(b5)
    b5["ema21"] = ema(b5["close"], 21)
    b5["ema50"] = ema(b5["close"], 50)
    for i in range(len(b5)):
        bar = b5.iloc[i]
        bar_end = bar["dt"] + pd.Timedelta(minutes=5)
        if not _in_window(bar_end) or pd.isna(bar["ema50"]) or i < 3:
            continue
        trend = (bar["close"] > bar["vwap"] and bar["ema21"] > bar["ema50"]
                 and index_above_vwap(nifty1[nifty1["dt"] < bar_end]))
        touch = bar["low"] <= bar["vwap"] * 1.0008 and bar["close"] > bar["vwap"]
        if trend and touch:
            entry_ref = float(bar["close"])
            stop = round_to_tick(float(b5["low"].iloc[i - 2:i + 1].min()), "down")
            if stop >= entry_ref or (entry_ref - stop) / entry_ref < 0.0005:
                continue
            target = round_to_tick(entry_ref + 2 * (entry_ref - stop), "down")
            return Signal(symbol, "intraday", "intra_vwap_pb", "LONG", "equity_intraday", "next_bar_open",
                          stop=stop, target=target, ref_price=entry_ref, score=0.0,
                          reasons=[f"5-min close {entry_ref:.2f} above VWAP {bar['vwap']:.2f} after touching it",
                                   "EMA21 above EMA50 on 5-minute bars", "NIFTY 50 above its VWAP"],
                          plan={"exit": "intraday", "signal_bar_end": bar_end.isoformat(), "target_rule": "2R",
                                "stop_rule": "lowest low of last 3 five-minute bars"})
    return None


def index_above_vwap(index_bars1: pd.DataFrame) -> bool:
    """Index bars have no volume on the chart site, so use a time-weighted average price instead."""
    if index_bars1.empty:
        return False
    tp = (index_bars1["high"] + index_bars1["low"] + index_bars1["close"]) / 3
    return float(index_bars1["close"].iloc[-1]) > float(tp.mean())
