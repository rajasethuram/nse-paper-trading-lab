"""The lab on the free server: the lock holds, the right job runs at the right time, nothing private is printed. All figures are invented."""
import base64
import json
import re
import shutil
import subprocess
from datetime import datetime

import pytest

pytest.importorskip("cryptography")
from tradelab import engine, online as o, website as w  # noqa: E402

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
DAY, NEXT = "2026-12-30", "2026-12-31"                                                      # a Wednesday and a Thursday


@pytest.fixture()
def server(tmp_path, monkeypatch):
    """A repository with an empty page branch, as on GitHub."""
    far, near = tmp_path / "far.git", tmp_path / "near"
    run = lambda *a, cwd=None: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "--bare", str(far))
    run("init", "-q", "-b", o.BRANCH, str(near))
    for k, v in (("user.name", "t"), ("user.email", "t@t.t"), ("commit.gpgsign", "false")):
        run("config", k, v, cwd=near)
    run("remote", "add", "origin", str(far), cwd=near)
    (near / "index.html").write_text("locked")
    run("add", "-A", cwd=near)
    run("commit", "-qm", "empty", cwd=near)
    run("push", "-q", "origin", o.BRANCH, cwd=near)
    monkeypatch.setattr(o, "REPO", near)
    monkeypatch.setattr(w, "file", lambda: tmp_path / "records.json")
    monkeypatch.setattr(o, "key", lambda: bytes(range(32)))
    monkeypatch.setattr(engine, "refresh_holidays", lambda: True)
    monkeypatch.setattr(o, "now", lambda: datetime(2026, 12, 30, 9, 21))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return near


def records(server):
    return json.loads(o.unlock(o.fetch()[1], bytes(range(32))))


def test_only_the_key_opens_the_records():
    k = bytes(range(32))
    blob = o.lock(b'[{"k":"now"}]', k)
    assert o.unlock(blob, k) == b'[{"k":"now"}]' and b"now" not in blob and o.lock(b"x", k) != o.lock(b"x", k)
    with pytest.raises(SystemExit):
        o.unlock(blob, bytes(32))


def test_the_key_is_taken_from_the_secret_or_from_the_whole_link(monkeypatch, tmp_path):
    monkeypatch.setattr(o.config, "ROOT", tmp_path)
    monkeypatch.delenv("LAB_KEY", raising=False)
    assert o.key() is None
    for text in (KEY, f" {KEY}\n", f"{o.SITE}#k={KEY}"):
        monkeypatch.setenv("LAB_KEY", text)
        assert o.key() == bytes(range(32))
    monkeypatch.setenv("LAB_KEY", KEY[:-1])
    with pytest.raises(SystemExit):
        o.key()
    monkeypatch.delenv("LAB_KEY")
    first = o.link()
    assert first == o.link() and re.fullmatch(re.escape(o.SITE) + r"#k=[\w-]{43}", first) and (tmp_path / "online.key").stat().st_mode & 0o77 == 0


@pytest.mark.parametrize("when,booked,plan,want", [
    ("2026-12-30 06:11", True, None, ["morning"]), ("2026-12-30 08:41", False, None, ["evening", "morning"]), ("2026-12-30 09:05", True, None, []),
    ("2026-12-30 09:21", True, None, ["live"]), ("2026-12-30 15:43", True, None, ["live"]), ("2026-12-30 16:41", True, None, ["evening", "tomorrow"]),
    ("2026-12-29 20:47", True, {"trades": [1]}, []), ("2026-12-29 20:47", True, {"trades": [1], "missing": {"F&O": "late"}}, ["tomorrow"]),
    ("2027-01-02 11:00", False, None, ["evening", "tomorrow"])])
def test_the_clock_decides_what_is_due(when, booked, plan, want, monkeypatch):
    monkeypatch.setattr(o, "is_trading_day", lambda d: d.weekday() < 5)
    days = {"2026-12-29": {"state": "official" if booked else "first"}, DAY: {"plan": plan or {}}}
    assert o.due({"days": days}, datetime.fromisoformat(when)) == want


