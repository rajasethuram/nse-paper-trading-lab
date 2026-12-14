"""What the big players are doing, from NSE's free public files.

- participant_oi : daily open interest by FII / DII / Pro / Client in index & stock futures and options
                   (archive back 2+ years) -> are foreign funds net long or short the index?
- fii_dii        : daily cash-market buy / sell value of FIIs and DIIs (NSE gives today only; collected daily)
- big_deals      : bulk and block deals - named funds buying or selling a stock (today's file; collected daily)
Stock-level footprints already in the database: delivery % (shares actually taken) and stock futures OI.
"""
from __future__ import annotations

import csv
import io
import time
from datetime import date, timedelta

import httpx

from ..market import is_trading_day

UA = {"User-Agent": "Mozilla/5.0"}
ARCH = "https://nsearchives.nseindia.com/content"

SCHEMA = """
CREATE TABLE IF NOT EXISTS participant_oi (
  date TEXT NOT NULL, client TEXT NOT NULL,
  fut_idx_long INTEGER, fut_idx_short INTEGER, fut_stk_long INTEGER, fut_stk_short INTEGER,
  idx_call_long INTEGER, idx_put_long INTEGER, idx_call_short INTEGER, idx_put_short INTEGER,
  PRIMARY KEY (date, client));
CREATE TABLE IF NOT EXISTS fii_dii (
  date TEXT NOT NULL, category TEXT NOT NULL, buy REAL, sell REAL, net REAL, PRIMARY KEY (date, category));
CREATE TABLE IF NOT EXISTS big_deals (
  date TEXT NOT NULL, kind TEXT NOT NULL, symbol TEXT NOT NULL, client TEXT NOT NULL, side TEXT NOT NULL,
  qty INTEGER, price REAL, PRIMARY KEY (date, kind, symbol, client, side, qty));
"""


def ensure(con) -> None:
    con.executescript(SCHEMA)


def _num(x) -> int | None:
    try:
        return int(float(str(x).replace(",", "").strip()))
    except ValueError:
        return None


def participant_oi(con, d: date) -> int:
    ensure(con)
    r = httpx.get(f"{ARCH}/nsccl/fao_participant_oi_{d:%d%m%Y}.csv", headers=UA, timeout=30)
    if r.status_code != 200 or "Client Type" not in r.text:
        return 0
    rows = list(csv.reader(io.StringIO(r.text)))
    n = 0
    for row in rows:
        if row and row[0].strip() in ("Client", "DII", "FII", "Pro"):
            v = [_num(x) for x in row[1:9]]
            con.execute("INSERT OR REPLACE INTO participant_oi VALUES (?,?,?,?,?,?,?,?,?,?)", (d.isoformat(), row[0].strip(), *v))
            n += 1
    return n


def backfill_participant_oi(con, days: int = 760, progress=None) -> int:
    ensure(con)
    have = {r[0] for r in con.execute("SELECT DISTINCT date FROM participant_oi")}
    d, end, got = date.today() - timedelta(days=days), date.today(), 0
    while d <= end:
        if d.isoformat() not in have and d.weekday() < 5:
            try:
                got += 1 if participant_oi(con, d) else 0
            except httpx.HTTPError:
                pass
            time.sleep(0.35)
            if progress:
                progress(d)
        d += timedelta(days=1)
    con.commit()
    return got


def fii_dii(con) -> int:
    from .nse_http import shared
    ensure(con)
    r = shared().get("https://www.nseindia.com/api/fiidiiTradeReact")
    n = 0
    for x in r.json():
        dd = time.strptime(x["date"], "%d-%b-%Y")
        con.execute("INSERT OR REPLACE INTO fii_dii VALUES (?,?,?,?,?)",
                    (time.strftime("%Y-%m-%d", dd), x["category"], float(x["buyValue"]), float(x["sellValue"]),
                     float(x["netValue"])))
        n += 1
    return n


def deals(con) -> int:
    ensure(con)
    n = 0
    for kind in ("bulk", "block"):
        r = httpx.get(f"{ARCH}/equities/{kind}.csv", headers=UA, timeout=30)
        if r.status_code != 200 or "Symbol" not in r.text:
            continue
        for x in csv.DictReader(io.StringIO(r.text)):
            x = {k.strip(): (v or "").strip() for k, v in x.items() if k}
            try:
                dd = time.strftime("%Y-%m-%d", time.strptime(x["Date"].title(), "%d-%b-%Y"))
            except ValueError:
                continue
            con.execute("INSERT OR IGNORE INTO big_deals VALUES (?,?,?,?,?,?,?)",
                        (dd, kind, x["Symbol"], x["Client Name"], x["Buy/Sell"].upper(), _num(x["Quantity Traded"]),
                         float(x["Trade Price / Wght. Avg. Price"] or 0)))
            n += 1
    return n


def daily(con, d: date) -> str:
    """Evening collection; each part independent so one failure does not stop the others."""
    out = []
    for name, fn in (("participant OI", lambda: participant_oi(con, d)), ("FII/DII", lambda: fii_dii(con)),
                     ("bulk/block deals", lambda: deals(con))):
        try:
            out.append(f"{name} {fn()}")
        except Exception as exc:  # noqa: BLE001
            out.append(f"{name} failed ({exc.__class__.__name__})")
    con.commit()
    return ", ".join(out)


def fii_index_long_ratio(con, d: str) -> float | None:
    """FII share of long index futures (long / (long+short)) on the last day before d. >0.5 = net long."""
    r = con.execute("SELECT fut_idx_long, fut_idx_short FROM participant_oi WHERE client='FII' AND date<? "
                    "ORDER BY date DESC LIMIT 1", (d,)).fetchone()
    if not r or not (r[0] or 0) + (r[1] or 0):
        return None
    return r[0] / (r[0] + r[1])
