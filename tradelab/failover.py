"""Laptop <-> Android phone failover for the intraday paper-trading loop.

Shared store: the `state` branch of the code repo, cloned on both devices at [failover] state_dir.
The code is public; the results are not: every state file is AES-256 encrypted with a key that only
your laptop and phone hold (~/.tradelab/state.key). Without the key the files are unreadable.
  lease/<date>.json           who trades today: {"runner": "laptop"|"phone", "heartbeat": ISO time} (plain)
  state/state.json.gz.enc     trading state (trades, predictions, calls, post-mortems, learning status)
  state/bars_<date>.json.gz.enc   that day's 1-minute bars (for reports and post-mortems)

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

STATE_TABLES = ("trades", "predictions", "daily_calls", "postmortems", "morning_news",
                "mom_positions", "mom_orders", "mom_nav")
KV_SKIP_PREFIX = ("view_", "momentum_research", "model_info")


def cfg() -> dict:
    c = settings().get("failover", {})
    return {"state_dir": Path(os.path.expanduser(c.get("state_dir", "~/tradelab-state"))),
            "runner": os.environ.get("TRADELAB_RUNNER") or c.get("runner", "laptop"),
            "heartbeat_minutes": float(c.get("heartbeat_minutes", 5)),
            "stale_minutes": float(c.get("stale_minutes", 12)),
            "phone_wait_until": c.get("phone_wait_until", "09:14"),
            "primary": c.get("primary", "laptop"), "backup_wait_until": c.get("backup_wait_until", "09:20")}


def enabled() -> bool:
    return (cfg()["state_dir"] / ".git").exists() and key_file().exists()


# ------------------------------------------------------------------ encryption
# Results live on the public repo's `state` branch, so every state file is AES-256 encrypted (openssl,
# PBKDF2). Only devices holding the key file can read them. Lease files (runner + time) stay plain.

def key_file() -> Path:
    return Path(os.environ.get("TRADELAB_STATE_KEY", os.path.expanduser("~/.tradelab/state.key")))


def make_key() -> str:
    import secrets
    f = key_file()
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_urlsafe(32))
        f.chmod(0o600)
    return f.read_text().strip()


def _openssl() -> str:
    for c in (shutil.which("openssl"), "/opt/homebrew/bin/openssl", "/usr/local/bin/openssl", "/usr/bin/openssl"):
        if c and Path(c).exists():
            return c
    raise RuntimeError("openssl not found")


def _crypt(src: Path, dst: Path, decrypt: bool) -> None:
    args = [_openssl(), "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt",
            "-pass", f"file:{key_file()}", "-in", str(src), "-out", str(dst)]
    if decrypt:
        args.insert(2, "-d")
    subprocess.run(args, check=True, capture_output=True, timeout=120)


def _write_json(path: Path, data) -> None:
    """Write gzip JSON, encrypt to path.enc, remove the plain file."""
    plain = path.with_suffix(path.suffix + ".tmp")
    with gzip.open(plain, "wt") as fh:
        json.dump(data, fh, default=str)
    _crypt(plain, path.with_name(path.name + ".enc"), decrypt=False)
    plain.unlink()


def _read_json(path: Path):
    enc = path.with_name(path.name + ".enc")
    if not enc.exists():
        return None
    plain = path.with_suffix(path.suffix + ".tmp")
    _crypt(enc, plain, decrypt=True)
    try:
        with gzip.open(plain, "rt") as fh:
            return json.load(fh)
    finally:
        plain.unlink(missing_ok=True)


# ------------------------------------------------------------------ git

STATE_BRANCH = "state"


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(cfg()["state_dir"]), *args]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=check, timeout=120)
    except subprocess.TimeoutExpired:
        # a slow network must never crash the trading loop (15 Dec 2026: a push hung and killed the phone runner)
        if check:
            raise
        return subprocess.CompletedProcess(cmd, 124, "", f"git {args[0]} timed out after 120 s")


def pull() -> bool:
    r = _git("pull", "--rebase", "-q", check=False)
    if r.returncode != 0:
        # never origin/HEAD: in a full clone that is the CODE branch (main), not the state branch
        _git("rebase", "--abort", check=False)
        _git("fetch", "-q", "origin", STATE_BRANCH, check=False)
        _git("checkout", "-q", "-B", STATE_BRANCH, f"origin/{STATE_BRANCH}", check=False)
        _git("reset", "--hard", "-q", f"origin/{STATE_BRANCH}", check=False)
    return r.returncode == 0


def _commit_push(msg: str) -> bool:
    _git("add", "-A")
    if _git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return True
    _git("commit", "-q", "-m", msg)
    r = _git("push", "-q", check=False)
    global LAST_GIT_ERROR
    LAST_GIT_ERROR = "" if r.returncode == 0 else (r.stderr or r.stdout or "push failed").strip()[-300:]
    return r.returncode == 0


LAST_GIT_ERROR = ""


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
    _write_json(sd / "state.json.gz", data)
    if d:
        t0 = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())   # ts = IST clock as epoch
        bars = _rows(con, "intraday_bars", "WHERE ts>=? AND ts<?", (t0, t0 + 86400)) \
            if _has(con, "intraday_bars") else None
        if bars and bars["rows"]:
            _write_json(sd / f"bars_{d.isoformat()}.json.gz", bars)


def import_state(con: sqlite3.Connection, d: date | None = None) -> int:
    """Upsert the shared state into the local DB. Returns rows applied."""
    sd = cfg()["state_dir"] / "state"
    data = _read_json(sd / "state.json.gz")
    if data is None:
        return 0
    if (data.get("_meta") or {}).get("runner") == cfg()["runner"] and _local_newer(con, data):
        return 0
    n = 0
    files = [(t, data[t]) for t in (*STATE_TABLES, "kv") if t in data]
    bars = _read_json(sd / f"bars_{d.isoformat()}.json.gz") if d else None
    if bars:
        files.append(("intraday_bars", bars))
    for table, blob in files:
        if table == "postmortems":
            from .postmortem import SCHEMA
            con.execute(SCHEMA)
        if table == "morning_news":
            from .news import SCHEMA as NS
            con.execute(NS)
        if table.startswith("mom_"):
            from .momentum_book import SCHEMA as MS
            con.executescript(MS)
            if table == "mom_positions":          # holdings are a snapshot: sold names must disappear
                con.execute("DELETE FROM mom_positions")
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


# ------------------------------------------------------------------ phone schedule

def refresh_phone_schedule() -> str:
    """On the phone (Termux): re-install the cron schedule when scripts/android/setup.sh changed in a code update,
    so new jobs reach the phone without anyone typing a command. Does nothing on other machines."""
    import hashlib
    prefix = os.environ.get("PREFIX", "")
    script = Path(__file__).resolve().parent.parent / "scripts" / "android" / "setup.sh"
    if "com.termux" not in prefix or not script.exists() or not shutil.which("crontab"):
        return "not a phone"
    h = hashlib.sha256(script.read_bytes() + (script.parent / "boot.sh").read_bytes()).hexdigest()
    mark = Path.home() / ".tradelab" / "cron.hash"
    if mark.exists() and mark.read_text().strip() == h:
        return "schedule up to date"
    r = subprocess.run(["bash", str(script), "cron"], capture_output=True, text=True, timeout=120)
    if r.returncode == 0:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(h)
        return "schedule updated"
    return "schedule update failed: " + r.stderr.strip()[:200]


def phone_upkeep(port: int = 8765) -> None:
    """Called at the start of every command. On the phone, keeps the schedule current and the website running,
    so nobody has to type anything there. Never stops the command itself."""
    if "com.termux" not in os.environ.get("PREFIX", ""):
        return
    try:
        refresh_phone_schedule()
        ensure_web(port)
    except Exception as exc:  # noqa: BLE001
        print(f"phone upkeep skipped: {exc!r}")


def ensure_web(port: int = 8765) -> bool:
    """Start the website in the background if nothing answers on its port. True = started."""
    import socket
    import sys
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
        return False
    except OSError:
        pass
    root = Path(__file__).resolve().parent.parent
    (root / "logs").mkdir(exist_ok=True)
    with open(root / "logs" / "web.log", "a") as f:
        subprocess.Popen([sys.executable, "-m", "tradelab", "serve", "--port", str(port)], cwd=root,
                         stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
    return True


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
    fails = 0
    while session_state() != "post_close":
        if session_state() == "closed":          # trading day, before 09:00
            _time.sleep(60)
            continue
        pull()
        lease = read_lease(d)
        wait_until = c["phone_wait_until"] if c["primary"] == "laptop" else c["backup_wait_until"]
        if lease is None and me != c["primary"] and now().strftime("%H:%M") < wait_until:
            _time.sleep(60)                      # primary first: give it time to claim the day
            continue
        if decide(lease, me) == "standby":
            with session() as con:          # keep a fresh copy of the other device's trades while waiting
                import_state(con, d)
            if not standby_noted:
                with session() as con:
                    log(con, "info", "failover", f"{me}: standing by, {lease['runner']} is trading today")
                standby_noted = True
            _time.sleep(c["heartbeat_minutes"] * 60)
            continue
        took_over = bool(lease and lease.get("runner") != me)
        with session() as con:
            n = import_state(con, d)
            if not fails:
                log(con, "info", "failover", f"{me}: {'taking over from ' + lease['runner'] if took_over else 'trading'}"
                    f" ({n} state rows imported)")
        if not claim(d, me):
            fails += 1
            if fails in (1, 10) or fails % 60 == 0:     # say why, without flooding the log
                with session() as con:
                    log(con, "warning", "failover", f"{me}: could not claim the day on GitHub (try {fails}): "
                        f"{LAST_GIT_ERROR or 'lease taken'}")
            _time.sleep(min(60, 10 * fails))            # back off instead of retrying every second
            continue
        fails = 0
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
            try:
                export_state(con, d)
                _write_lease(d, me)
                _commit_push(f"{d} heartbeat {me}")
            except Exception as exc:  # noqa: BLE001  - a failed save is retried next heartbeat; keep trading
                log(con, "warning", "failover", f"{me}: heartbeat save failed, will retry: {exc!r}"[:300])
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
