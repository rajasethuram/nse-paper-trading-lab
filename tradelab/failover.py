"""Laptop <-> Android phone failover for the intraday paper-trading loop.

Shared store: a PRIVATE git repo (your personal account), cloned on both devices at [failover] state_dir.
  lease/<date>.json      who trades today: {"runner": "laptop"|"phone", "heartbeat": ISO time}
  state/state.json.gz    trading state (trades, predictions, calls, post-mortems, learning status)
  state/bars_<date>.json.gz   that day's 1-minute bars (for reports and post-mortems)

Rules
  - Exactly one runner trades per day: the one holding a fresh lease (heartbeat newer than stale_minutes).
  - The active runner pushes a heartbeat and its state every heartbeat_minutes.
  - The other runner waits. If the heartbeat goes stale (laptop slept, phone died), it imports the last
    state, claims the lease and continues from there - open positions included.
  - No flip-flop: a runner that comes back later stands by while the other one is fresh.
  - Before any evening job the laptop imports the state; after it, it pushes the state.
Paper trading only. Nothing here places real orders.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import sqlite3
import subprocess
import time as _time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .config import settings
from .db import log, session
from .market import is_trading_day, now, session_state

STATE_TABLES = ("trades", "predictions", "daily_calls", "postmortems")
KV_SKIP_PREFIX = ("view_", "momentum_research", "model_info")


def cfg() -> dict:
    c = settings().get("failover", {})
    return {"state_dir": Path(os.path.expanduser(c.get("state_dir", "~/tradelab-state"))),
            "runner": os.environ.get("TRADELAB_RUNNER") or c.get("runner", "laptop"),
            "heartbeat_minutes": float(c.get("heartbeat_minutes", 5)),
            "stale_minutes": float(c.get("stale_minutes", 12)),
            "phone_wait_until": c.get("phone_wait_until", "09:14")}


def enabled() -> bool:
    return (cfg()["state_dir"] / ".git").exists()


# ------------------------------------------------------------------ git

def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cfg()["state_dir"]), *args], capture_output=True, text=True,
                          check=check, timeout=120)


def pull() -> bool:
    r = _git("pull", "--rebase", "-q", check=False)
    if r.returncode != 0:
        _git("rebase", "--abort", check=False)
        _git("fetch", "-q", check=False)
        _git("reset", "--hard", "-q", "origin/HEAD", check=False)
    return r.returncode == 0


def _commit_push(msg: str) -> bool:
    _git("add", "-A")
    if _git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return True
    _git("commit", "-q", "-m", msg)
    return _git("push", "-q", check=False).returncode == 0


# ------------------------------------------------------------------ lease

def _lease_path(d: date) -> Path:
    p = cfg()["state_dir"] / "lease" / f"{d.isoformat()}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def read_lease(d: date) -> dict | None:
    p = _lease_path(d)
    return json.loads(p.read_text()) if p.exists() else None


def is_fresh(lease: dict | None, at: datetime | None = None) -> bool:
    if not lease:
        return False
    at = at or now()
    hb = datetime.fromisoformat(lease["heartbeat"])
    return (at - hb) < timedelta(minutes=cfg()["stale_minutes"])


def decide(lease: dict | None, me: str, at: datetime | None = None) -> str:
    """'run' (lease is mine, free or stale) or 'standby' (the other runner is alive)."""
    if lease and lease.get("runner") != me and is_fresh(lease, at):
        return "standby"
    return "run"


def _write_lease(d: date, me: str) -> None:
    _lease_path(d).write_text(json.dumps({"runner": me, "heartbeat": now().isoformat(timespec="seconds")}))


def claim(d: date, me: str) -> bool:
    pull()
    if decide(read_lease(d), me) == "standby":
        return False
    _write_lease(d, me)
    if _commit_push(f"{d} lease: {me}"):
        return True
    pull()                       # someone pushed first: respect their lease if it is fresh
    if decide(read_lease(d), me) == "standby":
        return False
    _write_lease(d, me)
    return _commit_push(f"{d} lease: {me} (retry)")


# ------------------------------------------------------------------ state

def _rows(con: sqlite3.Connection, table: str, where: str = "", params: tuple = ()) -> dict:
    cur = con.execute(f"SELECT * FROM {table} {where}", params)
    cols = [c[0] for c in cur.description]
    return {"cols": cols, "rows": [list(r) for r in cur.fetchall()]}


def _has(con: sqlite3.Connection, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def export_state(con: sqlite3.Connection, d: date | None = None) -> None:
    sd = cfg()["state_dir"] / "state"
    sd.mkdir(parents=True, exist_ok=True)
    data = {t: _rows(con, t) for t in STATE_TABLES if _has(con, t)}
    kv = _rows(con, "kv")
    kv["rows"] = [r for r in kv["rows"] if not str(r[0]).startswith(KV_SKIP_PREFIX)]
    data["kv"] = kv
    data["_meta"] = {"exported_at": now().isoformat(timespec="seconds"), "runner": cfg()["runner"]}
    with gzip.open(sd / "state.json.gz", "wt") as fh:
        json.dump(data, fh, default=str)
    if d:
        t0 = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())   # ts = IST clock as epoch
        bars = _rows(con, "intraday_bars", "WHERE ts>=? AND ts<?", (t0, t0 + 86400)) \
            if _has(con, "intraday_bars") else None
        if bars and bars["rows"]:
            with gzip.open(sd / f"bars_{d.isoformat()}.json.gz", "wt") as fh:
                json.dump(bars, fh, default=str)


def import_state(con: sqlite3.Connection, d: date | None = None) -> int:
    """Upsert the shared state into the local DB. Returns rows applied."""
    sd = cfg()["state_dir"] / "state"
    f = sd / "state.json.gz"
    if not f.exists():
        return 0
    with gzip.open(f, "rt") as fh:
        data = json.load(fh)
    if (data.get("_meta") or {}).get("runner") == cfg()["runner"] and _local_newer(con, data):
        return 0
    n = 0
    files = [(t, data[t]) for t in (*STATE_TABLES, "kv") if t in data]
    bf = sd / f"bars_{d.isoformat()}.json.gz" if d else None
    if bf and bf.exists():
        with gzip.open(bf, "rt") as fh:
            files.append(("intraday_bars", json.load(fh)))
    for table, blob in files:
        if table == "postmortems":
            from .postmortem import SCHEMA
            con.execute(SCHEMA)
        if not _has(con, table) or not blob["rows"]:
            continue
        local = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        idx = [i for i, c in enumerate(blob["cols"]) if c in local]
        cols = [blob["cols"][i] for i in idx]
        q = f"INSERT OR REPLACE INTO {table}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        con.executemany(q, ([r[i] for i in idx] for r in blob["rows"]))
        n += len(blob["rows"])
    con.commit()
    return n


def _local_newer(con: sqlite3.Connection, data: dict) -> bool:
    """Our own export: skip re-import when the local DB already has at least as many trades."""
    local = con.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
    return local >= len((data.get("trades") or {}).get("rows", []))


def sync_in(d: date | None = None) -> int:
    if not enabled():
        return 0
    pull()
    with session() as con:
        return import_state(con, d)


def sync_out(d: date | None = None, msg: str = "state") -> bool:
    if not enabled():
        return False
    with session() as con:
        export_state(con, d)
    pull()
    with session() as con:          # pull may have replaced files; write ours again on top
        export_state(con, d)
    return _commit_push(f"{(d or now().date()).isoformat()} {msg} ({cfg()['runner']})")


# ------------------------------------------------------------------ notify

def notify(title: str, text: str) -> None:
    """Android (Termux:API) or macOS notification; silent if neither exists."""
    try:
        if shutil.which("termux-notification"):
            subprocess.run(["termux-notification", "--title", title, "--content", text], timeout=20)
        elif shutil.which("osascript"):
            t = text.replace('"', "'")
            subprocess.run(["osascript", "-e", f'display notification "{t}" with title "{title}"'], timeout=20)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ runner

def run(role: str | None = None, d: date | None = None) -> str:
    """Start of day on either device. Waits while the other runner is alive; trades when it is not."""
    from . import engine
    c = cfg()
    me = role or c["runner"]
    os.environ["TRADELAB_RUNNER"] = me
    d = d or now().date()
    if not is_trading_day(d):
        return "holiday"
    if not enabled():
        engine.live(d)
        return "ran (failover not configured)"
    standby_noted = False
    while session_state() != "post_close":
        if session_state() == "closed":          # trading day, before 09:00
            _time.sleep(60)
            continue
        pull()
        lease = read_lease(d)
        if lease is None and me == "phone" and now().strftime("%H:%M") < c["phone_wait_until"]:
            _time.sleep(60)                      # laptop first: give it time to claim the day
            continue
        if decide(lease, me) == "standby":
            if not standby_noted:
                with session() as con:
                    log(con, "info", "failover", f"{me}: standing by, {lease['runner']} is trading today")
                standby_noted = True
            _time.sleep(c["heartbeat_minutes"] * 60)
            continue
        took_over = bool(lease and lease.get("runner") != me)
        with session() as con:
            n = import_state(con, d)
            log(con, "info", "failover", f"{me}: {'taking over from ' + lease['runner'] if took_over else 'trading'}"
                f" ({n} state rows imported)")
        if not claim(d, me):
            continue
        if took_over:
            notify("TradeLab", f"{me} took over paper trading: {lease['runner']} stopped sending heartbeats")
        last = [_time.monotonic()]

        def tick(con: sqlite3.Connection) -> bool:
            if _time.monotonic() - last[0] < c["heartbeat_minutes"] * 60:
                return True
            last[0] = _time.monotonic()
            con.commit()
            pull()
            if decide(read_lease(d), me) == "standby":
                log(con, "warning", "failover", f"{me}: lost the lease; stopping")
                return False
            export_state(con, d)
            _write_lease(d, me)
            _commit_push(f"{d} heartbeat {me}")
            return True

        finished = engine.live(d, tick=tick)
        sync_out(d, "close")
        if finished:
            with session() as con:
                from .report import short_summary
                notify("TradeLab", short_summary(con, d))
            return f"{me}: traded the session"
        return f"{me}: handed over"
    return "session over"
