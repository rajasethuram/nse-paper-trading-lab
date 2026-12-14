"""Upstox historical candles (official API v3) -> 5-minute bars on disk, for long intraday research.

Token: ~/.tradelab/upstox_token (read-only Analytics token, never committed, never printed).
Limits (Upstox docs): 1-15 minute candles from Jan 2022, at most 1 month per request; 500 requests/min,
2000 per 30 min -> we pace at ~1 request/second.
Output: data/upstox_5m/<SYMBOL>.csv.gz with columns dt (IST, naive), open, high, low, close, volume.
"""
from __future__ import annotations

import time as _time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
import pandas as pd

from ..config import ROOT

TOKEN_FILE = Path.home() / ".tradelab" / "upstox_token"
OUT = ROOT / "data" / "upstox_5m"
API = "https://api.upstox.com/v3/historical-candle"


def _token() -> str:
    return TOKEN_FILE.read_text().strip()


def _months(start: date, end: date):
    d = date(start.year, start.month, 1)
    while d <= end:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield max(d, start), min(nxt - timedelta(days=1), end)
        d = nxt


def candles(key: str, start: date, end: date, client: httpx.Client, minutes: int = 5) -> pd.DataFrame:
    """All `minutes` candles for an instrument key between two dates (one request per month)."""
    frames = []
    for a, b in _months(start, end):
        url = f"{API}/{quote(key, safe='')}/minutes/{minutes}/{b.isoformat()}/{a.isoformat()}"
        for attempt in range(5):
            r = client.get(url)
            if r.status_code == 429:                 # rate limited: wait and retry
                _time.sleep(30 * (attempt + 1))
                continue
            break
        r.raise_for_status()
        rows = r.json().get("data", {}).get("candles", [])
        if rows:
            frames.append(pd.DataFrame(rows, columns=["dt", "open", "high", "low", "close", "volume", "oi"]))
        _time.sleep(1.0)
    if not frames:
        return pd.DataFrame(columns=["dt", "open", "high", "low", "close", "volume"])
    df = pd.concat(frames)
    df["dt"] = pd.to_datetime(df["dt"]).dt.tz_localize(None)
    return df.drop(columns="oi").sort_values("dt").drop_duplicates("dt").reset_index(drop=True)


def universe(con, n: int = 150) -> list[tuple[str, str]]:
    """(symbol, instrument key) for the n most traded EQ stocks over the last 60 sessions, plus NIFTY 50."""
    rows = con.execute(
        "SELECT symbol, MAX(isin) isin, AVG(turnover) t FROM daily_bars WHERE series='EQ' AND date >= "
        "(SELECT date FROM (SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT 60) ORDER BY date LIMIT 1) "
        "AND isin IS NOT NULL AND isin != '' GROUP BY symbol ORDER BY t DESC LIMIT ?", (n,)).fetchall()
    return [("NIFTY 50", "NSE_INDEX|Nifty 50")] + [(r["symbol"], f"NSE_EQ|{r['isin']}") for r in rows]


def backfill(con, n: int = 150, start: date = date(2022, 1, 1), end: date | None = None, log=print) -> dict:
    """Download missing symbols (skip ones already on disk). Safe to stop and re-run."""
    OUT.mkdir(parents=True, exist_ok=True)
    end = end or date.today() - timedelta(days=1)
    done, failed = 0, []
    with httpx.Client(timeout=60, headers={"Accept": "application/json",
                                          "Authorization": f"Bearer {_token()}"}) as client:
        for i, (sym, key) in enumerate(universe(con, n)):
            f = OUT / f"{sym.replace(' ', '_')}.csv.gz"
            if f.exists():
                continue
            try:
                df = candles(key, start, end, client)
                df.to_csv(f, index=False)
                done += 1
                log(f"{i + 1}/{n + 1} {sym}: {len(df)} bars")
            except Exception as exc:  # noqa: BLE001
                failed.append(sym)
                log(f"{i + 1}/{n + 1} {sym}: FAILED {str(exc)[:120]}")
    return {"downloaded": done, "failed": failed}


def load(symbol: str) -> pd.DataFrame:
    f = OUT / f"{symbol.replace(' ', '_')}.csv.gz"
    return pd.read_csv(f, parse_dates=["dt"]) if f.exists() else pd.DataFrame()
