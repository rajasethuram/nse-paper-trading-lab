"""The practice trades from before the test (7 to 24 December) go from the phone and the Mac to the website.

They stand only on those two devices. Each hands them over once, by itself, with its next code update: one file on the branch `state`, where its
older locked copies already are. It is locked with a public key, and only the lab's cloud folder has the private one. The website shows them from
its own locked records. Only Python's own library is used here, because the phone and the Mac have little else.
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC, TEST_START = ROOT / "scripts" / "handover.pub.pem", "2026-12-28"
TRADE = ("symbol", "setup", "style", "direction", "qty", "entry_time", "entry_price", "exit_time", "exit_price", "exit_reason", "net_pnl", "status")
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


def collect(db: Path) -> dict:
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        rows = [{c: r[c] for c in TRADE if c in r.keys()} for r in con.execute("SELECT * FROM trades WHERE entry_time<? ORDER BY entry_time", (TEST_START,))]
        try:
            calls = [list(r) for r in con.execute(CALLS, (TEST_START,))]
        except sqlite3.OperationalError:
            calls = []
        return {"trades": rows, "calls": calls}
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
