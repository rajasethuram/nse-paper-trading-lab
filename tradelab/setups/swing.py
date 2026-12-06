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
from .. import indicators as ind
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
    # reference-book indicators
    d["sma20"] = sma(c, 20)
    d["ema4"], d["ema9"], d["ema18"] = ema(c, 4), ema(c, 9), ema(c, 18)
    m = ind.macd(c)
    d["macd_hist"] = m["hist"]
    bb = ind.bollinger(c)
    d["bb_upper"], d["bb_mid"], d["bb_width"] = bb["upper"], bb["mid"], bb["bandwidth"]
    d["bb_width_pct"] = d["bb_width"].rolling(120, min_periods=60).rank(pct=True)
    d["vol10"] = d["volume"].shift(1).rolling(10, min_periods=10).mean()
    d["regime"] = ind.regime(c)
    cd = ind.candles(d)
    d["bull_pattern"] = cd[["hammer", "bull_engulfing", "piercing", "morning_star", "bull_pin"]].any(axis=1)
    d["pattern_name"] = cd[["hammer", "bull_engulfing", "piercing", "morning_star", "bull_pin"]].idxmax(axis=1).where(
        d["bull_pattern"], "")
    return d


def _checklist(d: pd.DataFrame, rr: float) -> dict:
    """Varsity module 2 checklist on the signal bar. Returned in the plan; the scorecard can learn from it."""
    row = d.iloc[-1]
    sr = ind.support_resistance(d)
    sup = sr["support"]
    checks = {
        "candle_pattern": bool(d["bull_pattern"].iloc[-2:].any()),
        "near_support": bool(sup) and row["close"] / sup[0] - 1 <= 0.03,
        "volume_1_3x_10d": bool(pd.notna(row["vol10"]) and row["volume"] >= 1.3 * row["vol10"]),
        "dow_trend_up": row["regime"] == "bull",
        "indicators_confirm": bool(row["macd_hist"] > 0 and row["rsi14"] > 50),
        "rr_1_5": rr >= 1.5,
    }
    return {"checklist": checks, "checklist_score": sum(checks.values()),
            "atr14": round(float(row["atr14"]), 4)}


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

    reg = row["regime"]
    # NSE workbook: double MA crossover 5/20, taken only in a bull regime (regime toolkit: buy upside crossovers)
    if reg == "bull" and prev["sma5"] <= prev["sma20"] and row["sma5"] > row["sma20"]:
        stop = round_to_tick(close - 2 * a, "down")
        out.append(Signal(
            symbol, "swing", "swing_ma_cross_5_20", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round(rs * 100, 2),
            reasons=[f"SMA5 {row['sma5']:.2f} crossed above SMA20 {row['sma20']:.2f}", "regime bull"],
            plan={"exit": "target_stop", "max_days": 20, "stop_rule": "close - 2xATR14", "target_rule": "2R"}))

    # NSE workbook: triple EMA 4-9-18 newly aligned, bull regime
    if (reg == "bull" and row["ema4"] > row["ema9"] > row["ema18"]
            and not (prev["ema4"] > prev["ema9"] > prev["ema18"])):
        stop = round_to_tick(close - 2 * a, "down")
        out.append(Signal(
            symbol, "swing", "swing_triple_ema_4_9_18", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round(rs * 100, 2), reasons=["EMA4 > EMA9 > EMA18 newly aligned", "regime bull"],
            plan={"exit": "target_stop", "max_days": 20, "stop_rule": "close - 2xATR14", "target_rule": "2R"}))

    # RSI with regime-shifted bands: long when RSI14 crosses back above the lower band (40 in bull, 30 in range)
    lo_band, _ = ind.rsi_bands(reg)
    if reg in ("bull", "range") and prev["rsi14"] < lo_band <= row["rsi14"]:
        swing_low = float(d["low"].iloc[-5:].min())
        stop = round_to_tick(min(swing_low, close - 1.5 * a), "down")
        out.append(Signal(
            symbol, "swing", "swing_rsi_regime", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round(row["rsi14"] - lo_band, 2),
            reasons=[f"RSI14 {prev['rsi14']:.0f} -> {row['rsi14']:.0f} crossed back above {lo_band:.0f}",
                     f"regime {reg} (bands {ind.rsi_bands(reg)})"],
            plan={"exit": "target_stop", "max_days": 15, "stop_rule": "min(5-day low, close - 1.5xATR14)",
                  "target_rule": "2R"}))

    # Bollinger squeeze breakout: band width in the lowest 10% of 120 days yesterday, close above upper band
    # today on >= 1.3x 10-day volume (close outside band = continuation)
    if (reg != "bear" and pd.notna(prev["bb_width_pct"]) and prev["bb_width_pct"] <= 0.10
            and close > row["bb_upper"] and pd.notna(row["vol10"]) and row["volume"] >= 1.3 * row["vol10"]):
        stop = round_to_tick(min(float(row["bb_mid"]), close - a), "down")
        out.append(Signal(
            symbol, "swing", "swing_bb_squeeze", "LONG", "equity_delivery", "next_open",
            stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
            score=round((1 - prev["bb_width_pct"]) * 10 + row["volume"] / row["vol10"], 2),
            reasons=[f"band width in lowest {prev['bb_width_pct'] * 100:.0f}% of 120 days",
                     f"close {close:.2f} above upper band {row['bb_upper']:.2f}",
                     f"volume {row['volume'] / row['vol10']:.1f}x 10-day avg"],
            plan={"exit": "target_stop", "max_days": 20, "stop_rule": "min(mid band, close - ATR)",
                  "target_rule": "2R"}))

    # Candlestick confluence: bullish pattern yesterday, confirmed today (close above pattern high on 1.3x volume),
    # at a confluence level (SMA50, 3-touch support or Fibonacci 50/61.8) and not in a bear regime
    if reg != "bear" and bool(prev["bull_pattern"]) and close > prev["high"] and pd.notna(row["vol10"]) \
            and row["volume"] >= 1.3 * row["vol10"]:
        lvls = {"SMA50": prev["sma50"]}
        fib = ind.fibonacci(d.iloc[:-1])
        if fib["swing"] == "up":
            lvls.update({"fib 50%": fib["levels"]["50.0%"], "fib 61.8%": fib["levels"]["61.8%"]})
        for k, v in enumerate(ind.support_resistance(d.iloc[:-1])["support"][:2]):
            lvls[f"support {v}"] = v
        hit = [k for k, v in lvls.items() if pd.notna(v) and abs(prev["low"] / v - 1) <= 0.015]
        if hit:
            stop = round_to_tick(min(float(prev["low"]), float(row["low"])) - 0.1 * a, "down")
            out.append(Signal(
                symbol, "swing", "swing_candle_confluence", "LONG", "equity_delivery", "next_open",
                stop=stop, target=round_to_tick(close + 2 * (close - stop), "down"), ref_price=close,
                score=round(len(hit) + row["volume"] / row["vol10"], 2),
                reasons=[f"{prev['pattern_name']} on {prev['date']} confirmed today (close > its high)",
                         "confluence: " + ", ".join(hit), f"volume {row['volume'] / row['vol10']:.1f}x 10-day avg"],
                plan={"exit": "target_stop", "max_days": 15, "stop_rule": "below pattern low",
                      "target_rule": "2R"}))

    for sig in out:
        sig.plan.update(_checklist(d, sig.reward_risk))
    return out


def scan_panel(panel: pd.DataFrame) -> list[Signal]:
    """Scan every symbol in a multi-symbol panel (columns incl. symbol, date, OHLCV, turnover)."""
    from ..data.store import adjust
    signals: list[Signal] = []
    for sym, g in panel.groupby("symbol", sort=False):
        if g["series"].iloc[-1] != "EQ":
            continue
        signals.extend(scan_symbol(sym, adjust(g.reset_index(drop=True))))   # split/bonus-safe indicators
    return signals
