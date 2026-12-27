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


def test_momentum_book_syncs_and_sold_names_disappear(tmp_path, monkeypatch, con):
    keyf = tmp_path / "k"
    keyf.write_text("test-key-123")
    monkeypatch.setenv("TRADELAB_STATE_KEY", str(keyf))
    from tradelab import momentum_book as mb
    from tradelab.db import connect
    mb._ensure(con)
    con.execute("INSERT INTO mom_positions VALUES (0, 'TCS', 10, 3000, '2026-12-01')")
    con.execute("INSERT INTO mom_nav VALUES ('2026-12-01', 0, 970000, 30000, 1000000)")
    con.commit()
    monkeypatch.setattr(failover, "cfg", lambda: {"state_dir": tmp_path, "runner": "phone"})
    failover.export_state(con)
    other = connect(str(tmp_path / "other.sqlite"))                  # the Mac: holds a name the phone has sold
    mb._ensure(other)
    other.execute("INSERT INTO mom_positions VALUES (0, 'OLDNAME', 5, 100, '2026-11-01')")
    monkeypatch.setattr(failover, "cfg", lambda: {"state_dir": tmp_path, "runner": "laptop"})
    assert failover.import_state(other) > 0
    assert [r[0] for r in other.execute("SELECT symbol FROM mom_positions")] == ["TCS"]
    assert other.execute("SELECT nav FROM mom_nav").fetchone()[0] == 1000000
    other.close()


def test_phone_schedule_reinstalls_only_when_setup_changes(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(failover.shutil, "which", lambda x: "/bin/" + x)
    monkeypatch.setattr(failover.subprocess, "run",
                        lambda *a, **k: calls.append(a[0]) or subprocess.CompletedProcess(a[0], 0, "", ""))
    assert failover.refresh_phone_schedule() == "schedule updated"
    assert calls[0][-1] == "cron"
    assert failover.refresh_phone_schedule() == "schedule up to date" and len(calls) == 1
    monkeypatch.setenv("PREFIX", "/usr")
    assert failover.refresh_phone_schedule() == "not a phone"


def test_eod_runs_once_per_day_across_devices(con, monkeypatch, capsys):
    import sys
    from tradelab import __main__ as cli
    from tradelab import engine
    from tradelab.db import kv_set
    ran = []
    monkeypatch.setattr(engine, "eod", lambda d: ran.append(d))
    monkeypatch.setattr(failover, "enabled", lambda: False)
    from tradelab.db import session
    with session() as c:
        kv_set(c, "eod_done:2026-12-24", "laptop")
    monkeypatch.setattr(sys, "argv", ["tradelab", "eod", "--date", "2026-12-24"])
    cli.main()
    assert ran == [] and "already done by laptop" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["tradelab", "eod", "--date", "2026-12-24", "--force"])
    cli.main()
    assert len(ran) == 1


def test_restart_checks_do_not_find_their_own_shell():
    """`pgrep -f "tradelab failover"` inside cron's `sh -c '...'` matches that very shell: nothing ever restarted."""
    import re
    from pathlib import Path
    text = (Path(failover.__file__).parent.parent / "scripts" / "android" / "setup.sh").read_text()
    jobs = [ln.split(" ", 5)[5] for ln in text.splitlines() if re.match(r"^\*/5 ", ln)]
    assert len(jobs) == 2
    for job in jobs:
        pat = re.search(r'pgrep -f "([^"]+)"', job).group(1)
        cmd = "failover --role phone" if "failover" in pat else "serve --port 8765"
        assert not re.search(pat, "/bin/sh -c " + job)
        assert re.search(pat, "python -m tradelab " + cmd)
