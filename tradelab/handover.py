"""The practice trades from before the test (7 to 24 December) go from the phone and the Mac to the website.

They stand only on those two devices. Each hands them over once, by itself, with its next code update: one file on the branch `state`, where its
older locked copies already are. It is locked with a public key, and only the lab's cloud folder has the private one. The website shows them from
its own locked records. Only Python's own library is used here, because the phone and the Mac have little else.
"""
from __future__ import annotations

import base64
import calendar
import gzip
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC, TEST_START = ROOT / "scripts" / "handover.pub.pem", "2026-12-28"
TRADE = ("symbol", "setup", "style", "direction", "qty", "entry_time", "entry_price", "exit_time", "exit_price", "exit_reason", "net_pnl", "status", "stop", "charges")
IDEAS = "SELECT session_date, status, status_note, COUNT(*) FROM predictions WHERE style='intraday' AND session_date<? GROUP BY session_date, status, status_note"
WHY = (("quality", "Quality too low"), ("size is zero", "No money left"), ("free cash", "No money left"), ("sector", "Enough money in that industry"), ("already holding", "We had the stock already"),
       ("too small to pay", "The possible profit was too small for the charges"), ("reward", "The possible profit was too small for the risk"), ("loss cap", "The loss limit of the day was reached"),
       ("switched off", "The rule was switched off"), ("disabled", "The rule was switched off"), ("a day", "Enough trades for one day"), ("entries", "Enough trades for one day"), ("11:30", "Too late in the day"))
CALLS = "SELECT session_date, COUNT(*), SUM(hit) FROM daily_calls WHERE hit IS NOT NULL AND session_date<? GROUP BY session_date ORDER BY session_date"


def run(*cmd: str, data: bytes = b"", **env: str) -> bytes:
    return subprocess.run(cmd, input=data, capture_output=True, check=True, timeout=90, env={**os.environ, **env}).stdout


def openssl(*args: str, **kw) -> bytes:
    found = next((c for c in (shutil.which("openssl"), "/opt/homebrew/bin/openssl", "/usr/local/bin/openssl", "/usr/bin/openssl") if c and Path(c).exists()), "openssl")
    return run(found, *args, **kw)


AES, OAEP = ("enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass", "env:TL_ONCE"), ("-pkeyopt", "rsa_padding_mode:oaep")


def seal(plain: bytes, public: Path) -> bytes:
    once = secrets.token_hex(32)
    return json.dumps({"key": base64.b64encode(openssl("pkeyutl", "-encrypt", "-pubin", "-inkey", str(public), *OAEP, data=once.encode())).decode(),
                       "data": base64.b64encode(openssl(*AES, "-salt", data=gzip.compress(plain), TL_ONCE=once)).decode()}).encode()


def unseal(blob: bytes, private: Path) -> bytes:
    x = {k: base64.b64decode(v) for k, v in json.loads(blob).items()}
    once = openssl("pkeyutl", "-decrypt", "-inkey", str(private), *OAEP, data=x["key"]).decode()
    return gzip.decompress(openssl(*AES, "-d", data=x["data"], TL_ONCE=once))


def git(folder: Path, *args: str, data: bytes = b"", **env: str) -> str:
    return run("git", "-C", str(folder), *args, data=data, **env).decode().strip()


def path(rows: list[tuple], until: int) -> list[float]:
    """The price at the open and then every five minutes until a minute of the day, for the picture of the day."""
    out, last, i = [], rows[0][1] if rows else 0.0, 0
    for m in range(555, until + 1, 5):
        while i < len(rows) and rows[i][0] < m:
            last, i = rows[i][4], i + 1
        out.append(round(last, 2))
    return out if rows else []


def _path(con: sqlite3.Connection, t: dict) -> list[float]:
    first, end = calendar.timegm(date.fromisoformat(t["entry_time"][:10]).timetuple()), t["exit_time"][11:16]
    return path([((ts - first) // 60, o, 0, 0, c) for ts, o, c in con.execute(
        "SELECT ts, open, close FROM intraday_bars WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts", (t["symbol"], first + 33300, first + 55800))], int(end[:2]) * 60 + int(end[3:]))


def collect(db: Path) -> dict:
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        rows = [{c: r[c] for c in TRADE if c in r.keys()} for r in con.execute("SELECT * FROM trades WHERE entry_time<? ORDER BY entry_time", (TEST_START,))]
        try:
            calls = [list(r) for r in con.execute(CALLS, (TEST_START,))]
        except sqlite3.OperationalError:
            calls = []
        ideas: dict[str, dict] = {}
        try:
            for day, status, note, n in con.execute(IDEAS, (TEST_START,)):
                x = ideas.setdefault(day, {"n": 0, "skip": {}})
                x["n"] += n
                if status == "blocked":
                    why = next((says for part, says in WHY if part in (note or "")), "Another safety rule")
                    x["skip"][why] = x["skip"].get(why, 0) + n
        except sqlite3.OperationalError:
            pass
        for t in rows:
            try:
                if t["style"] != "swing" and t["exit_time"] and t["exit_time"][:10] == t["entry_time"][:10] and (p := _path(con, t)):
                    t["path"] = p
            except sqlite3.OperationalError:
                break
        return {"trades": rows, "calls": calls, "ideas": ideas}
    finally:
        con.close()


def send(who: str, db: Path, clone: Path, public: Path = PUBLIC) -> str:
    """On the phone or the Mac. The device's own files, its clone of the branch and its unsaved work are not touched."""
    if not db.exists() or not (clone / ".git").exists():
        return "nothing to hand over"
    git(clone, "fetch", "-q", "origin", "state")
    name = f"handover/{who}.json"
    if git(clone, "ls-tree", "--name-only", "FETCH_HEAD", name):
        return "already handed over"
    x = collect(db)
    if not x["trades"]:
        return "nothing to hand over"
    blob = git(clone, "hash-object", "-w", "--stdin", data=seal(json.dumps(x).encode(), public))
    with tempfile.TemporaryDirectory() as t:
        index = {"GIT_INDEX_FILE": str(Path(t) / "index")}
        git(clone, "read-tree", "FETCH_HEAD", **index)
        git(clone, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", **index)
        tree = git(clone, "write-tree", **index)
    commit = git(clone, "-c", "user.name=paper trading lab", "-c", "user.email=lab@localhost", "commit-tree", tree, "-p", "FETCH_HEAD", "-m", f"the {who}'s old practice trades, locked")
    git(clone, "push", "-q", "origin", f"{commit}:refs/heads/state")
    return f"{len(x['trades'])} old trades handed over"


def device(who: str) -> str:
    return send(who, Path(os.environ.get("TRADELAB_ROOT", ROOT)) / "data" / "tradelab.sqlite", Path(os.path.expanduser("~/tradelab-state")))


def received(private: Path, repo: Path = ROOT) -> dict[str, dict]:
    """In the lab's cloud folder: what each device has handed over."""
    git(repo, "fetch", "-q", "origin", "state")
    names = git(repo, "ls-tree", "--name-only", "FETCH_HEAD", "handover/").splitlines()
    return {Path(n).stem: json.loads(unseal(run("git", "-C", str(repo), "show", f"FETCH_HEAD:{n}"), private)) for n in names}


if __name__ == "__main__":
    print(device(sys.argv[1] if len(sys.argv) > 1 else "mac"))
