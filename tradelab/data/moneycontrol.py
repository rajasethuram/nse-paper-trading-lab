"""Moneycontrol public JSON used by its own stock pages (no login). Unofficial: personal, low-volume use only.

Every response is cached under data/cache/mc/ (1 day; the symbol -> Moneycontrol id map is kept for 30 days).
Pro-locked fields (displayLock = "Y") are never used. Nothing here is redistributed.
"""
from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path

import httpx

from ..config import path, settings

API = "https://api.moneycontrol.com"
PRICE = "https://priceapi.moneycontrol.com"
WWW = "https://www.moneycontrol.com"
_client: httpx.Client | None = None
_last = 0.0


def _http() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=20, follow_redirects=True, headers={
            "User-Agent": settings()["data"]["user_agent"], "Referer": WWW + "/", "Origin": WWW})
    return _client


def _cache_file(key: str) -> Path:
    p = path("cache_dir") / "mc" / (re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _get_json(url: str, key: str, ttl_hours: float = 24) -> dict | list | None:
    global _last
    f = _cache_file(key)
    if f.exists() and time.time() - f.stat().st_mtime < ttl_hours * 3600:
        return json.loads(f.read_text())
    gap = settings()["data"]["request_gap_seconds"]
    wait = _last + max(gap, 0.5) - time.time()
    if wait > 0:
        time.sleep(wait)
    _last = time.time()
    try:
        r = _http().get(url)
        if r.status_code != 200 or not r.text.strip():
            return None
        data = r.json()
    except (httpx.HTTPError, ValueError):
        return json.loads(f.read_text()) if f.exists() else None
    f.write_text(json.dumps(data))
    return data


def sc_id(symbol: str) -> str | None:
    """NSE symbol -> Moneycontrol id (e.g. HDFCBANK -> HDF01)."""
    data = _get_json(f"{WWW}/mccode/common/autosuggestion_solr.php?classic=true&query={symbol}&type=1&format=json",
                     f"map_{symbol}", ttl_hours=24 * 30)
    if not isinstance(data, list):
        return None
    for it in data:
        disp = html.unescape(it.get("pdt_dis_nm", ""))
        if re.search(rf"[ ,>]{re.escape(symbol)},", disp + ","):
            return it.get("sc_id")
    return None


def _ok(d):
    """Return data unless it is Pro-locked."""
    if not isinstance(d, dict):
        return None
    inner = d.get("data", d)
    if isinstance(inner, dict) and inner.get("displayLock") == "Y":
        inner = {k: v for k, v in inner.items() if k == "displayLock"}
        return None if len(inner) <= 1 else inner
    return inner


def quote(sid: str) -> dict | None:
    d = _get_json(f"{PRICE}/pricefeed/nse/equitycash/{sid}", f"quote_{sid}", ttl_hours=12)
    return d.get("data") if isinstance(d, dict) else None


def analyst_rating(sid: str) -> dict | None:
    return _ok(_get_json(f"{API}/mcapi/v1/stock/estimates/analyst-rating?deviceType=W&scId={sid}&ex=N",
                         f"rating_{sid}"))


def price_forecast(sid: str) -> dict | None:
    """1-year analyst target high/mean/low (graph history dropped: it is behind the Pro lock on the page)."""
    d = _get_json(f"{API}/mcapi/v1/stock/estimates/price-forecast?scId={sid}&ex=N&deviceType=W", f"target_{sid}")
    inner = d.get("data") if isinstance(d, dict) else None
    if not inner:
        return None
    return {k: inner.get(k) for k in ("high", "mean", "low")}


def consensus(sid: str) -> dict | None:
    return _ok(_get_json(f"{API}/mcapi/v1/stock/estimates/consensus?scId={sid}&ex=N&deviceType=W",
                         f"consensus_{sid}"))


def profit_history(sid: str) -> list[dict]:
    """Annual net profit: actuals where reported, else the analyst average (only the visible part)."""
    d = _get_json(f"{API}/mcapi/v1/stock/estimates/earning-forecast?scId={sid}&ex=N&deviceType=W&frequency=12"
                  f"&financialType=C", f"profit_{sid}")
    inner = d.get("data") if isinstance(d, dict) else None
    return (inner or {}).get("netProfit") or []


def reports(sid: str) -> dict | None:
    return _ok(_get_json(f"{API}/marketinsights/v1/markets/get-bse-reports?type=all&scId={sid}&limit=5",
                         f"reports_{sid}"))


def profile_bundle(symbol: str) -> dict:
    sid = sc_id(symbol)
    if not sid:
        return {"error": f"Moneycontrol id not found for {symbol}"}
    q = quote(sid) or {}
    keep = ("SC_FULLNM", "main_sector", "newSubsector", "SC_SUBSEC", "MKTCAP", "PE", "PECONS", "IND_PE", "PB",
            "PBCONS", "BV", "BVCONS", "DY", "CEPS", "FV", "52H", "52L", "cagr1Y", "cagr3Y", "cagr5Y", "cagr10Y",
            "AvgDelVolPer_20day", "MKT_LOT", "lastupd", "SHRS")
    return {"sc_id": sid, "source": "moneycontrol.com (unofficial, cached daily)",
            "quote": {k: q.get(k) for k in keep if k in q},
            "analyst_rating": analyst_rating(sid), "target_1y": price_forecast(sid),
            "consensus": consensus(sid), "net_profit": profit_history(sid), "reports": reports(sid)}
