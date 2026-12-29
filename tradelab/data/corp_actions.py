"""Splits and bonuses from NSE's corporate-actions API, used to split-adjust prices.

NSE's UDiFF Bhavcopy does not always adjust PrvsClsgPric on an ex-date (HDFCBANK bonus 1:1 on 26 Aug 2025
shows prev close 1,964.10 and close 973.40), so we apply the price factor ourselves:
  Bonus a:b  -> factor b / (a + b)        (1:1 -> 0.5)
  Split Rs X to Rs Y face value -> Y / X  (10 -> 2 -> 0.2)
Rights issues, dividends and preference/debenture bonuses are ignored (small or not equity).
"""
from __future__ import annotations

import math
import re
import sqlite3
from datetime import date, datetime, timedelta

import pandas as pd

from .nse_http import shared

URL = "https://www.nseindia.com/api/corporates-corporateActions?index=equities&from_date={frm}&to_date={to}"
SKIP = ("ncrps", "debenture", "bonus deb", "preference", "ncd", "warrant")


def factor(subject: str) -> float | None:
    """What one old share is worth in new ones: 0.5 after a 1:1 bonus, 0.2 after a split from Rs 10 to Rs 2, 0.1 after both together.
    NSE's wording changes: 'Bonus 1:1', 'Bonus- 1:2', 'Fv Splt Frm Rs 10 To Rs 2', 'Face Value Split (Sub-Division) - From Rs 10/- ...'."""
    s = subject.lower()
    if any(k in s for k in SKIP):
        return None
    f = 1.0
    m = re.search(r"\bbon(?:us)?(?![a-z])[^\d/]*(\d+)\s*:\s*(\d+)", s)
    if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
        f *= int(m.group(2)) / (int(m.group(1)) + int(m.group(2)))
    m = re.search(r"(?:split|splt|sub-division|\bspl\b).*?\br[se]\.?\s*([\d.]+).*?to\s*(?:rs\.?|re\.?)\s*([\d.]+)", s)
    if m:
        x, y = float(m.group(1).strip(".") or 0), float(m.group(2).strip(".") or 0)
        f *= y / x if 0 < y < x else 1
    return f if f < 1 else None


def fetch(con: sqlite3.Connection, start: date, end: date | None = None) -> int:
    """Load splits/bonuses month by month into corp_actions."""
    end = end or date.today() + timedelta(days=30)
    n, d = 0, start.replace(day=1)
    while d <= end:
        nxt = (d + timedelta(days=32)).replace(day=1)
        r = shared().get(URL.format(frm=f"{d:%d-%m-%Y}", to=f"{nxt - timedelta(days=1):%d-%m-%Y}"), api=True,
                         headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions"})
        rows, same = r.json() if r.status_code == 200 else [], {}
        for x in rows if isinstance(rows, list) else []:
            f = factor(x.get("subject", ""))
            if f and x.get("exDate") and x.get("exDate") != "-":
                ex = datetime.strptime(x["exDate"], "%d-%b-%Y").date().isoformat()
                same.setdefault((x["symbol"], ex), {})[x["subject"].strip()] = f
        for (symbol, ex), notices in same.items():                   # a bonus and a split on the same day (Bosch, 23 Dec 2026) count both
            con.execute("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor, subject) VALUES (?,?,?,?)",
                        (symbol, ex, math.prod(notices.values()), " + ".join(notices)))
            n += 1
        d = nxt
    return n


def factors(con: sqlite3.Connection, symbols: list[str] | None = None) -> pd.DataFrame:
    q = "SELECT symbol, ex_date AS date, factor FROM corp_actions"
    df = pd.read_sql_query(q, con)
    return df[df["symbol"].isin(symbols)] if symbols else df


def fix_prev_close(df: pd.DataFrame, fac: pd.DataFrame) -> pd.DataFrame:
    """Where an ex-date's prev_close is unadjusted, multiply it by the factor. df: symbol, date, close, prev_close."""
    if fac.empty or df.empty:
        return df
    m = df.merge(fac, on=["symbol", "date"], how="left")
    f = m["factor"]
    raw = (m["close"] / m["prev_close"] - 1).abs()
    adj = (m["close"] / (m["prev_close"] * f) - 1).abs()
    use = f.notna() & (adj < raw)
    out = df.copy()
    out.loc[use.to_numpy(), "prev_close"] = (m["prev_close"] * f)[use].to_numpy()
    return out
