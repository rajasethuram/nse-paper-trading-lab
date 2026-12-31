"""The old practice trades travel locked from the phone and the Mac to the website, once each, and nothing on the devices is touched. All figures are invented."""
import calendar
import json
import shutil
import sqlite3
import subprocess

import pytest

from tradelab import db, handover as h, website as w

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl is not here")


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def world(tmp_path):
    """GitHub with the branch `state`, a device with its clone of it and its own database, and the pair of keys."""
    far, first, clone, lab = (tmp_path / x for x in ("far.git", "first", "clone", "lab"))
    private, public = tmp_path / "k.pem", tmp_path / "k.pub"
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(private)], check=True, capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
    git("init", "-q", "--bare", str(far), cwd=tmp_path)
    git("init", "-q", "-b", "state", str(first), cwd=tmp_path)
    (first / "README.md").write_text("locked files")
    git("add", "-A", cwd=first)
    git("-c", "user.name=t", "-c", "user.email=t@t.t", "-c", "commit.gpgsign=false", "commit", "-qm", "start", cwd=first)
    git("push", "-q", str(far), "state", cwd=first)
    for x in (clone, lab):
        git("clone", "-q", "-b", "state", str(far), str(x), cwd=tmp_path)
    file = tmp_path / "tradelab.sqlite"
    with db.session(str(file)) as con:
        for s, style, side, start, end, why, net, status in (
                ("AAA", "intraday", "LONG", "2026-12-08T09:31:00", "2026-12-08T14:10:00", "target", 120.456, "closed"), ("BBB", "intraday", "SHORT", "2026-12-15T10:00:00", None, None, None, "open"),
                ("OLDY", "swing", "LONG", "2026-12-08T09:20:00", "2026-12-17T10:00:00", "stop", -50.0, "closed"), ("NEW", "intraday", "SHORT", "2026-12-28T09:15:00", "2026-12-28T15:00:00", "flat_by", 9.0, "closed")):
            con.execute("INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop, target, risk_per_unit, exit_time, exit_price, exit_reason, net_pnl, status) "
                        "VALUES (?,'x',?,'intraday',?,5,?,100,1,2,3,?,?,?,?,?)", (s, style, side, start, end, 101.0 if end else None, why, net, status))
        con.executemany("INSERT INTO daily_calls(session_date, symbol, side, hit) VALUES (?,?,'UP',?)", [("2026-12-08", "A", 1), ("2026-12-08", "B", 0), ("2026-12-09", "A", None), ("2026-12-29", "A", 1)])
        con.executemany("INSERT INTO predictions(created_at, session_date, style, status, status_note, symbol, setup, direction, product, trigger_type, stop, target, valid_until) "
                        "VALUES ('x',?,?,?,?,hex(randomblob(4)),'x','LONG','intraday','x',1,1,'x')", [
            ("2026-12-08", "intraday", "triggered", None), ("2026-12-08", "intraday", "blocked", "quality 41/100"), ("2026-12-08", "intraday", "blocked", "quality 52/100"),
            ("2026-12-08", "intraday", "blocked", "something new"), ("2026-12-08", "swing", "blocked", "quality 1/100"), ("2026-12-28", "intraday", "blocked", "quality 1/100")])
        nine = calendar.timegm((2026, 12, 8, 9, 15, 0))
        con.executemany("INSERT INTO intraday_bars(symbol, ts, open, high, low, close, volume, source) VALUES ('AAA',?,?,0,0,?,1,'t')", [(nine + 60 * i, 100 + i / 100, 100.01 + i / 100) for i in range(375)])
    return type("World", (), {"far": far, "clone": clone, "lab": lab, "db": file, "private": private, "public": public})


def test_the_trades_arrive_locked_and_only_once(world):
    (world.clone / "unsaved.txt").write_text("mine")
    (world.clone / "README.md").write_text("changed on the device")
    before = git("status", "--porcelain", cwd=world.clone), git("rev-parse", "HEAD", cwd=world.clone)
    assert h.send("phone", world.db, world.clone, world.public) == "3 old trades handed over"
    assert h.send("phone", world.db, world.clone, world.public) == "already handed over"
    assert (git("status", "--porcelain", cwd=world.clone), git("rev-parse", "HEAD", cwd=world.clone)) == before                # the device's files and its branch stay as they were
    assert git("show", "state:README.md", cwd=world.far) == "locked files" and git("rev-list", "--count", "state", cwd=world.far) == "2"
    locked = git("show", "state:handover/phone.json", cwd=world.far)
    assert "OLDY" not in locked and "symbol" not in locked and set(json.loads(locked)) == {"key", "data"}
    got = h.received(world.private, world.lab)
    assert [t["symbol"] for t in got["phone"]["trades"]] == ["OLDY", "AAA", "BBB"] and got["phone"]["calls"] == [["2026-12-08", 2, 1]]        # nothing from the test itself


def test_a_device_without_data_sends_nothing(world, tmp_path):
    assert h.send("mac", tmp_path / "none.sqlite", world.clone, world.public) == "nothing to hand over"
    empty = tmp_path / "empty.sqlite"
    with db.session(str(empty)):
        pass
    assert h.send("mac", empty, world.clone, world.public) == "nothing to hand over" and h.received(world.private, world.lab) == {}


def test_an_older_database_works_too(world, tmp_path):
    old = tmp_path / "old.sqlite"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE trades(symbol, style, direction, qty, entry_time, entry_price, exit_time, exit_price, net_pnl, status)")
    con.execute("INSERT INTO trades VALUES ('AAA','intraday','LONG',1,'2026-12-07T10:00:00',1,'2026-12-07T11:00:00',2,1,'closed')")
    con.commit()
    con.close()
    assert h.send("mac", old, world.clone, world.public) == "1 old trades handed over" and h.received(world.private, world.lab)["mac"]["calls"] == []


def test_the_website_shows_each_old_trade_once(world, tmp_path, monkeypatch):
    monkeypatch.setattr(w, "file", lambda: tmp_path / "records.json")
    phone = h.collect(world.db)
    mac = json.loads(json.dumps(phone))
    mac["trades"][2] |= {"exit_time": "2026-12-15T15:10:00", "exit_price": 99.0, "exit_reason": "flat_by", "net_pnl": 4.0}                      # the Mac knows how it ended
    data = {"now": {"k": "now"}, "old": [{"k": "old", "s": "OLDY", "bought": "2026-12-08", "pnl": -50}], "days": {}}
    assert w.take_over(data, {"phone": phone, "mac": mac}) == 2 and data["now"]["devices"] == ["mac", "phone"]
    w.save(data)
    rows = w.load()["past"]
    assert rows[0] == {"k": "past", "style": "day", "day": "2026-12-08", "at": "09:31", "s": "AAA", "short": False, "q": 5, "px": 100, "out": 101, "to": "2026-12-08T14:10", "net": 120.46, "why": "target reached", "stop": 1, "by": "x", "path": rows[0]["path"]}
    assert rows[0]["path"][:3] == [100, 100.05, 100.1] and len(rows[0]["path"]) == 60                                                       # 9:15 to 14:10, every five minutes
    assert rows[1]["s"] == "BBB" and rows[1]["short"] and rows[1]["net"] == 4.0 and rows[1]["why"] == "fixed time"
    assert rows[2] == {"k": "past", "style": "calls", "day": "2026-12-08", "of": 2, "right": 1} and rows[3] == {"k": "past", "style": "ideas", "day": "2026-12-08", "n": 4, "skip": {"Quality too low": 2, "Another safety rule": 1}} and len(rows) == 4
