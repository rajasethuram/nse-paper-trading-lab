"""Quarterly financial results straight from NSE filings (XBRL), no third party.

From 2025 NSE files results as "Integrated Filing - Financials" (api/integrated-filing-results); older
quarters come from api/corporates-financial-results. Each filing links an XBRL file; we read the quarter's
own figures (context OneD): revenue from operations, profit before tax, net profit, basic EPS.
Consolidated is preferred; standalone is used when a company files no consolidated result.
Filings never change once made, so each XBRL is cached forever; the list is refreshed once a day.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from urllib.parse import quote

from ..config import path
from .nse_http import archive, shared

NEW = "https://www.nseindia.com/api/integrated-filing-results?index=equities&symbol={s}&type=Integrated%20Filing-%20Financials"
OLD = "https://www.nseindia.com/api/corporates-financial-results?index=equities&symbol={s}&period=Quarterly"
REF = {"Referer": "https://www.nseindia.com/companies-listing/corporate-integrated-filing"}
TAGS = {"revenue": ("RevenueFromOperations", "Income"), "pbt": ("ProfitBeforeTax", "ProfitLossFromOrdinaryActivitiesBeforeTax"),      # the second name is the one banks use
        "profit": ("ProfitLossForPeriod", "ProfitLossForThePeriod"), "eps": ("BasicEarningsLossPerShareFromContinuingOperations", "BasicEarningsPerShareAfterExtraordinaryItems")}


def _cache(name: str):
    d = path("cache_dir") / "results"
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def _filings(symbol: str) -> list[dict]:
    """[{quarter_end, consolidated, xbrl}] from both feeds, newest first, cached one day."""
    f = _cache(f"{symbol.replace('&', '_')}_list.json")
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return json.loads(f.read_text())
    out = []
    try:
        for x in (shared().get(NEW.format(s=quote(symbol)), api=True, headers=REF).json() or {}).get("data", []):
            if x.get("xbrl") and x.get("qe_Date"):
                out.append({"q": datetime.strptime(x["qe_Date"].title(), "%d-%b-%Y").date().isoformat(),
                            "cons": (x.get("consolidated") or "").lower().startswith("consol"), "xbrl": x["xbrl"]})
    except Exception:  # noqa: BLE001
        pass
    try:
        for x in shared().get(OLD.format(s=quote(symbol)), api=True, headers=REF).json() or []:
            if x.get("xbrl") and x.get("toDate") and (x.get("cumulative") or "").startswith("Non"):
                out.append({"q": datetime.strptime(x["toDate"], "%d-%b-%Y").date().isoformat(),
                            "cons": x.get("consolidated") == "Consolidated", "xbrl": x["xbrl"]})
    except Exception:  # noqa: BLE001
        pass
    if out:
        f.write_text(json.dumps(out))
    elif f.exists():
        return json.loads(f.read_text())
    return out


def _figures(xbrl_url: str) -> dict:
    f = _cache(re.sub(r"[^A-Za-z0-9_.]", "_", xbrl_url.rsplit("/", 1)[-1]) + ".json")
    vals = json.loads(f.read_text()) if f.exists() else {}
    if any(v is not None for v in vals.values()):
        return vals
    x = shared().get(archive(xbrl_url)).text
    for k, tags in TAGS.items():
        m = next(filter(None, (re.search(rf'<[A-Za-z\-]+:{tag}\b[^>]*contextRef="OneD"[^>]*>([^<]+)<', x) for tag in tags)), None)
        vals[k] = float(m.group(1)) if m else None
    f.write_text(json.dumps(vals))
    return vals


def quarterly(symbol: str, n: int = 8) -> list[dict]:
    """Latest n quarters, newest first. Money in Rs crore; YoY = same quarter a year earlier."""
    by_q: dict[str, dict] = {}
    for fl in _filings(symbol):                      # prefer consolidated for each quarter
        cur = by_q.get(fl["q"])
        if cur is None or (fl["cons"] and not cur["cons"]):
            by_q[fl["q"]] = fl
    qs = sorted(by_q, reverse=True)[: n + 4]
    rows = []
    for q in qs:
        try:
            v = _figures(by_q[q]["xbrl"])
        except Exception:  # noqa: BLE001
            continue
        cr = lambda x: None if x is None else round(x / 1e7, 1)       # noqa: E731
        rows.append({"quarter": q, "basis": "consolidated" if by_q[q]["cons"] else "standalone",
                     "revenue_cr": cr(v["revenue"]), "pbt_cr": cr(v["pbt"]), "profit_cr": cr(v["profit"]),
                     "eps": v["eps"]})
    idx = {r["quarter"]: r for r in rows}
    for r in rows:
        y = str(int(r["quarter"][:4]) - 1) + r["quarter"][4:]
        p = idx.get(y)
        for k in ("revenue_cr", "profit_cr"):
            a, b = r.get(k), (p or {}).get(k)
            r[k.replace("_cr", "_yoy_pct")] = round((a / b - 1) * 100, 1) if a is not None and b and b > 0 else None      # a loss the year before has no %
    return rows[:n]
