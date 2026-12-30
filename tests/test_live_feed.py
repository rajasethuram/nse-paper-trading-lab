"""Live prices every minute: small files, few questions to NSE, nothing private in the log. All figures are invented."""
import json
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest

pytest.importorskip("cryptography")
from tradelab import live_feed as f, market_pages, online as o, website as w  # noqa: E402
from tradelab.data import nse_chart  # noqa: E402
from tradelab.db import session  # noqa: E402
from tests.test_online import server  # noqa: E402,F401  (the repository in a folder)

D, DAY = date(2026, 12, 30), "2026-12-30"
KEY = bytes(range(32))


def bar(hhmm: str, px: float) -> dict:
    h, m = map(int, hhmm.split(":"))
    return {"time": nse_chart._fake_utc(D, datetime(2000, 1, 1, h, m).time()) * 1000, "open": px, "high": px, "low": px, "close": px, "volume": 1}


def test_only_what_changed_is_sent():
    old = {"/api/live": {"time": "9:21", "market_open": True}, "/api/day/2026-12-29": {"net": 1}, "/api/map?period=1w": {"x": 1}, "/api/trades": [1], "/api/same": [2],
           "/api/chart/A?tf=1d": {"trades": [], "candles": [1, 2, 3]}, "/api/chart/B?tf=1d": {"trades": [], "candles": [1, 2, 3]}}
    new = {"/api/live": {"time": "9:22", "market_open": True}, "/api/day/2026-12-29": {"net": 2}, f"/api/day/{DAY}": {"net": 5}, "/api/map?period=1w": {"x": 2}, "/api/trades": [1, 2], "/api/same": [2],
           "/api/book": {"r": 1}, f"/api/book?day={DAY}": {"r": 1}, "/api/chart/A?tf=1d": {"trades": [7], "candles": [1, 2, 4]}, "/api/chart/B?tf=1d": {"trades": [], "candles": [1, 2, 4]}}
    assert f.changed(new, old, DAY) == {"/api/live": {"part": {"time": "9:22"}}, f"/api/day/{DAY}": {"net": 5}, "/api/trades": [1, 2], "/api/book": {"same": f"/api/book?day={DAY}"},
                                        f"/api/book?day={DAY}": {"r": 1}, "/api/chart/A?tf=1d": {"trades": [7], "candles": [4], "more": True}}


def test_nse_is_asked_every_minute_only_for_todays_trades(monkeypatch):
    asked, at = [], [1000.0]
    monkeypatch.setattr(f, "now", lambda: datetime(2026, 12, 30, 10, 5))
    monkeypatch.setattr(f.clock, "time", lambda: at[0])
    p = f.Prices()
    p.ask = lambda s, d, *a, **k: asked.append(s) or [bar("09:15", 100)]
    p.watch, p.market = {"MINE"}, {"at": f"{DAY}T10:04", "s": {"HELD": [90, -1, 2], "MINE": [80, 1, 2]}}
    assert [b["close"] for b in p.candles("HELD", D)] == [100, 90] and [b["close"] for b in p.candles("MINE", D)] == [100]                    # a held stock: NSE's list gives the newest price
    at[0] += 60
    p.left = 6
    p.candles("HELD", D), p.candles("MINE", D), p.candles("HELD", date(2026, 12, 29))
    assert asked == ["HELD", "MINE", "MINE", "HELD"]
    at[0] += f.FULL * 60
    p.left = 0                                                                              # enough for this round
    p.candles("HELD", D)
    assert len(asked) == 4
    p.left = 1
    p.candles("HELD", D)
    assert len(asked) == 5 and p.left == 0
    p.ask = lambda *a, **k: 1 / 0                                                           # NSE does not answer for a moment
    assert p.candles("MINE", D)[0]["close"] == 100


@pytest.fixture()
def lab(server, monkeypatch, tmp_path):  # noqa: F811
    """A full update stands on the page, the base file on the branch of the live server."""
    monkeypatch.setattr(f, "now", lambda: datetime(2026, 12, 30, 10, 0, 5))
    monkeypatch.setattr(f, "is_trading_day", lambda d: True)
    monkeypatch.setattr(f.engine, "refresh_holidays", lambda: True)
    (tmp_path / "config").mkdir()
    shutil.copy(o.config.ROOT / "config" / "settings.toml", tmp_path / "config")
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(o.config, "ROOT", tmp_path)
    data = {"now": {"k": "now"}, "old": [], "past": [], "days": {DAY: {"k": "day", "day": DAY, "state": "live", "plan": {"trades": [{"s": "SECRETCO"}]}, "trades": [{"s": "SECRETCO", "sold": 100}]}}}
    monkeypatch.setattr(w, "chain", lambda data: {})
    data["now"]["updated"] = f"{DAY}T09:21"
    rows = json.dumps([data["now"], *data["days"].values()]).encode()
    files = {o.LOCKED: o.lock(rows, KEY)} | {f"{n}.bin": o.lock(json.dumps(x).encode(), KEY) for n, x in {"now": {"/api/live": {"time": "9:21"}}, "stocks": {}, "books": {}, "market": {"news": []}}.items()}
    assert o.publish(o.fetch()[0], files, "full")
    with session() as con:
        con.execute("INSERT INTO daily_bars(symbol,date,series,close) VALUES ('A','2026-12-29','EQ',5)")
        con.commit()
        assert f.desk(con, KEY) and not f.desk(con, KEY)                                     # once for each new day
    return server


