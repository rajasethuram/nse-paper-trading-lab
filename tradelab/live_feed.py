"""Live prices for the owner's page, every minute while the market is open (.github/workflows/live.yml, on GitHub's free server).

  python -m tradelab live [--until 12:20]

Each round takes NSE's list of all stocks (three requests) and the minutes of the stocks we trade today, works out the page's answers with the same
programs as always (website.live, screens.answers), and puts what changed since the last full update into a small locked file on the branch `live`:
live-<minute>.bin. A new name each minute, because GitHub gives out an old copy of a known name for five minutes. The branch also keeps the day's
base file (desk): NSE's daily prices of the last 75 sessions, so the server can start within seconds.
The files are locked like all others (online.py). The log is public: it names minutes and seconds, never a trade. Paper trading only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import re
import sqlite3
import time as clock
from datetime import date, datetime

from . import engine, live_day, market_pages, momentum_book, news, online, screens, website
from .data import nse_chart
from .db import session
from .market import is_trading_day, now

BRANCH, REF = "live", "refs/online/live"
OPEN, CLOSE = "09:15", "15:32"
SESSIONS = 75                                                       # the three-month map needs 63
KEEP = 10                                                           # so many minutes stay on the branch
FULL = 15                                                           # minutes between two looks at the candles of the stocks that are only held
LEFT_OUT = {"delivery", "fo_facts", "announcements", "fo_bars", "intraday_bars", "daily_bars", *online.OWN}       # not needed during the day, or already in books.bin
DAILY = ("symbol", "date", "series", "open", "high", "low", "close", "prev_close", "volume", "turnover")


# ------------------------------------------------------------------ the branch

def head(remote: str = BRANCH, ref: str = REF) -> dict[str, str]:
    """{file name: git's number of its content} of the branch, or nothing if it is not there yet."""
    online.git("fetch", "-q", "--depth=1", "origin", f"+refs/heads/{remote}:{ref}", check=False)
    got = online.git("ls-tree", ref, check=False)
    return {n: x.split()[2] for x, _, n in (r.partition("\t") for r in got.stdout.decode().splitlines())} if got.returncode == 0 else {}


def put(rows: dict[str, str], files: dict[str, bytes], words: str) -> dict[str, str]:
    """One single commit again: rows are the files that stay."""
    rows = rows | {n: online.git("hash-object", "-w", "--stdin", data=b).stdout.decode().strip() for n, b in files.items()}
    tree = online.git("mktree", data="".join(f"100644 blob {h}\t{n}\n" for n, h in sorted(rows.items())).encode()).stdout.decode().strip()
    commit = online.git("-c", "user.name=paper trading lab", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", "commit-tree", tree, "-m", words).stdout.decode().strip()
    online.git("push", "-q", "--force", "origin", f"{commit}:refs/heads/{BRANCH}")
    return rows


# ------------------------------------------------------------------ the day's base

def desk(con: sqlite3.Connection, k: bytes) -> bool:
    """After a full update: the prices the live server starts from, once for each new day."""
    newest = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    name, there = f"desk-{newest}.bin", head()
    if not newest or name in there:
        return False
    first = con.execute("SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT ?)", (SESSIONS,)).fetchone()[0]
    out = {}
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t not in LEFT_OUT:
            q = con.execute(f"SELECT * FROM {t}")
            out[t] = [[c[0] for c in q.description], [list(r) for r in q]]
    rows = con.execute(f"SELECT {','.join(DAILY)} FROM daily_bars WHERE date>=? ORDER BY symbol, date", (first,)).fetchall()
    out["daily_bars"] = [list(DAILY), None, [[r[i] for r in rows] for i in range(len(DAILY))]]              # by columns: half the size
    put({n: h for n, h in there.items() if not n.startswith("desk-")}, {name: online.lock(json.dumps(out, separators=(",", ":")).encode(), k)}, f"prices up to {newest}")
    return True


def unpack(con: sqlite3.Connection, x: dict) -> None:
    for t, (cols, rows, *by) in x.items():
        have = {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
        if not have:
            con.execute(f"CREATE TABLE {t} ({','.join(cols)})")
        con.executemany(f"INSERT OR REPLACE INTO {t}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", zip(*by[0]) if by else rows)
    con.commit()


# ------------------------------------------------------------------ prices of this moment

class Prices:
    """NSE's candles without asking for every stock every minute: today's trades and the indices each round; the other stocks every FULL minutes,
    in between the price from NSE's list stands behind their candles."""

    def __init__(self) -> None:
        self.kept: dict = {}
        self.left = 0
        self.watch: set[str] = set()
        self.market: dict = {}
        self.once: dict = {}
        self.ask = nse_chart.candles

    def candles(self, symbol: str, d: date, *a, **kw) -> list[dict]:
        at, rows = self.kept.get((symbol, d), (0, None))
        old = clock.time() - at > (20 if symbol in self.watch else FULL * 60)
        if rows is not None and old and symbol not in self.watch:                                 # a few each round, so that every round is quick
            old, self.left = self.left > 0, self.left - 1
        if rows is None or d == now().date() and old:
            try:
                rows = self.ask(symbol, d, *a, **kw) or rows
            except Exception:  # noqa: BLE001  (no answer for a moment: the last candles stay)
                if rows is None:
                    raise
            self.kept[symbol, d] = clock.time(), rows
        x = self.market.get("s", {}).get(symbol)
        if not rows or not x or symbol in self.watch or self.market["at"][:10] != d.isoformat():
            return rows or []
        h, m = map(int, self.market["at"][11:16].split(":"))
        t = nse_chart._fake_utc(d, datetime(2000, 1, 1, h, m).time()) * 1000
        return rows if rows[-1]["time"] >= t else [*rows, {"time": t, "open": x[0], "high": x[0], "low": x[0], "close": x[0], "volume": 0}]

    def only_once(self, name: str, fn):
        def got(*a, **kw):
            if (name, a[:1] if name == "preopen" else 0) not in self.once:
                self.once[name, a[:1] if name == "preopen" else 0] = fn(*a, **kw)
            return self.once[name, a[:1] if name == "preopen" else 0]
        return got

    @contextlib.contextmanager
    def used(self):
        """live_day asks here instead of NSE. The opening prices and the companies' messages do not change during the day."""
        was = nse_chart.candles, news.preopen, live_day.filings
        nse_chart.candles, news.preopen, live_day.filings = self.candles, self.only_once("preopen", was[1]), self.only_once("filings", was[2])
        try:
            yield
        finally:
            nse_chart.candles, news.preopen, live_day.filings = was

    def bars(self, d: date) -> dict[str, list]:
        return {s: nse_chart.regular_session(rows) for (s, x), (_, rows) in self.kept.items() if x == d and rows}


# ------------------------------------------------------------------ one round

def changed(new: dict, old: dict, day: str) -> dict:
    """What is not the same as in the page's full file, answer by answer: whole answers, the changed parts of one ("part"), today's candle ("more") or the name
    of an answer that says the same ("same"). The page works out the map itself. A past day does not change any more."""
    out = {}
    for url, x in new.items():
        if x == old.get(url) or url.startswith("/api/map") or url in old and (m := re.search(r"\d{4}-\d\d-\d\d", url)) and m[0] != day:
            continue
        if new.get(f"{url}?day={day}") == x:
            out[url] = {"same": f"{url}?day={day}"}
            continue
        if url == "/api/news" and url in old and [(r["symbol"], r["headlines"]) for r in x["rows"]] == [(r["symbol"], r["headlines"]) for r in old[url]["rows"]]:
            continue
        if url.endswith("?tf=1d") and x.get("candles"):
            was = old.get(url) or {}
            if {k: v for k, v in x.items() if k != "candles"} == {k: v for k, v in was.items() if k != "candles"}:
                continue                                                            # only the price: the page has it from the list
            x = x | {"candles": x["candles"][-1:], "more": True}
        elif isinstance(x, dict) and isinstance(old.get(url), dict):
            x = {"part": {k: v for k, v in x.items() if k not in old[url] or v != old[url][k]}}
        out[url] = x
    return out


def moment(base: dict, prices: Prices, d: date, market: dict) -> dict:
    """What the page needs to know about this minute."""
    data = copy.deepcopy(base["data"])
    day = data["days"].get(d.isoformat()) or {}
    prices.left, prices.watch, prices.market = 6, {t["s"] for t in (day.get("plan") or {}).get("trades", [])} | {"NIFTY 50", "NIFTY BANK"}, market
    with prices.used():
        said = website.live(data, d)
        for s in prices.watch:
            with contextlib.suppress(Exception):
                prices.candles(s, d)
    if said.get("error"):
        raise RuntimeError("no plan for today")
    website.chain(data)
    data["now"]["market"], data["now"]["updated"] = market_pages.brief(market), now().strftime("%Y-%m-%dT%H:%M")
    records = [data["now"], *data["old"], *data.get("past", []), *data["days"].values()]
    files, wrong = screens.answers(records, market, base["stocks"], base["books"], bars=prices.bars(d))
    if "now" not in files:
        raise RuntimeError("no answers: " + wrong[-300:])
    mine = json.loads(files["minutes"]) if "minutes" in files else {}
    first = nse_chart._fake_utc(d, datetime.min.time())
    return {"at": market["at"], "from": base["at"], "answers": changed(json.loads(files["now"]), base["now"], d.isoformat()),
            "market": {k: market[k] for k in ("at", "open", "index", "s", "count", "kinds") if k in market},
            "minutes": {s: [r for r in rows if r[0] >= first] for s, rows in mine.items() if s in prices.watch},
            "rest": {s: [r for r in rows if r[0] >= first] for s, rows in mine.items() if s not in prices.watch}, "day": data["days"][d.isoformat()], "now": {k: data["now"][k] for k in ("market", "updated")}}


def base_of(k: bytes) -> dict:
    """The page's last full update."""
    at, blob = online.fetch()
    website.file().write_bytes(online.unlock(blob, k))
    data = website.load()
    return {"head": at, "at": data["now"].get("updated"), "data": data} | {n: online.last_time(n) for n in ("now", "stocks", "books", "market")}


def main(until: str | None = None) -> None:
    k, d = online.key(), now().date()
    if k is None:
        print("No key yet. The owner adds it once: Settings, Secrets and variables, Actions, New repository secret, name LAB_KEY.")
        return
    engine.refresh_holidays()
    end = min(until or CLOSE, CLOSE)
    if not is_trading_day(d) or now().strftime("%H:%M") >= end:
        print("The market is closed.")
        return
    rows, base, prices, last, faults = head(), base_of(k), Prices(), None, 0
    name = next((n for n in rows if n.startswith("desk-")), None)
    if not name:
        raise SystemExit("The branch has no base file yet: scripts/cloud.sh online writes it")
    with session() as con:
        momentum_book._ensure(con)
        unpack(con, json.loads(online.unlock(online.git("cat-file", "blob", rows[name]).stdout, k)))
    print(f"ready with {name[5:15]}", flush=True)
    extra = base["market"].get("news", [])
    while (t := now()).strftime("%H:%M") < end:
        if t.strftime("%H:%M") <= OPEN:
            clock.sleep(5)
            continue
        t0, minute = clock.time(), int(clock.time() // 60)
        try:
            if minute % 3 == 0 and online.fetch()[0] != base["head"]:                       # somebody wrote a full update in between
                base = base_of(k)
                extra = base["market"].get("news", extra)
            market = market_pages.snapshot(t)
            if minute % 10 == 0:
                with contextlib.suppress(Exception):
                    extra = market_pages.news(d, t.replace(tzinfo=None))
            x = moment(base, prices, d, market | {"news": extra})
            rest = {s: r for s, r in x.pop("rest").items() if r}
            held = {n: h for n, h in rows.items() if n.startswith("bars-")}
            files = {}
            if rest and minute - max([int(n[5:-4]) for n in held], default=0) >= FULL:                # their minutes: a file of its own, only read by the charts
                held, files = {}, {f"bars-{minute}.bin": online.lock(json.dumps(rest, separators=(",", ":")).encode(), k)}
            x["bars"] = next(iter(files or held), "")[5:-4]
            text = json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=str).encode()
            if x["market"] | {"m": x["minutes"]} != last:
                rows = held | {n: h for n, h in rows.items() if n.startswith("desk-") or n.startswith("live-") and int(n[5:-4]) > minute - KEEP}
                rows = put(rows, files | {f"live-{minute}.bin": online.lock(text, k)}, f"live prices {t:%d %b %H:%M}")
                last = x["market"] | {"m": x["minutes"]}
            print(f"{t:%H:%M}: NSE {market['at'][11:16]}, {clock.time() - t0:.0f} seconds", flush=True)
            faults = 0
        except Exception as exc:  # noqa: BLE001  (NSE or GitHub does not answer for a moment: the next minute tries again)
            faults += 1
            print(f"{t:%H:%M}: a fault ({type(exc).__name__}), number {faults}", flush=True)
            if faults >= 20:
                raise SystemExit("too many faults one after the other") from None
        s = clock.time() % 60
        clock.sleep(3 - s if s < 2 and minute != int(clock.time() // 60) else 63 - s)                # the next minute, three seconds late, so that NSE has it
