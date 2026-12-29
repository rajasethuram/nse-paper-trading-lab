"""One polite HTTP client for NSE sites.

- Browser-like headers; a cookie session is warmed on www.nseindia.com before /api calls.
- A minimum gap between requests (config data.request_gap_seconds) and retry with backoff.
- Unofficial endpoints: personal, low-volume use only. Nothing is redistributed.
"""
from __future__ import annotations

import re
import time

import httpx

from ..config import settings


class NseHttp:
    def __init__(self) -> None:
        d = settings()["data"]
        self.gap = float(d["request_gap_seconds"])
        self._last = 0.0
        self._warmed = False
        self.client = httpx.Client(
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=True,
            headers={
                "User-Agent": d["user_agent"],
                "Accept": "*/*",
                "Accept-Language": "en-IN,en;q=0.9",
            },
        )

    def _wait(self) -> None:
        delta = time.monotonic() - self._last
        if delta < self.gap:
            time.sleep(self.gap - delta)
        self._last = time.monotonic()

    def warm(self) -> None:
        """Visit an NSE page so the API calls carry the session cookies NSE expects."""
        if self._warmed:
            return
        self._wait()
        try:
            self.client.get("https://www.nseindia.com/market-data/live-equity-market",
                            headers={"Accept": "text/html"})
        except httpx.HTTPError:
            pass
        self._warmed = True

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None,
            retries: int = 3, api: bool = False) -> httpx.Response:
        if api:
            self.warm()
        last_exc: Exception | None = None
        for attempt in range(retries):
            self._wait()
            try:
                r = self.client.get(url, params=params, headers=headers)
                if r.status_code in (401, 403) and api and attempt == 0:
                    self._warmed = False
                    self.warm()
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    time.sleep(2 ** attempt * 2)
                    continue
                return r
            except httpx.HTTPError as exc:
                last_exc = exc
                time.sleep(2 ** attempt)
        if last_exc:
            raise last_exc
        return r  # last response (error status) for the caller to inspect

    def close(self) -> None:
        self.client.close()


_shared: NseHttp | None = None


def shared() -> NseHttp:
    global _shared
    if _shared is None:
        _shared = NseHttp()
    return _shared


def archive(url: str) -> str:
    """NSE's file archive has several names for the same files; this one is always reachable."""
    return re.sub(r"^https?://[a-z]*archives\.nseindia\.(in|com)", "https://nsearchives.nseindia.com", url)