def test_a_round_puts_a_small_locked_file_on_its_own_branch_and_prints_nothing_private(lab, monkeypatch, capsys):
    minute = [0]
    monkeypatch.setattr(f.clock, "sleep", lambda s: minute.__setitem__(0, minute[0] + 1))
    monkeypatch.setattr(f.clock, "time", lambda: 29976900 * 60.0 + minute[0] * 60)
    monkeypatch.setattr(f, "now", lambda: datetime(2026, 12, 30, 10, minute[0]))
    monkeypatch.setattr(market_pages, "news", lambda d, t: [])

    def snapshot(t):
        if t.minute == 3:
            raise RuntimeError("SECRETCO")                                                 # a fault never names a stock
        return {"at": f"{t:%Y-%m-%dT%H:%M}", "open": True, "index": [["Nifty 50", 1.0, 2.0]], "count": [1, 2, 3], "kinds": [], "s": {"SECRETCO": [97, -3, 1]}}
    monkeypatch.setattr(market_pages, "snapshot", snapshot)
    monkeypatch.setattr(market_pages, "brief", lambda x: {"at": x["at"]})
    monkeypatch.setattr(w, "live", lambda data, d: data["days"][DAY].update(net=30) or {})
    monkeypatch.setattr(nse_chart, "candles", lambda s, d, *a, **k: [bar("09:15", 100)])
    first = nse_chart._fake_utc(D, datetime.min.time())
    monkeypatch.setattr(f.screens, "answers", lambda records, market, stocks, books, bars: ({"now": json.dumps({"/api/live": {"time": market["at"]}}).encode(),
                                                                                           "minutes": json.dumps({"SECRETCO": [[first - 9, 1], [first + 9, 2]], "HELDCO": [[first + 9, 3]]}).encode()}, ""))
    f.main("10:15")
    said, rows = capsys.readouterr().out, f.head()
    assert "SECRETCO" not in said and "a fault (RuntimeError), number 1" in said and said.count("NSE 10:") == 14
    live = sorted(n for n in rows if n.startswith("live-"))
    assert len(live) == f.KEEP and live[-1] == "live-29976914.bin" and "desk-2026-12-29.bin" in rows and len([n for n in rows if n.startswith("bars-")]) == 1
    x = json.loads(o.unlock(o.git("cat-file", "blob", rows[live[-1]]).stdout, KEY))
    assert x["at"] == f"{DAY}T10:14" and x["day"]["net"] == 30 and x["answers"] == {"/api/live": {"part": {"time": f"{DAY}T10:14"}}} and x["minutes"] == {"SECRETCO": [[first + 9, 2]]} and "rest" not in x
    assert f"bars-{x['bars']}.bin" in rows
    log = subprocess.run(["git", "-C", str(lab), "log", "--oneline", f.REF], capture_output=True, text=True).stdout.splitlines()
    assert len(log) == 1                                                                   # always one commit


def test_it_stops_when_the_market_is_closed_or_the_key_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(o, "key", lambda: None)
    f.main()
    monkeypatch.setattr(o, "key", lambda: KEY)
    monkeypatch.setattr(f.engine, "refresh_holidays", lambda: True)
    monkeypatch.setattr(f, "now", lambda: datetime(2026, 12, 30, 15, 40))
    f.main()
    assert "LAB_KEY" in (said := capsys.readouterr().out) and "The market is closed." in said


def test_the_page_lays_the_minute_over_its_full_files():
    if not (node := shutil.which("node")):
        pytest.skip("needs node")
    js = (Path(f.__file__).parent / "web" / "online.js").read_text()
    lay = js[js.index("const LAY = {"):js.index("async function seen(name)")]
    test = """
let live = {at: "2026-12-30T10:14", bars: "", minutes: {}, day: {day: "2026-12-30", trades: [{s: "A"}], net: 7}, now: {updated: "2026-12-30T10:16"}, market: {at: "2026-12-30T10:14", s: {A: [110, 5, 1]}},
  answers: {"/api/live": {part: {time: 2}}, "/api/b": {same: "/api/c"}, "/api/c": [1], "/api/chart/A?tf=1d": {trades: [1], candles: [{time: "2026-12-30", close: 9}], more: true}}};
""" + lay + """
const x = LAY.now({"/api/summary": {updated: "2026-12-30T09:21"}, "/api/live": {time: 1, open: true}, "/api/chart/A?tf=1d": {trades: [], candles: [{time: "2026-12-29", close: 8}, {time: "2026-12-30", close: 1}]},
  "/api/map?period=1w": {stocks: [{s: "A", close: 100, chg: 10}, {s: "B", close: 5, chg: -1}], up: 0, down: 0}});
const say = {live: x["/api/live"], b: x["/api/b"], candles: x["/api/chart/A?tf=1d"].candles.map(c => c.close), map: x["/api/map?period=1w"].stocks.map(s => s.chg), up: x["/api/map?period=1w"].up,
  old: LAY.now({"/api/summary": {updated: "2026-12-30T15:43"}, y: 1}).y, day: LAY.records([{k: "now", updated: "2026-12-30T09:21"}, {k: "day", day: "2026-12-30", net: 1}, {k: "day", day: "2026-12-29", net: 3}]).map(r => r.net ?? 0)};
console.log(JSON.stringify(say));"""
    got = json.loads(subprocess.run([node, "-e", test], capture_output=True, text=True, check=True).stdout)
    assert got == {"live": {"time": 2, "open": True}, "b": [1], "candles": [8, 9], "map": [21, -1], "up": 1, "old": 1, "day": [0, 7, 3]}
