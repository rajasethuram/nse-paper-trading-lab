"""Splits and bonuses from NSE's corporate-actions API, used to split-adjust prices.

NSE's UDiFF Bhavcopy does not always adjust PrvsClsgPric on an ex-date (HDFCBANK bonus 1:1 on 26 Aug 2025
shows prev close 1,964.10 and close 973.40), so we apply the price factor ourselves:
  Bonus a:b  -> factor b / (a + b)        (1:1 -> 0.5)
  Split Rs X to Rs Y face value -> Y / X  (10 -> 2 -> 0.2)
Rights issues, dividends and preference/debenture bonuses are ignored (small or not equity).
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta

import pandas as pd

from .nse_http import shared

URL = "https://www.nseindia.com/api/corporates-corporateActions?index=equities&from_date={frm}&to_date={to}"
SKIP = ("ncrps", "debenture", "preference", "ncd", "warrant")


def factor(subject: str) -> float | None:
    s = subject.lower()
    if any(k in s for k in SKIP):
        return None
    m = re.search(r"bonus\s*(\d+)\s*:\s*(\d+)", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return b / (a + b) if a > 0 and b > 0 else None
    m = re.search(r"(?:split|sub-division).*?rs\.?\s*([\d.]+).*?to\s*(?:rs\.?|re\.?)\s*([\d.]+)", s)
    if m:
        x, y = float(m.group(1)), float(m.group(2))
        return y / x if x > 0 and 0 < y < x else None
    return None


def fetch(con: sqlite3.Connection, start: date, end: date | None = None) -> int:
    """Load splits/bonuses month by month into corp_actions."""
    end = end or date.today() + timedelta(days=30)
    n, d = 0, start.replace(day=1)
    while d <= end:
        nxt = (d + timedelta(days=32)).replace(day=1)
        r = shared().get(URL.format(frm=f"{d:%d-%m-%Y}", to=f"{nxt - timedelta(days=1):%d-%m-%Y}"), api=True,
                         headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions"})
        rows = r.json() if r.status_code == 200 else []
        for x in rows if isinstance(rows, list) else []:
            f = factor(x.get("subject", ""))
            if f and x.get("exDate") and x.get("exDate") != "-":
                ex = datetime.strptime(x["exDate"], "%d-%b-%Y").date().isoformat()
                con.execute("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor, subject) VALUES (?,?,?,?)",
                            (x["symbol"], ex, f, x["subject"]))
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
