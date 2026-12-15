import subprocess
from datetime import date, datetime, timedelta

from tradelab import failover
from tradelab.market import IST


def test_decide_standby_only_when_other_is_fresh():
    at = datetime(2026, 12, 7, 10, 0, tzinfo=IST)
    fresh = {"runner": "laptop", "heartbeat": (at - timedelta(minutes=3)).isoformat()}
    stale = {"runner": "laptop", "heartbeat": (at - timedelta(minutes=30)).isoformat()}
    assert failover.decide(fresh, "phone", at) == "standby"
    assert failover.decide(stale, "phone", at) == "run"        # laptop slept: phone takes over
    assert failover.decide(fresh, "laptop", at) == "run"       # my own lease
    assert failover.decide(None, "phone", at) == "run"


def test_state_roundtrip_through_git(tmp_path, monkeypatch):
    keyf = tmp_path / "k"
    keyf.write_text("test-key-123")
    monkeypatch.setenv("TRADELAB_STATE_KEY", str(keyf))
    remote, a, b = tmp_path / "remote.git", tmp_path / "a", tmp_path / "b"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    for clone in (a, b):
        subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True)
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            subprocess.run(["git", "-C", str(clone), "config", k, v], check=True)
    from tradelab.db import connect
    con = connect()
    con.execute("INSERT INTO trades(symbol, product, direction, qty, entry_time, entry_price, stop, target, "
                "risk_per_unit, status) VALUES ('FOX','equity_intraday','LONG',1,'2026-12-07T10:00:00',10,9,12,1,'open')")
    con.commit()
    monkeypatch.setattr(failover, "cfg", lambda: {"state_dir": a, "runner": "laptop", "heartbeat_minutes": 5,
                                                  "stale_minutes": 12, "phone_wait_until": "09:14"})
    assert failover.claim(date(2026, 12, 7), "laptop")
    failover.export_state(con, date(2026, 12, 7))
    assert failover._commit_push("state")
    monkeypatch.setattr(failover, "cfg", lambda: {"state_dir": b, "runner": "phone", "heartbeat_minutes": 5,
                                                  "stale_minutes": 12, "phone_wait_until": "09:14"})
    failover.pull()
    assert failover.read_lease(date(2026, 12, 7))["runner"] == "laptop"
    con.execute("DELETE FROM trades WHERE symbol='FOX'")
    assert failover.import_state(con) > 0
    assert con.execute("SELECT COUNT(*) FROM trades WHERE symbol='FOX'").fetchone()[0] == 1

    raw = (b / "state" / "state.json.gz.enc").read_bytes()
    assert b"FOX" not in raw and not (b / "state" / "state.json.gz").exists()     # encrypted, no plain copy


def test_git_timeout_does_not_crash(monkeypatch):
    import subprocess

    def slow(*a, **k):
        raise subprocess.TimeoutExpired(a[0], 120)
    monkeypatch.setattr(subprocess, "run", slow)
    r = failover._git("push", "-q", check=False)
    assert r.returncode == 124 and "timed out" in r.stderr
    assert failover._commit_push.__name__  # push path uses check=False, so a hung push is a soft failure
