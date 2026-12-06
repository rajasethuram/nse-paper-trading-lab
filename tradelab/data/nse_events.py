"""Official company announcements from NSE (corporate filings), with the measured price reaction.

Reaction = the stock's return on the first session that could trade on the news (same day if filed before
15:30 IST, else the next session), and over 5 sessions, each minus Nifty 50's return (abnormal return).
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta

import pandas as pd

from ..config import path
from .nse_http import shared

URL = ("https://www.nseindia.com/api/corporate-announcements?index=equities&symbol={sym}"
       "&from_date={frm}&to_date={to}")


def announcements(symbol: str, days: int = 365, ttl_hours: float = 12) -> list[dict]:
    f = path("cache_dir") / "events" / f"{symbol}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and time.time() - f.stat().st_mtime < ttl_hours * 3600:
        return json.loads(f.read_text())
    to = date.today()
    frm = to - timedelta(days=days)
    try:
        r = shared().get(URL.format(sym=symbol, frm=f"{frm:%d-%m-%Y}", to=f"{to:%d-%m-%Y}"), api=True,
                         headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
        rows = r.json() if r.status_code == 200 else []
    except Exception:  # noqa: BLE001
        return json.loads(f.read_text()) if f.exists() else []
    out = [{"time": x.get("an_dt"), "subject": x.get("desc"), "text": (x.get("attchmntText") or "")[:300],
            "pdf": x.get("attchmntFile")} for x in rows if isinstance(x, dict)]
    f.write_text(json.dumps(out))
    return out


def with_reaction(events: list[dict], px: pd.DataFrame, nifty: pd.DataFrame) -> list[dict]:
    """px, nifty: columns date (ISO), ret (daily return, split-adjusted). Adds react_1d / react_5d (abnormal %)."""
    if px.empty:
        return events
    p = px.set_index("date")["ret"]
    n = nifty.set_index("date")["ret"] if not nifty.empty else pd.Series(dtype=float)
    days = list(p.index)
    out = []
    for e in events:
        try:
            t = datetime.strptime(e["time"], "%d-%b-%Y %H:%M:%S")
        except (TypeError, ValueError):
            out.append(e)
            continue
        first = t.date() if t.time() < datetime.strptime("15:30", "%H:%M").time() else t.date() + timedelta(days=1)
        idx = next((i for i, d in enumerate(days) if d >= first.isoformat()), None)
        r = dict(e)
        if idx is not None:
            win1 = days[idx:idx + 1]
            win5 = days[idx:idx + 5]
            a1 = p[win1].sum() - n.reindex(win1).fillna(0).sum()
            a5 = (1 + p[win5]).prod() - (1 + n.reindex(win5).fillna(0)).prod()
            r.update({"session": days[idx], "react_1d_pct": round(a1 * 100, 2),
                      "react_5d_pct": round(a5 * 100, 2) if len(win5) == 5 else None})
        out.append(r)
    return out
