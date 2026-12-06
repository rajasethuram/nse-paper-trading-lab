"""Live and 1-minute data from NSE's own charting site (charting.nseindia.in).

Verified 6 Dec 2026 against Bhavcopy: daily closes match exactly for stocks and indices;
futures and options (e.g. NIFTY26DEC25700CE) return 1-minute OHLCV too.

Facts about this source (see reference notes):
- symbolsDynamic?symbol=X  -> symbol (e.g. RELIANCE-EQ), scripcode, type (Equity/Index/Futures/Options)
- symbolHistoricalData      -> 1-minute candles; token = base64("<scripcode>-<DDMMYYYY today>")
- timestamps are IST clock time written as if UTC; fromDate/toDate are given the same way
- the 09:00 pre-open bar opens at the previous close; real open = first bar at/after 09:15
- volume is not Bhavcopy volume (about 1.9x); use it only relative within the day
- keeps about one month: archive every day
"""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, time, timezone

from ..config import path, settings
from ..market import now
from .nse_http import shared


def _base() -> str:
    return settings()["data"]["chart_base"]


def _headers() -> dict:
    return {"Referer": _base() + "/", "Accept": "application/json"}


def _fake_utc(d: date, t: time) -> int:
    """Epoch seconds for IST clock time written as UTC (the chart site's convention)."""
    return int(datetime.combine(d, t, tzinfo=timezone.utc).timestamp())


def token(scripcode: str, today: date | None = None) -> str:
    today = today or now().date()
    return base64.b64encode(f"{scripcode}-{today:%d%m%Y}".encode()).decode()


_symbol_cache: dict[str, dict] | None = None


def _cache_file():
    return path("cache_dir") / "chart_symbols.json"


def resolve(symbol: str) -> dict | None:
    """Map our symbol (RELIANCE, NIFTY 50, NIFTY26DECFUT) to the chart site's record."""
    global _symbol_cache
    if _symbol_cache is None:
        f = _cache_file()
        _symbol_cache = json.loads(f.read_text()) if f.exists() else {}
    if symbol in _symbol_cache:
        return _symbol_cache[symbol]
    r = shared().get(f"{_base()}/v1/exchanges/symbolsDynamic", params={"symbol": symbol}, headers=_headers())
    if r.status_code != 200:
        return None
    data = (r.json() or {}).get("data") or []
    pick = (next((x for x in data if x["symbol"] == f"{symbol}-EQ"), None)
            or next((x for x in data if x["symbol"] == symbol), None))
    if not pick:
        return None
    _symbol_cache[symbol] = pick
    _cache_file().write_text(json.dumps(_symbol_cache))
    return pick


def candles(symbol: str, d: date, start: time = time(9, 0), end: time = time(16, 0),
            interval_seconds: int = 60) -> list[dict]:
    """1-minute candles for one session. Each: time (ms, IST-as-UTC), open, high, low, close, volume."""
    rec = resolve(symbol)
    if not rec:
        raise LookupError(f"chart site has no symbol {symbol}")
    params = {
        "token": token(rec["scripcode"]),
        "fromDate": _fake_utc(d, start), "toDate": _fake_utc(d, end),
        "symbol": rec["symbol"], "symbolType": rec["type"], "chartType": "I",
        "timeInterval": interval_seconds,
    }
    r = shared().get(f"{_base()}/v1/charts/symbolHistoricalData", params=params, headers=_headers())
    r.raise_for_status()
    body = r.json() or {}
    if not body.get("status"):
        return []
    return body.get("data") or []


def regular_session(bars: list[dict]) -> list[dict]:
    """Drop the 09:00-09:14 pre-open bars so the first bar is the real open."""
    out = []
    for b in bars:
        t = datetime.fromtimestamp(b["time"] / 1000, tz=timezone.utc).time()
        if time(9, 15) <= t <= time(15, 30):
            out.append(b)
    return out


def last_price(symbol: str) -> dict | None:
    """Latest traded price from today's last 1-minute bar, with its age."""
    today = now().date()
    bars = candles(symbol, today)
    if not bars:
        return None
    b = bars[-1]
    bar_time = datetime.fromtimestamp(b["time"] / 1000, tz=timezone.utc).replace(tzinfo=None)
    age = (now().replace(tzinfo=None) - bar_time).total_seconds()
    return {"symbol": symbol, "ltp": b["close"], "bar_time": bar_time.isoformat(timespec="seconds"),
            "age_seconds": max(0, int(age)), "source": "nse_chart"}
