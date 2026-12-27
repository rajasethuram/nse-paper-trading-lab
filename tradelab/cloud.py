"""Cloud runner: the whole evening job in a fresh cloud session, with no phone or laptop.

A cloud session starts empty and is thrown away afterwards, so everything the lab knows lives in a
PRIVATE git repository (the "store"), cloned at TRADELAB_CLOUD_STORE:
  market/<table>/<YYYY-MM-DD>.csv.gz   one small file per session for daily_bars, index_bars, delivery,
                                       fo_summary (end-of-day market data; enough history for the
                                       200-day average and the models)
  state/<table>.json.gz                trades, predictions, calls, post-mortems, news, learning (kv),
                                       corporate actions: the lab's memory
  reports/                             the reports the evening job writes
The store must be private: it holds the trading results in plain form.

  python -m tradelab cloud-seed   write the store from the local database (once)
  python -m tradelab cloud-run    restore -> eod (swing trades, learning, calls, report) -> save -> push

Intraday (minute-by-minute) trading does not run in the cloud: it needs a machine awake all session.
Paper trading only. Nothing here places real orders.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import date
from pathlib import Path

from .config import path
from .db import log, session

MARKET_TABLES = ("daily_bars", "index_bars", "delivery", "fo_summary")
STATE_TABLES = ("mom_positions", "mom_orders", "mom_nav", "trades", "predictions", "daily_calls", "postmortems", "morning_news", "kv", "corp_actions",
                "sectors")
KEEP_SESSIONS = 450          # market history restored into a fresh database (SMA200 needs 200+)


def store_dir() -> Path:
    p = os.environ.get("TRADELAB_CLOUD_STORE")
    if not p:
        raise SystemExit("set TRADELAB_CLOUD_STORE to the clone of your private state repository")
    return Path(p).expanduser()


def _has(con: sqlite3.Connection, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _ensure_tables(con: sqlite3.Connection) -> None:
    """postmortems and morning_news are created by their modules, not by the main schema."""
    from .news import SCHEMA as NEWS
    from .postmortem import SCHEMA as PM
    from .momentum_book import SCHEMA as MOM
    con.execute(PM)
    con.execute(NEWS)
    con.executescript(MOM)


# ------------------------------------------------------------------ files

def _write_csv(path: Path, cols: list[str], rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    with gzip.open(path, "wt", newline="") as fh:
        fh.write(buf.getvalue())


def _read_csv(path: Path) -> tuple[list[str], list[list]]:
    with gzip.open(path, "rt", newline="") as fh:
        r = csv.reader(fh)
        cols = next(r)
        return cols, [[None if v == "" else v for v in row] for row in r]


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt") as fh:
        json.dump(data, fh, default=str)


def _read_json(path: Path):
    if not path.exists():
        return None
    with gzip.open(path, "rt") as fh:
        return json.load(fh)


def _insert(con: sqlite3.Connection, table: str, cols: list[str], rows: list) -> int:
    if not rows:
        return 0
    local = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    idx = [i for i, c in enumerate(cols) if c in local]
    names = [cols[i] for i in idx]
    con.executemany(f"INSERT OR REPLACE INTO {table}({','.join(names)}) VALUES ({','.join('?' * len(names))})",
                    ([r[i] for i in idx] for r in rows))
    return len(rows)


# ------------------------------------------------------------------ save / restore

def save(con: sqlite3.Connection, store: Path | None = None) -> dict:
    """Write market sessions missing from the store, and the whole memory (state). Returns counts."""
    store = store or store_dir()
    _ensure_tables(con)
    out = {"market_files": 0, "state_rows": 0}
    for t in MARKET_TABLES:
        if not _has(con, t):
            continue
        have = {p.name[:10] for p in (store / "market" / t).glob("*.csv.gz")}
        days = [r[0] for r in con.execute(f"SELECT DISTINCT date FROM {t} ORDER BY date")]
        for d in days:
            if d in have and d != days[-1]:          # the newest day is rewritten: it may have grown
                continue
            cur = con.execute(f"SELECT * FROM {t} WHERE date=?", (d,))
            _write_csv(store / "market" / t / f"{d}.csv.gz", [c[0] for c in cur.description], cur.fetchall())
            out["market_files"] += 1
    for t in STATE_TABLES:
        if not _has(con, t):
            continue
        cur = con.execute(f"SELECT * FROM {t}")
        rows = [list(r) for r in cur.fetchall()]
        _write_json(store / "state" / f"{t}.json.gz", {"cols": [c[0] for c in cur.description], "rows": rows})
        out["state_rows"] += len(rows)
    rep = path("reports_dir")
    if rep.exists():
        shutil.copytree(rep, store / "reports", dirs_exist_ok=True)
    return out


def restore(con: sqlite3.Connection, store: Path | None = None, keep: int = KEEP_SESSIONS) -> dict:
    """Fill an empty local database from the store: the last `keep` market sessions and all of the memory."""
    store = store or store_dir()
    _ensure_tables(con)
    out = {"market_rows": 0, "state_rows": 0, "sessions": 0}
    for t in MARKET_TABLES:
        files = sorted((store / "market" / t).glob("*.csv.gz"))[-keep:]
        if t == "daily_bars":
            out["sessions"] = len(files)
        for f in files:
            cols, rows = _read_csv(f)
            out["market_rows"] += _insert(con, t, cols, rows)
    for t in STATE_TABLES:
        blob = _read_json(store / "state" / f"{t}.json.gz")
        if blob and _has(con, t):
            out["state_rows"] += _insert(con, t, blob["cols"], blob["rows"])
    con.commit()
    return out


# ------------------------------------------------------------------ git

def _git(store: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(store), *args], capture_output=True, text=True, timeout=300)


def push(store: Path, msg: str) -> str:
    _git(store, "add", "-A")
    if not _git(store, "status", "--porcelain").stdout.strip():
        return "nothing to push"
    c = _git(store, "commit", "-q", "-m", msg)
    if c.returncode:
        return "commit failed: " + c.stderr.strip()
    for _ in range(4):
        p = _git(store, "push", "-q", "origin", "HEAD")
        if p.returncode == 0:
            return "pushed"
        _git(store, "pull", "-q", "--rebase", "origin", "HEAD")
    return "push failed: " + p.stderr.strip()


# ------------------------------------------------------------------ commands

def seed() -> dict:
    store = store_dir()
    with session() as con:
        out = save(con, store)
    out["git"] = push(store, "seed: market history and memory from the local database")
    return out


def run(d: date | None = None) -> dict:
    """The evening job, start to finish, in a fresh cloud session."""
    from . import engine
    from .market import now
    d = d or now().date()
    store = store_dir()
    with session() as con:
        got = restore(con, store)
        log(con, "info", "cloud", f"restored {got['sessions']} sessions and {got['state_rows']} memory rows")
    engine.eod(d)
    with session() as con:
        saved = save(con, store)
        open_swing = con.execute("SELECT COUNT(*) FROM trades WHERE style='swing' AND status='open'").fetchone()[0]
        today = con.execute("SELECT COUNT(*), COALESCE(SUM(net_pnl),0) FROM trades WHERE status='closed' "
                            "AND substr(exit_time,1,10)=?", (d.isoformat(),)).fetchone()
        new = con.execute("SELECT COUNT(*) FROM predictions WHERE style='swing' AND status='pending'").fetchone()[0]
        warn = [r[0] for r in con.execute("SELECT message FROM log WHERE level IN ('warning','error') "
                                          "AND ts >= ? ORDER BY id", (d.isoformat(),))]
    return {"date": d.isoformat(), "restored": got, "saved": saved,
            "git": push(store, f"{d} evening run"), "open_swing": open_swing,
            "closed_today": today[0], "closed_today_net": round(today[1], 2),
            "swing_ideas_for_next_session": new, "warnings": warn[-15:]}
