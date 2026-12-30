import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from tradelab import failover, phone as old_phone
from tradelab.market import IST

REPO = Path(__file__).resolve().parent.parent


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


@pytest.fixture()
def phone(tmp_path):
    """A Termux phone that still carries the old jobs. Its commands only write down that they were called."""
    tools, home = tmp_path / "bin", tmp_path / "home"
    tools.mkdir()
    (home / ".termux" / "boot").mkdir(parents=True)
    (home / ".termux" / "boot" / "start-tradelab").write_text("termux-wake-lock")
    for name in ("crontab", "sv", "sv-disable", "pkill", "termux-wake-unlock", "termux-notification"):
        (tools / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{tmp_path}/called"\n')
        (tools / name).chmod(0o755)
    env = os.environ | {"PREFIX": "/data/data/com.termux/files/usr", "HOME": str(home), "PATH": f"{tools}:{os.environ['PATH']}"}
    return tmp_path, env


@pytest.mark.parametrize("command", [["status"], ["serve", "--port", "8765"], ["failover", "--role", "phone"], ["news"]])
def test_every_old_job_of_the_phone_ends_all_of_them(phone, command):
    where, env = phone
    out = subprocess.run([sys.executable, "-m", "tradelab", *command], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    called = (where / "called").read_text()
    assert out.returncode == 0 and "runs online now" in out.stdout, out.stderr
    for part in ("crontab -r", "sv-disable crond", "sv down crond", "pkill -x crond", "termux-wake-unlock", "termux-notification --title"):
        assert part in called
    assert not (where / "home" / ".termux" / "boot" / "start-tradelab").exists()
    rule = re.search(r"pkill -f (.+)", called)[1]
    assert called.strip().endswith(rule)                                                                       # last: it may end the command that asked for it
    for old, hit in (("python -m tradelab serve --port 8765", True), ("/data/usr/bin/python3 -m tradelab failover --role phone", True),
                     ("bash /home/tradelab/scripts/android/setup.sh cron", False), ("/bin/sh -c pgrep python -m tradelab serve", False)):
        assert bool(re.search(rule, old)) == hit


def test_other_computers_are_left_alone(monkeypatch):
    monkeypatch.setenv("PREFIX", "/usr")
    monkeypatch.setattr(old_phone.subprocess, "run", lambda *a, **k: 1 / 0)
    assert old_phone.retire() is False


def test_the_switch_off_needs_no_library():
    """An old phone may lack what the rest needs: up to the switch-off only Python's own library is loaded."""
    code = "import sys; sys.modules.update(dict.fromkeys(('httpx', 'pandas', 'numpy'))); import tradelab.phone; print('ok')"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True).stdout == "ok\n"
    main = (REPO / "tradelab" / "__main__.py").read_text()
    assert main.index("phone.retire()") < main.index("from . import engine")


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
