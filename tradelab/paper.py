"""Paper broker: prediction ledger, honest fills, exits, charges and R scoring.

Honesty rules (product outline, "Rules that keep results honest"):
- predictions are written before the trigger; one per (session, symbol, setup)
- entries fill at a real traded price after the trigger (next open / next bar open) plus slippage
- a gap through the stop fills at the open; if stop and target are both inside one bar, the stop wins
- full charges on both sides; results stored gross and net, in rupees and in R
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime

import pandas as pd

from .config import settings
from . import charges as ch
from . import risk
from .db import log
from .market import now
from .setups.base import Signal


def _np(o):
    """numpy scalars (np.bool_, np.float64, np.int64) inside plans -> plain Python for JSON."""
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(f"not JSON serializable: {type(o).__name__}")


def record_prediction(con: sqlite3.Connection, sig: Signal, session_date: str, valid_until: str,
                      data_source: str, regime: dict | None = None) -> int | None:
    try:
        cur = con.execute(
            "INSERT INTO predictions(created_at, session_date, symbol, style, setup, direction, product, "
            "trigger_type, trigger_price, stop, target, valid_until, score, reasons, plan, regime, data_source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (now().isoformat(timespec="seconds"), session_date, sig.symbol, sig.style, sig.setup, sig.direction,
             sig.product, sig.trigger_type, sig.trigger_price if sig.trigger_price is not None else sig.ref_price,
             sig.stop, sig.target, valid_until, sig.score, json.dumps(sig.reasons, default=_np), json.dumps(sig.plan, default=_np),
             json.dumps(regime or {}), data_source))
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None  # already predicted this setup for this symbol and session


def signal_from_row(p: sqlite3.Row) -> Signal:
    return Signal(p["symbol"], p["style"], p["setup"], p["direction"], p["product"], p["trigger_type"],
                  stop=p["stop"], target=p["target"], ref_price=p["trigger_price"], score=p["score"] or 0,
                  reasons=json.loads(p["reasons"] or "[]"), plan=json.loads(p["plan"] or "{}"))


def _slip(price: float, product: str, side: str) -> float:
    pct = ch.slippage_pct(product) / 100
    return price * (1 + pct) if side == "BUY" else price * (1 - pct)


def open_trade(con: sqlite3.Connection, pred: sqlite3.Row, entry_time: str, raw_price: float,
               session_date: str, lot: int = 1, upper_circuit: float | None = None,
               series: str = "EQ", data_source: str = "") -> int | None:
    """Fill a pending prediction at a real price. Returns trade id, or None if the risk gate blocked it."""
    sig = signal_from_row(pred)
    side = "BUY" if sig.direction == "LONG" else "SELL"
    price = round(_slip(raw_price, sig.product, side), 2)
    if sig.direction == "LONG" and price <= sig.stop:
        con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                    (f"opened at/below stop ({raw_price})", pred["id"]))
        log(con, "info", "blocked", f"{sig.symbol} {sig.setup}: open {raw_price} already through stop {sig.stop}")
        return None
    if sig.direction == "SHORT" and price >= sig.stop:
        con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                    (f"opened at/above stop ({raw_price})", pred["id"]))
        log(con, "info", "blocked", f"{sig.symbol} {sig.setup}: open {raw_price} already through stop {sig.stop}")
        return None
    acct = risk.account_state(con, session_date, "intraday" if sig.style == "intraday" else "swing")
    if sig.setup == "intra_brain_short":
        acct.exposure_ceiling = 1.0            # market mood limits BUYING on weak days; these are sells, tested on all days
    qty = risk.size(sig, price, acct, lot)
    blocks = risk.gate(sig, price, qty, acct, datetime.fromisoformat(entry_time), upper_circuit, series)
    if not blocks and qty > 0:
        try:                                  # results events and correlation with what we already hold
            from . import guards
            from datetime import date as _date
            for reason in (guards.event_block(con, sig.symbol, _date.fromisoformat(session_date[:10]), sig.style),
                           guards.correlation_block(con, sig.symbol, session_date[:10])):
                if reason:
                    blocks.append(reason)
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "risk", f"{sig.symbol}: event/correlation check skipped ({exc})")
    if not blocks and qty > 0:
        try:                                  # sector cap: shrink the position to fit; block only if < 1 unit fits
            sec, room = risk.sector_room(con, sig.symbol, acct.capital, acct.book)
            if qty * price > room:
                fit = int(room // (price * lot)) * lot
                if fit < lot:
                    blocks.append(f"sector {sec} is full (max {settings()['account'].get('max_sector_pct', 10):.0f}% "
                                  f"of capital)")
                else:
                    log(con, "info", "risk", f"{sig.symbol}: qty {qty} -> {fit} to keep sector {sec} within cap")
                    qty = fit
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "risk", f"{sig.symbol}: sector check skipped ({exc})")
    if blocks:
        con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                    ("; ".join(blocks), pred["id"]))
        log(con, "info", "blocked", f"{sig.symbol} {sig.setup}: " + "; ".join(blocks))
        return None
    cur = con.execute(
        "INSERT INTO trades(prediction_id, symbol, setup, style, product, direction, qty, entry_time, entry_price, "
        "stop, target, risk_per_unit, plan, session_date, status, data_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pred["id"], sig.symbol, sig.setup, sig.style, sig.product, sig.direction, qty, entry_time, price,
         sig.stop, sig.target, abs(price - sig.stop), json.dumps(sig.plan, default=_np), session_date, "open", data_source))
    con.execute("UPDATE predictions SET status='triggered', trade_id=? WHERE id=?", (cur.lastrowid, pred["id"]))
    log(con, "info", "entry", f"{sig.symbol} {sig.setup}: {'BUY' if sig.direction == 'LONG' else 'SELL SHORT'} {qty} @ {price} (raw {raw_price}), "
                              f"stop {sig.stop}, target {sig.target}")
    return cur.lastrowid


def close_trade(con: sqlite3.Connection, trade: sqlite3.Row, exit_time: str, raw_price: float, reason: str,
                mae: float | None = None, mfe: float | None = None, flags: list[str] | None = None) -> None:
    long = trade["direction"] == "LONG"
    exit_side = "SELL" if long else "BUY"
    # a target is a resting limit order: no slippage; stops, time and EOD exits are market orders
    price = raw_price if reason == "target" else round(_slip(raw_price, trade["product"], exit_side), 2)
    qty, entry = trade["qty"], trade["entry_price"]
    gross = (price - entry) * qty if long else (entry - price) * qty
    c = ch.round_trip(trade["product"], entry, price, qty, trade["direction"])
    net = gross - c.total
    risk_rs = trade["risk_per_unit"] * qty
    con.execute(
        "UPDATE trades SET exit_time=?, exit_price=?, exit_reason=?, gross_pnl=?, charges=?, charges_detail=?, "
        "net_pnl=?, r_gross=?, r_net=?, mae=?, mfe=?, status='closed', flags=? WHERE id=?",
        (exit_time, price, reason, round(gross, 2), c.total, json.dumps(c.as_dict()), round(net, 2),
         round(gross / risk_rs, 3) if risk_rs else None, round(net / risk_rs, 3) if risk_rs else None,
         mae, mfe, json.dumps(flags or []), trade["id"]))
    log(con, "info", "exit", f"{trade['symbol']} {trade['setup']}: {reason} @ {price}, net {net:,.2f} "
                             f"({net / risk_rs if risk_rs else 0:+.2f}R)")


def _trail_exit(entry: float, stop: float, atr: float, bars: pd.DataFrame, max_days: int) -> dict | None:
    """Let winners run: no fixed target. Once price reaches +1R the stop moves to break-even, then trails
    2.5 ATR behind the highest high. Same rule as the 2-year test (research_ideas._trail_exit_swing)."""
    r0, hi, mae, mfe = entry - stop, entry, 0.0, 0.0
    for i, b in enumerate(bars.itertuples(index=False)):
        o = b.open if i > 0 else entry
        why = "stop" if stop < entry else "trail_stop"
        if o <= stop:
            return {"date": b.date, "price": o, "reason": why + "_gap", "mae": min(mae, o - entry), "mfe": mfe}
        mae, mfe = min(mae, b.low - entry), max(mfe, b.high - entry)
        if b.low <= stop:
            return {"date": b.date, "price": stop, "reason": why, "mae": mae, "mfe": mfe}
        hi = max(hi, b.high)
        if hi >= entry + r0:
            stop = max(stop, entry, hi - 2.5 * atr)
        if i + 1 >= max_days:
            return {"date": b.date, "price": b.close, "reason": "time", "mae": mae, "mfe": mfe}
    return None


def daily_exit(trade: sqlite3.Row, bars: pd.DataFrame, sma5: pd.Series | None = None) -> dict | None:
    """Walk daily bars AFTER the entry day (entry day included from its open). Returns the exit or None.

    bars: rows with date, open, high, low, close; first row = entry day.
    """
    plan = json.loads(trade["plan"] or "{}")
    max_days = int(plan.get("max_days", 20))
    stop, target = trade["stop"], trade["target"]
    entry = trade["entry_price"]
    if plan.get("exit") == "trail" and plan.get("atr14"):
        return _trail_exit(entry, stop, float(plan["atr14"]), bars, max_days)
    be_r = settings()["account"].get("breakeven_after_r", 0) or 0
    r0 = entry - stop
    mae = mfe = 0.0
    for i, b in enumerate(bars.itertuples(index=False)):
        if i > 0 and be_r and stop < entry and prev_close >= entry + be_r * r0:
            stop = entry          # trail to breakeven, decided at yesterday's close, active from today's open
        o = b.open if i > 0 else entry  # on entry day we are in from the open (entry already at open)
        if i > 0 and o <= stop:
            return {"date": b.date, "price": o, "reason": "stop_gap" if stop < entry else "breakeven_gap",
                    "mae": min(mae, o - entry), "mfe": mfe}
        if i > 0 and o >= target:
            return {"date": b.date, "price": o, "reason": "target_gap", "mae": mae, "mfe": max(mfe, o - entry)}
        mae, mfe = min(mae, b.low - entry), max(mfe, b.high - entry)
        if b.low <= stop:
            return {"date": b.date, "price": stop, "reason": "stop" if stop < entry else "breakeven",
                    "mae": mae, "mfe": mfe}
        if b.high >= target:
            return {"date": b.date, "price": target, "reason": "target", "mae": mae, "mfe": mfe}
        if plan.get("exit") == "mean_reversion" and sma5 is not None and i < len(sma5):
            s5 = sma5.iloc[i]
            if pd.notna(s5) and b.close > s5:
                return {"date": b.date, "price": b.close, "reason": "mean_reverted", "mae": mae, "mfe": mfe}
        if i + 1 >= max_days:
            return {"date": b.date, "price": b.close, "reason": "time", "mae": mae, "mfe": mfe}
        prev_close = b.close
    return None


def intraday_exit(trade: sqlite3.Row, bars1: pd.DataFrame, flat_by: pd.Timestamp,
                  session_complete: bool) -> dict | None:
    """Walk 1-minute bars after the entry minute. Exit at stop, target, or flat-by time.
    mae/mfe are in favourable-direction rupees per share (negative = against us) for longs and shorts."""
    stop, target, entry = trade["stop"], trade["target"], trade["entry_price"]
    if trade["direction"] == "SHORT":
        return _intraday_exit_short(stop, target, entry, trade["entry_time"], bars1, flat_by, session_complete)
    entry_dt = pd.Timestamp(trade["entry_time"]).tz_localize(None)
    after = bars1[bars1["dt"] >= entry_dt]
    mae = mfe = 0.0
    for i, b in enumerate(after.itertuples(index=False)):
        if b.dt >= flat_by:
            return {"time": b.dt, "price": b.open, "reason": "flat_by", "mae": mae, "mfe": mfe}
        if i > 0 and b.open <= stop:
            return {"time": b.dt, "price": b.open, "reason": "stop_gap", "mae": min(mae, b.open - entry), "mfe": mfe}
        mae, mfe = min(mae, b.low - entry), max(mfe, b.high - entry)
        if b.low <= stop:
            return {"time": b.dt, "price": stop, "reason": "stop", "mae": mae, "mfe": mfe}
        if b.high >= target:
            return {"time": b.dt, "price": target, "reason": "target", "mae": mae, "mfe": mfe}
    if session_complete and len(after):
        last = after.iloc[-1]
        return {"time": last["dt"], "price": last["close"], "reason": "session_end", "mae": mae, "mfe": mfe}
    return None


def _intraday_exit_short(stop: float, target: float, entry: float, entry_time: str, bars1: pd.DataFrame,
                         flat_by: pd.Timestamp, session_complete: bool) -> dict | None:
    """Short: stop is ABOVE entry, target BELOW. If both sit inside one bar, the stop wins (honesty rule)."""
    entry_dt = pd.Timestamp(entry_time).tz_localize(None)
    after = bars1[bars1["dt"] >= entry_dt]
    mae = mfe = 0.0
    for i, b in enumerate(after.itertuples(index=False)):
        if b.dt >= flat_by:
            return {"time": b.dt, "price": b.open, "reason": "flat_by", "mae": mae, "mfe": mfe}
        if i > 0 and b.open >= stop:
            return {"time": b.dt, "price": b.open, "reason": "stop_gap", "mae": min(mae, entry - b.open), "mfe": mfe}
        mae, mfe = min(mae, entry - b.high), max(mfe, entry - b.low)
        if b.high >= stop:
            return {"time": b.dt, "price": stop, "reason": "stop", "mae": mae, "mfe": mfe}
        if b.low <= target:
            return {"time": b.dt, "price": target, "reason": "target", "mae": mae, "mfe": mfe}
    if session_complete and len(after):
        last = after.iloc[-1]
        return {"time": last["dt"], "price": last["close"], "reason": "session_end", "mae": mae, "mfe": mfe}
    return None


def signal_dict(sig: Signal) -> dict:
    d = asdict(sig)
    d["reward_risk"] = round(sig.reward_risk, 2)
    return d
