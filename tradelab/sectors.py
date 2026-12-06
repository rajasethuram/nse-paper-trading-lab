"""Sector per stock (Moneycontrol main_sector), cached in the DB for 30 days."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta


def sector_of(con: sqlite3.Connection, symbol: str, online: bool = True) -> str | None:
    if os.environ.get("TRADELAB_OFFLINE"):
        online = False
    con.execute("CREATE TABLE IF NOT EXISTS sectors (symbol TEXT PRIMARY KEY, sector TEXT, sub_sector TEXT, "
                "updated TEXT)")
    r = con.execute("SELECT sector, updated FROM sectors WHERE symbol=?", (symbol,)).fetchone()
    if r and (not online or datetime.fromisoformat(r["updated"]) > datetime.now() - timedelta(days=30)):
        return r["sector"]
    if not online:
        return r["sector"] if r else None
    from .data import moneycontrol
    sid = moneycontrol.sc_id(symbol)
    q = moneycontrol.quote(sid) if sid else None
    if not q:
        return r["sector"] if r else None
    con.execute("INSERT OR REPLACE INTO sectors(symbol, sector, sub_sector, updated) VALUES (?,?,?,?)",
                (symbol, q.get("main_sector"), q.get("newSubsector"), datetime.now().isoformat(timespec="seconds")))
    return q.get("main_sector")
