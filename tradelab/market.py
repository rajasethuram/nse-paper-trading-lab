"""NSE market clock and exchange rules: hours, holidays, tick sizes, circuits.

All times are IST. Rules that change over time live in config/settings.toml or
data/cache/holidays.json so they can be refreshed without code changes.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import path, settings

IST = ZoneInfo("Asia/Kolkata")

# NSE equity tick sizes from 15 Apr 2025 (source: india-day-trader-skill, reviewed monthly by NSE).
# (upper price bound, tick). Broker instrument ticks win when known.
TICK_TABLE = [
    (250.0, 0.01),
    (1000.0, 0.05),
    (5000.0, 0.10),
    (10000.0, 0.50),
    (20000.0, 1.00),
    (math.inf, 5.00),
]

# INCOMPLETE fallback used only until the NSE holiday list is fetched (data.nse_http.refresh_holidays)
# or a bhavcopy fetch shows a day had no trading. Only dates confirmed in our sources are listed.
FALLBACK_HOLIDAYS_2026 = {"2026-01-26", "2026-10-02", "2026-10-20", "2026-12-25"}


def now() -> datetime:
    return datetime.now(IST)


def _t(key: str) -> time:
    hh, mm = settings()["market"][key].split(":")
    return time(int(hh), int(mm))


def holidays() -> set[str]:
    f = path("cache_dir") / "holidays.json"
    if f.exists():
        try:
            return set(json.loads(f.read_text())["dates"])
        except (ValueError, KeyError):
            pass
    return set(FALLBACK_HOLIDAYS_2026)


def save_holidays(dates: list[str], source: str) -> None:
    f = path("cache_dir") / "holidays.json"
    f.write_text(json.dumps({"dates": sorted(set(dates)), "source": source,
                             "saved_at": now().isoformat()}, indent=1))


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in holidays()


def previous_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def session_state(ts: datetime | None = None) -> str:
    """closed | pre_open | open | post_close"""
    ts = (ts or now()).astimezone(IST)
    if not is_trading_day(ts.date()):
        return "closed"
    t = ts.time()
    if t < _t("pre_open_start"):
        return "closed"
    if t < _t("open"):
        return "pre_open"
    if t < _t("close"):
        return "open"
    return "post_close"


def market_status(ts: datetime | None = None) -> dict:
    ts = (ts or now()).astimezone(IST)
    state = session_state(ts)
    reason = ""
    if not is_trading_day(ts.date()):
        reason = "Weekend" if ts.weekday() >= 5 else "NSE holiday"
    return {"state": state, "is_open": state == "open", "reason": reason,
            "next_session": next_trading_day(ts.date()).isoformat(),
            "as_of": ts.isoformat(timespec="seconds")}


def tick_size(price: float) -> float:
    for bound, tick in TICK_TABLE:
        if price < bound:
            return tick
    return TICK_TABLE[-1][1]


def round_to_tick(price: float, mode: str = "nearest", tick: float | None = None) -> float:
    """mode: nearest | down | up. Stops for longs round down, targets round down (conservative)."""
    tick = tick or tick_size(price)
    q = price / tick
    n = {"nearest": round(q), "down": math.floor(q + 1e-9), "up": math.ceil(q - 1e-9)}[mode]
    return round(n * tick, 2)


def circuit_limits(prev_close: float, band_pct: float | None) -> tuple[float, float] | None:
    """Price band around previous close, rounded inside the band. None = no band (F&O stocks)."""
    if not band_pct:
        return None
    lo = round_to_tick(prev_close * (1 - band_pct / 100), "up")
    hi = round_to_tick(prev_close * (1 + band_pct / 100), "down")
    return lo, hi


def near_upper_circuit(price: float, upper: float | None, within_pct: float = 1.0) -> bool:
    return upper is not None and price >= upper * (1 - within_pct / 100)


def flat_by(is_cas_stock: bool) -> time:
    """Time our intraday positions must be closed (before the broker's square-off)."""
    return _t("flat_by_cas" if is_cas_stock else "flat_by_other")


def entry_window() -> tuple[time, time]:
    return _t("intraday_first_entry"), _t("intraday_last_entry")
