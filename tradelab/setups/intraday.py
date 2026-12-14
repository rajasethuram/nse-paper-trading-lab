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
    # today's 5-minute bars only: a strict 50-bar warm-up would mean no signal before 13:25, so start after 12 bars
    b5["ema21"] = b5["close"].ewm(span=21, min_periods=12).mean()
    b5["ema50"] = b5["close"].ewm(span=50, min_periods=12).mean()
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


def candle_support(symbol: str, bars1: pd.DataFrame, prev_day_low: float | None = None,
                   near_pct: float = 0.15, min_volume_x: float = 1.5) -> Signal | None:
    """intra_candle_sr - candle trading (Varsity Module 2 / Nison): a bullish 5-minute candle AT support.

    Pattern on a completed 5-minute bar: bullish engulfing (body covers the previous red body) or hammer
    (lower shadow >= 2x body, upper shadow <= body, close in the top third).
    Support: opening-range low, session VWAP, or the previous day's low; the pattern's low must be within
    near_pct % of one. Volume >= 1.5x the average of the previous 6 bars (a pattern without volume is noise).
    Stop = pattern low rounded down to tick; target 2R. Entry window and next-bar entry as the other setups.
    """
    if bars1.empty:
        return None
    b5 = resample_minutes(bars1, 5)
    last_minute = bars1["dt"].iloc[-1]
    b5 = b5[b5["dt"] + pd.Timedelta(minutes=5) <= last_minute + pd.Timedelta(minutes=1)].reset_index(drop=True)
    if len(b5) < 8:
        return None
    b5["vwap"] = vwap(b5)
    rng = b5[b5["dt"].dt.time < time(9, 30)]
    or_low = float(rng["low"].min()) if len(rng) else None
    for i in range(7, len(b5)):
        bar, prev = b5.iloc[i], b5.iloc[i - 1]
        bar_end = bar["dt"] + pd.Timedelta(minutes=5)
        if not _in_window(bar_end):
            continue
        o, h, l, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
        body = abs(c - o)
        rngb = h - l
        if rngb <= 0 or c <= o:
            continue
        engulf = prev["close"] < prev["open"] and o <= prev["close"] and c >= prev["open"]
        hammer = (min(o, c) - l) >= 2 * body and (h - max(o, c)) <= body and c >= l + rngb * 2 / 3
        if not (engulf or hammer):
            continue
        levels = {"opening-range low": or_low, "VWAP": float(bar["vwap"]), "previous day low": prev_day_low}
        near = [(n, v) for n, v in levels.items() if v and abs(l - v) / v * 100 <= near_pct]
        if not near:
            continue
        avg_v = b5["volume"].iloc[i - 6:i].mean()
        if not avg_v or bar["volume"] < min_volume_x * avg_v:
            continue
        stop = round_to_tick(l, "down")
        if stop >= c or (c - stop) / c < 0.0005:
            continue
        target = round_to_tick(c + 2 * (c - stop), "down")
        name = "bullish engulfing" if engulf else "hammer"
        return Signal(symbol, "intraday", "intra_candle_sr", "LONG", "equity_intraday", "next_bar_open",
                      stop=stop, target=target, ref_price=c, score=round(bar["volume"] / avg_v, 2),
                      reasons=[f"{name} 5-min candle closing {c:.2f} at {bar_end:%H:%M}",
                               "at support: " + ", ".join(f"{n} {v:.2f}" for n, v in near),
                               f"volume {bar['volume'] / avg_v:.1f}x the previous 6 bars"],
                      plan={"exit": "intraday", "signal_bar_end": bar_end.isoformat(), "target_rule": "2R",
                            "stop_rule": "pattern low", "pattern": name})
    return None


def widen_stop(sig: Signal, bars1: pd.DataFrame, atr_mult: float, min_pct: float = 0.0) -> Signal:
    """Give the trade room: the stop sits at least atr_mult x the 5-minute ATR (and min_pct % of price) below
    the entry reference; the target is re-set to 2R from the new stop. Fewer exits on normal wobbles,
    smaller position (risk per trade stays 1%). 0 = unchanged."""
    if not sig or (atr_mult <= 0 and min_pct <= 0) or sig.direction != "LONG":
        return sig                       # shorts are widened in the mirror (see vwap_rejection_short)
    b5 = resample_minutes(bars1, 5)
    end = pd.Timestamp((sig.plan or {}).get("signal_bar_end"))
    b5 = b5[b5["dt"] + pd.Timedelta(minutes=5) <= end]
    if len(b5) < 3:
        return sig
    tr = pd.concat([b5["high"] - b5["low"], (b5["high"] - b5["close"].shift()).abs(),
                    (b5["low"] - b5["close"].shift()).abs()], axis=1).max(axis=1)
    atr5 = float(tr.tail(14).mean())
    room = max(atr_mult * atr5, sig.ref_price * min_pct / 100)
    new_stop = round_to_tick(sig.ref_price - room, "down")
    if new_stop < sig.stop:
        sig.stop = new_stop
        sig.target = round_to_tick(sig.ref_price + 2 * (sig.ref_price - new_stop), "down")
        sig.plan["stop_rule"] = f"{sig.plan.get('stop_rule')}, widened to {atr_mult}x 5-min ATR"
    return sig


def mirror(bars1: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Reflect a session's prices around twice its open (p' = 2*open - p): a falling pattern becomes the
    same rising pattern, so tested long rules can be reused for shorts (research_shorts.py)."""
    c = 2 * float(bars1["open"].iloc[0])
    m = bars1.copy()
    m["open"], m["close"] = c - bars1["open"], c - bars1["close"]
    m["high"], m["low"] = c - bars1["low"], c - bars1["high"]
    return m, c


def vwap_rejection_short(symbol: str, bars1: pd.DataFrame, nifty1: pd.DataFrame,
                         atr_mult: float = 0.0) -> Signal | None:
    """short_vwap_pb - the VWAP pullback mirrored: downtrend (5-min close < VWAP, EMA21 < EMA50, NIFTY 50
    below its own average), price pulls UP to VWAP and closes back below it. Sell short at the next bar's
    open, stop above (the 3-bar high, widened to atr_mult x 5-min ATR), target 2R below.
    Tested 14 Dec 2026 on 61 days with the intraday filters: the only short method that made money in
    both the older and the newer part (PF 1.27 / 5.61). Bought back by the flat-by time at the latest."""
    if bars1.empty or nifty1.empty:
        return None
    mb, c = mirror(bars1)
    mn, _ = mirror(nifty1)
    s = vwap_pullback(symbol, mb, mn)
    if not s:
        return None
    s = widen_stop(s, mb, atr_mult)
    ref = round(c - s.ref_price, 2)
    stop = round_to_tick(c - s.stop, "up")
    target = round_to_tick(c - s.target, "up")          # nearer the entry: conservative
    if not (target < ref < stop):
        return None
    plan = dict(s.plan)
    plan.update({"stop_rule": "highest high of last 3 five-minute bars" +
                 (f", widened to {atr_mult}x 5-min ATR" if atr_mult > 0 else ""), "side": "short"})
    return Signal(symbol, "intraday", "short_vwap_pb", "SHORT", "equity_intraday", "next_bar_open",
                  stop=stop, target=target, ref_price=ref, score=0.0,
                  reasons=[f"5-min close {ref:.2f} below VWAP after pulling up to it",
                           "EMA21 below EMA50 on 5-minute bars", "NIFTY 50 below its average price",
                           "SHORT: sell first, buy back the same day"],
                  plan=plan)
