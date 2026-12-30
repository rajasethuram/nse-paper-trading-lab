"""The dark website on the free host: every answer is worked out before, in a copy of the database."""
import json
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from tradelab import config, screens, website
from tradelab.db import session

DAY = "2026-12-30"
PATH = [99.5, 99, 98]


def trade(s, how="open", **kw):
    return {"s": s, "q": 100, "open": 100.0, "sold": 99.95, "back": 98.0, "at": "11:44", "how": how, "net": 170.0, "path": PATH, **kw}


RECORDS = [{"k": "now"},
           {"k": "old", "s": "OLDCO", "q": 10, "bought": "2026-12-08", "buy": 50.0, "stop": 45.0, "target": 60.0, "state": "open", "px": 48.0, "sold": None, "why": "", "pnl": -25, "days": 15, "setup": "swing_rsi2_dip"},
           {"k": "old", "s": "NOPRICE", "q": 1, "bought": "2026-12-14", "buy": None, "state": "none"},
           {"k": "old", "s": "RESULTONLY", "q": None, "bought": None, "buy": None, "state": "sold", "sold": "2026-12-17", "px": None, "pnl": -500},
           {"k": "past", "style": "day", "day": "2026-12-11", "at": "10:05", "s": "PASTCO", "short": False, "q": 5, "px": 10.0, "out": 11.0, "to": "2026-12-11T15:10", "net": 4.0, "why": "fixed time"},
           {"k": "day", "day": "2026-12-28", "state": "official", "trades": [{k: v for k, v in trade("FIRST", "fixed time", at="15:00").items() if k != "open"}], "calls": [{"s": "AAA", "c": "UP", "m": 1.2, "ok": 1}]},
           {"k": "day", "day": DAY, "state": "live", "trades": [trade("AAA"), trade("BBB", "3% stop-loss", back=103.0, net=-330.0, at="10:01")], "sold_old": [{"s": "OLDCO", "q": 10, "px": 47.0}],
            "plan": {"trades": [{"s": "AAA", "why": "Rose without news", "news": "Wins big order"}], "refused": {"CCC": "watch list"}, "calls": {"up": ["AAA"], "down": ["BBB"]}}}]
MARKET = {"at": DAY + "T11:44", "open": True, "index": [["Nifty 50", 25000.0, 1.0]], "count": [1, 1, 0], "s": {"AAA": [98.0, -2.0, 12.0], "BBB": [103.0, 3.0, 9.0]}, "news": [["BBB", DAY + "T08:00", "Resignation of the director", "http://x", 1]]}
SHARES = {"kinds": ["Cars"], "s": {"AAA": ["A Company", 0, 12.0, 100.0], "BBB": ["B Company", -1, 9.0, 100.0]}, "firms": {"AAA": [["2026-09-30", 120, 12], ["2025-09-30", 100, 10]]}}


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    """The real database, with 60 days of prices of three stocks."""
    (tmp_path / "config").mkdir()
    shutil.copy(Path(screens.__file__).parent.parent / "config" / "settings.toml", tmp_path / "config")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(screens.config, "path", lambda k: tmp_path / config.settings()["paths"][k])
    db = tmp_path / config.settings()["paths"]["db"]
    db.parent.mkdir(parents=True)
    days = [d for d in (date(2026, 10, 1) + timedelta(i) for i in range(90)) if d.weekday() < 5 and d.isoformat() < DAY]
    from tradelab.db import connect
    con = connect(str(db))
    for s in ("AAA", "BBB", "OLDCO"):
        con.executemany("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,turnover) VALUES (?,?,'EQ',100,101,99,100,100,1000000,100000000)", [(s, d.isoformat()) for d in days])
    con.executemany("INSERT INTO index_bars(name,date,open,high,low,close,prev_close) VALUES ('Nifty 50',?,24700,24800,24600,24752,24700)", [(d.isoformat(),) for d in days])
    con.commit()
    con.close()
    return db