def test_a_run_updates_the_locked_page_and_prints_nothing_private(server, monkeypatch, capsys):
    monkeypatch.setattr(o, "due", lambda data, t: ["live", "evening"])

    def live(data, d):
        w.day_of(data, d)["trades"] = [{"s": "SECRETCO", "net": 5}]
        return {"day": DAY}
    monkeypatch.setattr(w, "live", live)
    monkeypatch.setattr(w, "evening", lambda con, data, d: 1 / 0 if data["days"][DAY]["trades"][0]["s"] == "SECRETCO" else None)
    o.main()
    rows, said = records(server), capsys.readouterr().out
    now = rows[0]
    assert rows[0]["k"] == "now" and now["server"]["did"] == ["live", "evening"] and "ZeroDivisionError" in now["server"]["trouble"]
    assert "SECRETCO" in json.dumps(rows) and "SECRETCO" not in said and "Zero" not in said and "live: done" in said and "evening: a fault" in said
    page = subprocess.run(["git", "-C", str(server), "show", f"{o.REF}:index.html"], capture_output=True, text=True).stdout
    o.fetch()
    assert "SECRETCO" not in page
    names = subprocess.run(["git", "-C", str(server), "ls-tree", "--name-only", o.REF], capture_output=True, text=True).stdout.split()
    assert names == [".nojekyll", "index.html", "records.bin", "robots.txt"]


def test_a_note_and_a_run_at_the_same_time_lose_nothing(server, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(o, "due", lambda data, t: [])
    o.main()
    assert "Nothing is due" in capsys.readouterr().out
    text = tmp_path / "x.json"
    text.write_text(json.dumps({"day": DAY, "head": "first"}))
    o.main(str(text))
    real, turn = o.fetch, []

    def fetch():
        got = real()
        if not turn:                                                                        # right after this look somebody else updates the page
            turn.append(1)
            theirs = json.loads(o.unlock(got[1], bytes(range(32))))
            next(r for r in theirs if r["k"] == "day")["learned"] = ["theirs"]
            assert o.publish(got[0], {o.LOCKED: o.lock(json.dumps(theirs).encode(), bytes(range(32)))}, "other")
        return got
    monkeypatch.setattr(o, "fetch", fetch)
    text.write_text(json.dumps([{"day": DAY, "head": "second"}]))
    o.main(str(text))
    monkeypatch.setattr(o, "fetch", real)
    day = next(r for r in records(server) if r["k"] == "day")
    assert day["head"] == "second" and day["learned"] == ["theirs"] and "once more" in capsys.readouterr().out


def test_every_start_of_the_day_is_written_down_and_one_command_shows_the_day(server, monkeypatch, capsys):
    monkeypatch.setattr(o, "due", lambda data, t: ["live"])
    monkeypatch.setattr(w, "live", lambda data, d: w.day_of(data, d).update(net=5, trades=[{"s": "A"}]) or {})
    o.main()
    monkeypatch.setattr(o, "now", lambda: datetime(2026, 12, 30, 9, 51))
    o.main()
    (w.file()).unlink()                                                                       # another machine: the records come from the website
    seen = o.show()
    assert seen["server"]["starts"] == [["2026-12-30T09:21", "Claude", "live"], ["2026-12-30T09:51", "Claude", "live"]]
    assert seen["today"]["net"] == 5 and seen["next"] is None and o.show(DAY)["today"]["trades"] == [{"s": "A"}]
    monkeypatch.setattr(o, "now", lambda: datetime(2026, 12, 31, 9, 21))
    o.main()
    assert o.show()["server"]["starts"] == [["2026-12-31T09:21", "Claude", "live"]]            # a new day starts a new list
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(SystemExit, match="public"):
        o.show()


def test_the_server_never_starts_a_new_history(server, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(o, "due", lambda data, t: 1 / 0)
    o.main()
    assert "has no records.bin" in capsys.readouterr().out and o.fetch()[1] is None


def test_only_price_files_stay_on_the_server(con):
    con.execute("INSERT INTO daily_bars(symbol, date, series, close) VALUES ('A', ?, 'EQ', 1)", (DAY,))
    con.execute("INSERT INTO kv(k, v) VALUES ('mom_decided', 'x')")
    con.commit()
    o.only_prices(con)
    left = {t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") if con.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()}
    assert left <= o.PRICES and "daily_bars" in left


def test_the_browser_opens_what_the_server_locked():
    """The page's own code (WebCrypto and gzip) against the Python lock."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not here")
    html = w.PAGE.read_text()
    code = html[html.index("async function records()"):html.index("function closed(e)")]
    blob = base64.b64encode(o.lock('[{"k":"now","x":"₹1 lakh"}]'.encode(), bytes(range(32)))).decode()
    js = f"""const LOCKED = true, keep = {{get: () => null, set: () => {{}}}}; let key = null; const location = {{hash: "#k={KEY}"}};
      globalThis.fetch = async () => new Response(Buffer.from("{blob}", "base64"));
      {code}
      records().then(r => {{ console.log(r[0].x); key = "A".repeat(43); location.hash = ""; return records(); }}).catch(e => console.log(e));"""
    out = subprocess.run([node, "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert out.stdout.split("\n")[:2] == ["₹1 lakh", "locked"], out.stderr
