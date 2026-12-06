"""SQLite storage (Mac-first). Plain sqlite3 so nothing extra is needed to run.

The prediction ledger is append-only: predictions are never edited except for
their status fields, and every change is written to the log table.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .config import path

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_bars (
  symbol TEXT NOT NULL, date TEXT NOT NULL, series TEXT,
  open REAL, high REAL, low REAL, close REAL, prev_close REAL,
  volume INTEGER, turnover REAL, trades INTEGER, isin TEXT,
  PRIMARY KEY (symbol, date)
);
CREATE INDEX IF NOT EXISTS daily_bars_date ON daily_bars(date);

CREATE TABLE IF NOT EXISTS daily_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_date TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, rank INTEGER, prob REAL,
  ref_close REAL, ref_date TEXT, reasons TEXT, model TEXT, trained_through TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  close REAL, ret_pct REAL, hit INTEGER, net_pct REAL,
  UNIQUE (session_date, symbol, side)
);

CREATE TABLE IF NOT EXISTS index_bars (
  name TEXT NOT NULL, date TEXT NOT NULL,
  open REAL, high REAL, low REAL, close REAL, prev_close REAL,
  PRIMARY KEY (name, date)
);

CREATE TABLE IF NOT EXISTS fo_bars (
  date TEXT NOT NULL, ticker TEXT NOT NULL, instrument TEXT, underlying TEXT,
  expiry TEXT, strike REAL, option_type TEXT,
  open REAL, high REAL, low REAL, close REAL, settle REAL, underlying_price REAL,
  oi INTEGER, chg_oi INTEGER, volume INTEGER, turnover REAL, lot INTEGER,
  PRIMARY KEY (date, ticker)
);
CREATE INDEX IF NOT EXISTS fo_bars_und ON fo_bars(underlying, date);

CREATE TABLE IF NOT EXISTS corp_actions (
  symbol TEXT NOT NULL, ex_date TEXT NOT NULL, factor REAL NOT NULL, subject TEXT,
  PRIMARY KEY (symbol, ex_date)
);

CREATE TABLE IF NOT EXISTS delivery (
  symbol TEXT NOT NULL, date TEXT NOT NULL, deliv_qty REAL, deliv_pct REAL,
  PRIMARY KEY (symbol, date)
);

CREATE TABLE IF NOT EXISTS fo_summary (
  date TEXT NOT NULL, underlying TEXT NOT NULL, kind TEXT,          -- kind: stock | index
  spot REAL, near_expiry TEXT, days_to_expiry INTEGER,
  fut_close REAL, fut_next_close REAL, fut_oi INTEGER, fut_chg_oi INTEGER, basis_pct REAL,
  call_oi INTEGER, put_oi INTEGER, pcr REAL, max_pain REAL, atm_strike REAL, atm_iv REAL, lot INTEGER,
  PRIMARY KEY (date, underlying)
);

CREATE TABLE IF NOT EXISTS intraday_bars (
  symbol TEXT NOT NULL, ts INTEGER NOT NULL,          -- epoch seconds of IST clock time (NSE chart style)
  open REAL, high REAL, low REAL, close REAL, volume INTEGER, source TEXT,
  PRIMARY KEY (symbol, ts)
);

CREATE TABLE IF NOT EXISTS predictions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, session_date TEXT NOT NULL,
  symbol TEXT NOT NULL, style TEXT NOT NULL, setup TEXT NOT NULL, direction TEXT NOT NULL,
  product TEXT NOT NULL, trigger_type TEXT NOT NULL, trigger_price REAL,
  stop REAL NOT NULL, target REAL NOT NULL, valid_until TEXT NOT NULL,
  score REAL, reasons TEXT, plan TEXT, regime TEXT, data_source TEXT,
  status TEXT NOT NULL DEFAULT 'pending',            -- pending | triggered | expired | blocked
  status_note TEXT, trade_id INTEGER
);
CREATE INDEX IF NOT EXISTS predictions_status ON predictions(status);
CREATE UNIQUE INDEX IF NOT EXISTS predictions_once ON predictions(session_date, symbol, setup);

CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prediction_id INTEGER, symbol TEXT NOT NULL, setup TEXT, style TEXT, product TEXT NOT NULL,
  direction TEXT NOT NULL, qty INTEGER NOT NULL,
  entry_time TEXT NOT NULL, entry_price REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL,
  risk_per_unit REAL NOT NULL, plan TEXT, session_date TEXT,
  exit_time TEXT, exit_price REAL, exit_reason TEXT,
  gross_pnl REAL, charges REAL, charges_detail TEXT, net_pnl REAL, r_gross REAL, r_net REAL,
  mae REAL, mfe REAL, status TEXT NOT NULL DEFAULT 'open', flags TEXT, data_source TEXT
);
CREATE INDEX IF NOT EXISTS trades_status ON trades(status);

CREATE TABLE IF NOT EXISTS log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, level TEXT NOT NULL,
  kind TEXT NOT NULL, message TEXT NOT NULL, detail TEXT
);
CREATE INDEX IF NOT EXISTS log_ts ON log(ts);

CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


def connect(db_path: str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(db_path or path("db"), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    return con


@contextmanager
def session(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    con = connect(db_path)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def log(con: sqlite3.Connection, level: str, kind: str, message: str, detail: dict | None = None) -> None:
    from .market import now
    con.execute("INSERT INTO log(ts, level, kind, message, detail) VALUES (?,?,?,?,?)",
                (now().isoformat(timespec="seconds"), level, kind, message,
                 json.dumps(detail, default=str) if detail else None))


def kv_get(con: sqlite3.Connection, k: str, default: str | None = None) -> str | None:
    row = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default


def kv_set(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT INTO kv(k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