def test_the_running_day_is_told_as_it_is_and_the_real_books_stay_untouched(lab):
    before = lab.read_bytes()
    files, said = screens.answers(RECORDS, MARKET, SHARES)
    assert set(files) == {"now", "minutes"}, said
    x = json.loads(files["now"])
    t = {r["symbol"]: r for r in x[f"/api/day/{DAY}"]["trades"]}
    assert (t["AAA"]["exit_reason"], t["AAA"]["exit_price"], t["AAA"]["net_pnl"], t["AAA"]["direction"]) == ("now", 98.0, 170.0, "SHORT")
    assert t["BBB"]["exit_reason"] == "stop" and t["OLDCO"]["exit_reason"] == "rule_switched_off" and t["OLDCO"]["net_pnl"] == -35.0
    assert x["/api/book/intraday"]["account"]["running"] == 1 and {c["d"] for c in x["/api/calendar?book=intraday"]} == {"2026-12-11", "2026-12-28", DAY}
    old = x["/api/book/swing?light=true"]["account"]
    assert (old["trades"], old["equity"] - old["start"], old["win_pct"]) == (2, -535.0, 0.0)               # -35 and the trade of which only the result is known
    assert x["/api/live"]["market_open"] and x["/api/summary"]["updated"] == MARKET["at"] and not any("NOPRICE" in json.dumps(v) for v in x.values())
    assert x["/api/map?period=1d"] and x["/api/calls"] and x["/api/story"] and x["/api/news"] and x["/api/momentum-book"] is not None
    assert len(json.loads(files["minutes"])["AAA"]) == len(PATH)                                         # without NSE's minutes, the five-minute prices of the records
    assert lab.read_bytes() == before


def test_the_evening_adds_a_page_for_every_important_stock(lab):
    files, said = screens.answers(RECORDS, MARKET, SHARES, None, True)
    assert {"now", "minutes", "evening", "strategies", "options", *(f"page-{i:02d}" for i in range(32))} <= set(files), said
    page = json.loads(files[f"page-{screens.shelf('AAA'):02d}"])
    assert page["/api/profile/AAA"]["close"] == 100 and page["/api/results/AAA"]["quarters"][0]["profit_yoy_pct"] == 20.0
    e = json.loads(files["evening"])
    assert e["/api/journal"]["journal"]["date"] == "2026-12-28" and "/api/replay/2026-12-28" in e and e["/api/report"]


def test_the_free_server_gets_our_books_from_the_locked_file(lab):
    with session() as con:
        cols = [c[1] for c in con.execute("PRAGMA table_info(log)")]
    books = {"log": [cols, [[{"id": 1, "ts": "2026-12-29", "level": "info", "kind": "lab", "message": "KEPTLINE"}.get(c) for c in cols]]]}
    files, said = screens.answers(RECORDS, MARKET, SHARES, books)
    assert "KEPTLINE" in files["now"].decode(), said


def test_one_failing_question_does_not_stop_the_others(capsys):
    out = {}
    screens.ask(out, "/a", lambda: 1 / 0)
    screens.ask(out, "/b", lambda: {"x": float("nan"), "d": date(2026, 1, 1)})
    assert out == {"/b": {"x": None, "d": "2026-01-01"}} and "ZeroDivisionError" in capsys.readouterr().err


def test_the_page_for_the_free_host_has_every_page_of_the_old_one_and_no_fault(tmp_path):
    page, old = website.dark(), (website.HERE / "web" / "index.html").read_text()
    ids = lambda x: set(re.findall(r'<section id="(\w+)"', x))  # noqa: E731
    assert ids(old) <= ids(page) and len(ids(old)) == 17 and 'src="/' not in page and 'href="/' not in page and "noindex" in page
    if not shutil.which("node"):
        pytest.skip("needs node")
    for i, m in enumerate(re.finditer(r"<script>(.*?)</script>", page, re.S)):
        (tmp_path / f"{i}.js").write_text(m.group(1))
        assert subprocess.run(["node", "--check", str(tmp_path / f"{i}.js")], capture_output=True, timeout=30).returncode == 0


def test_every_question_of_the_page_has_an_answer():
    """A new question in index.html needs an answer in screens.py or online.js, or that page stays empty online."""
    page = (website.HERE / "web" / "index.html").read_text()
    asked = {re.match(r"/api/[\w-]+(?:/(?:desk|chain))?", x)[0] for x in re.findall(r'get\([`"](/api/[^`"$]*)', page)}
    known = (Path(screens.__file__).read_text() + (website.HERE / "web" / "online.js").read_text())
    assert len(asked) > 30 and not [a for a in asked if a not in known]


def test_a_short_sale_is_never_called_bought():
    """29 Dec 2026: a day trade that won read as a loss, because the page said bought at 100.98 and sold at 97.31."""
    page = (website.HERE / "web" / "index.html").read_text()
    assert '"Bought", t=>`${inr(t.entry_price' not in page and 'text:"buy ₹"' not in page and "Sold first" in page and "wins when the price falls" in page
