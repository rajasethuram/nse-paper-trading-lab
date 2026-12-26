"""The cloud store must give a fresh session back exactly what the lab knew: market history and memory."""
import sqlite3
import subprocess

from tradelab import cloud
from tradelab.db import SCHEMA


def _db(tmp_path, name):
    con = sqlite3.connect(tmp_path / name)
    con.executescript(SCHEMA)
    return con


def test_save_then_restore_gives_back_market_and_memory(tmp_path):
    a = _db(tmp_path, "a.sqlite")
    for d in ("2026-12-21", "2026-12-22", "2026-12-23"):
        a.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,volume) VALUES ('ITC',?,'EQ',1,2,0.5,1.5,10)", (d,))
    a.execute("INSERT INTO trades(symbol,style,product,direction,qty,entry_time,entry_price,stop,target,risk_per_unit,status)"
              " VALUES ('ITC','swing','equity_delivery','LONG',5,'2026-12-22T09:15:00',305.65,290,340,15.65,'open')")
    a.execute("INSERT INTO kv VALUES ('setup_status','{\"swing_breakout20\": \"active\"}')")
    a.commit()
    store = tmp_path / "store"
    out = cloud.save(a, store)
    assert out["market_files"] == 3 and out["state_rows"] == 2
    assert cloud.save(a, store)["market_files"] == 1          # only the newest day is written again

    b = _db(tmp_path, "b.sqlite")
    got = cloud.restore(b, store, keep=2)
    assert got["sessions"] == 2                                # only the most recent sessions come back
    assert [r[0] for r in b.execute("SELECT date FROM daily_bars ORDER BY date")] == ["2026-12-22", "2026-12-23"]
    t = b.execute("SELECT symbol, status, entry_price, qty FROM trades").fetchone()
    assert t == ("ITC", "open", 305.65, 5)                     # open positions survive the move
    assert b.execute("SELECT v FROM kv WHERE k='setup_status'").fetchone()[0] == '{"swing_breakout20": "active"}'


def test_push_commits_to_the_store_remote(tmp_path):
    remote = tmp_path / "r.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    store = tmp_path / "s"
    subprocess.run(["git", "clone", "-q", str(remote), str(store)], check=True, capture_output=True)
    for k, v in (("user.email", "t@t"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(store), "config", k, v], check=True)
    (store / "x.txt").write_text("1")
    assert cloud.push(store, "first") == "pushed"
    assert cloud.push(store, "again") == "nothing to push"
