"""The lab's own dark website, for the free host: every answer its pages ask for, worked out before and saved.

web/index.html asks tradelab/api.py for its data. A free host cannot run Python, so this module fills a copy of the database with what the online records
know (the day trades that run now, the 20 calls, the older trades, today's prices), asks api.py every question the pages can ask, and writes the answers down.
online.py locks and publishes them. web/online.js gives them to the page instead of the server.

  answers(...)   the public door: files {name: text}, worked out in an own process, so that the real database is never touched
"""
from __future__ import annotations

import calendar
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

from . import config
from .db import kv_get, kv_set

START, BRAIN = "2026-12-28", "intra_brain_short"
BACK = {"fixed time": "flat_by", "profit kept": "keep_profit", "3% stop-loss": "stop", "stop-loss": "stop", "time limit": "time", "its old rule is switched off": "rule_switched_off", "target reached": "target",
        "stop at the buying price": "breakeven", "stop at buying price": "breakeven"}
INDEX = {"Nifty 50": "Nifty 50", "Bank Nifty": "Nifty Bank", "Fear index": "India VIX"}
SHELVES = 32                                                        # stock pages: 32 files, so that a phone loads only the one it needs
PAGES = 230                                                         # the stocks with a full page: ours and the most traded ones


def shelf(symbol: str) -> int:
    return sum(map(ord, symbol)) % SHELVES


# ------------------------------------------------------------------ the copy of the database

def _put(con: sqlite3.Connection, table: str, **row) -> None:
    con.execute(f"INSERT OR REPLACE INTO {table}({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def _trade(con: sqlite3.Connection, s: str, setup: str, style: str, short: bool, q: int, on: str, px: float, out_at: str | None, out: float | None, why: str | None, net: float | None,
           stop: float | None = None, target: float | None = None, days: int | None = None) -> None:
    side = -1 if short else 1
    gross = None if out is None else round((out - px) * q * side, 2)
    stop = stop or px * (1 - .03 * side)
    _put(con, "trades", symbol=s, setup=setup, style=style, product=style, direction="SHORT" if short else "LONG", qty=q, entry_time=on, entry_price=px, stop=round(stop, 2),
         target=round(target or px * (1 + .12 * side), 2), risk_per_unit=round(abs(px - stop), 2), plan=json.dumps({"max_days": days}) if days else None, session_date=on[:10], exit_time=out_at, exit_price=out,
         exit_reason=BACK.get(why or "", why), gross_pnl=gross, charges=None if gross is None or net is None else round(gross - net, 2), net_pnl=net,
         r_net=None if net is None else round(net / max(abs(px - stop) * q, 1), 3), status="open" if out is None else "closed", data_source="online")


def older(con: sqlite3.Connection, records: list[dict], books: dict | None) -> None:
    """Our own books, when the database has forgotten them (on the free server), and the trades from before the test as the records know them."""
    for name, (cols, rows) in (books or {}).items():
        if name == "kv" or not con.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone():
            con.executemany(f"INSERT OR IGNORE INTO {name}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
    known = {(r[0], r[1]) for r in con.execute("SELECT symbol, substr(entry_time,1,10) FROM trades")}
    kv_set(con, "old_result_only", json.dumps([r["pnl"] for r in records if r["k"] == "old" and not r.get("buy") and r["state"] == "sold" and r.get("pnl") is not None]))
    for r in records:
        if r["k"] == "old" and r.get("buy") and (r["s"], r["bought"]) not in known:
            _trade(con, r["s"], r.get("setup") or "old", "swing", False, r["q"], r["bought"] + "T09:15:00", r["buy"], None if r["state"] == "open" else r["sold"] + "T09:15:00",
                   None if r["state"] == "open" else r["px"], r.get("why"), None if r["state"] == "open" else r["pnl"], r.get("stop"), r.get("target"), r.get("days"))
    for r in records:
        if r["k"] == "past" and r["style"] == "day" and r.get("out") and (r["s"], r["day"]) not in known:
            _trade(con, r["s"], r.get("by") or "old", "intraday", r["short"], r["q"], f"{r['day']}T{r['at']}:00", r["px"], r["to"] + ":00", r["out"], r["why"], r["net"], r.get("stop"))


def running(con: sqlite3.Connection, days: dict[str, dict], old: list[dict]) -> str | None:
    """The day trades that are not in the official books yet, and the older stocks sold today. Returns the day."""
    known, day = {r[0] for r in con.execute("SELECT DISTINCT session_date FROM trades WHERE setup=?", (BRAIN,))}, None
    for ds, d in days.items():
        if ds in known or not any(t.get("sold") for t in d.get("trades", [])):
            continue
        if d.get("state") in ("live", "first"):
            day = ds
        why = {t["s"]: t.get("why", "") for t in (d.get("plan") or {}).get("trades", [])}
        for t in (t for t in d.get("trades", []) if t.get("sold")):
            on, first = t["how"] == "open", t.get("open") or t["sold"]
            _trade(con, t["s"], BRAIN, "intraday", True, t["q"], ds + "T09:15:00", t["sold"], f"{ds}T{t['at']}:00", t["back"], "now" if on else t["how"], t["net"],
                   round(first * 1.03, 2), round(first * .88, 2))
            _put(con, "predictions", created_at=ds, session_date=ds, symbol=t["s"], style="intraday", setup=BRAIN, direction="SHORT", product="intraday", trigger_type="open", trigger_price=first,
                 stop=round(first * 1.03, 2), target=round(first * .88, 2), valid_until=ds, reasons=json.dumps([why.get(t["s"], "")]), status="triggered")
        for s, says in (d.get("plan") or {}).get("refused", {}).items():
            _put(con, "predictions", created_at=ds, session_date=ds, symbol=s, style="intraday", setup=BRAIN, direction="SHORT", product="intraday", trigger_type="open", stop=0, target=0, valid_until=ds,
                 reasons="[]", status="blocked", status_note=f"Brokers refuse to sell it first: {says}")
        for t in d["trades"]:
            first, got = calendar.timegm(date.fromisoformat(ds).timetuple()), t.get("path") or []
            if got and not con.execute("SELECT 1 FROM intraday_bars WHERE symbol=? AND ts>=? AND ts<?", (t["s"], first, first + 86400)).fetchone():
                con.executemany("INSERT INTO intraday_bars(symbol,ts,open,high,low,close,volume,source) VALUES (?,?,?,?,?,?,0,'records')",
                                [(t["s"], first + 33300 + 300 * i, a, max(a, c), min(a, c), c) for i, (a, c) in enumerate(zip([t["sold"], *got], got))])
        if ds != day:
            continue
        for x in d.get("sold_old") or []:
            r = next((r for r in old if r["s"] == x["s"] and r["state"] == "open"), None)
            if r and x.get("px"):
                net = round(x.get("pnl") or r["pnl"] + (x["px"] - r["px"]) * r["q"], 2)
                con.execute("UPDATE trades SET status='closed', exit_time=?, exit_price=?, exit_reason='rule_switched_off', net_pnl=?, gross_pnl=?, charges=? WHERE symbol=? AND style='swing' AND status='open'",
                            (ds + "T09:15:00", x["px"], net, round((x["px"] - r["buy"]) * r["q"], 2), round((x["px"] - r["buy"]) * r["q"] - net, 2), x["s"]))
    return day


def calls(con: sqlite3.Connection, days: dict[str, dict]) -> None:
    """Our 20 calls of each day, and the older chart calls of the days before."""
    for ds, d in days.items():
        rows = [(c["s"], c["c"], None, None, None, c.get("m"), c.get("ok"), c.get("why") or "") for c in d.get("calls") or []]
        if not rows and (d.get("plan") or {}).get("calls"):
            rows = [(s, side.upper(), None, None, None, None, None, "") for side in ("up", "down") for s in d["plan"]["calls"].get(side, [])]
        if not rows:
            rows = [(c["s"], c["c"], c.get("p"), c.get("ref"), c.get("close"), c.get("m"), c.get("ok"), c.get("why") or "") for c in (d.get("chart") or {}).get("calls", [])]
        run = d.get("state") == "live"
        for i, (s, side, p, ref, close, move, ok, why) in enumerate(rows):
            _put(con, "daily_calls", session_date=ds, symbol=s, side=side, rank=i % 10 + 1, prob=p and p / 100, ref_close=ref, reasons=json.dumps([why] if why else []), model="brain", close=close, ret_pct=move,
                 hit=None if ok is None or run else int(ok), net_pct=None if move is None else round((move if side == "UP" else -move) - .25, 2))


def sectors(con: sqlite3.Connection, shares: dict) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS sectors (symbol TEXT PRIMARY KEY, sector TEXT, sub_sector TEXT, updated TEXT)")
    con.executemany("INSERT OR REPLACE INTO sectors VALUES (?,?,?,'')", [(s, k, k) for s, x in shares.get("s", {}).items() if x[1] >= 0 for k in [shares["kinds"][x[1]]]])


def news(con: sqlite3.Connection, market: dict, days: dict[str, dict]) -> None:
    """The companies' messages at NSE, with a mark for good or bad words, and what was written about our own stocks."""
    from . import news as n
    con.execute(n.SCHEMA)
    ds, mine = market["at"][:10], {}
    for t in ((days.get(ds) or {}).get("plan") or {}).get("trades", []):
        if t.get("news"):
            mine[t["s"]] = t["news"]
    by: dict[str, list] = {}
    for s, at, text, url, *_ in market.get("news", []):
        by.setdefault(s, []).append({"title": text, "source": "NSE", "link": url, "time": at, "tone": (n._tone(text) or bool(n.re.search(n.FILING_BULL, text, n.re.I)) - bool(n.re.search(n.FILING_BEAR, text, n.re.I)))})
    for s, text in mine.items():
        by.setdefault(s, []).insert(0, {"title": text, "source": "read by Claude", "link": "", "time": ds, "tone": n._tone(text)})
    close = dict(con.execute("SELECT symbol, close FROM daily_bars WHERE date=(SELECT MAX(date) FROM daily_bars WHERE date<?)", (ds,)))
    for s, h in by.items():
        move = (market["s"].get(s) or [None, None])[1]
        _put(con, "morning_news", session_date=ds, symbol=s, score=max(-3, min(3, sum(x["tone"] for x in h))), mentions=len(h), tips="[]", headlines=json.dumps(h[:6]), filings="[]", gap_pct=None, ref_close=close.get(s), ret_pct=move)
    kv_set(con, f"news_stats_{ds}", json.dumps({"headlines_read": len(market.get("news", [])), "articles_read": len(mine), "sources": ["NSE"], "filings_read": len(market.get("news", [])), "stocks": len(by)}))


def minutes(con: sqlite3.Connection, day: str, symbols: list[str], bars: dict | None = None) -> None:
    """Today's prices minute by minute, for the stocks we have and the two indices. bars: the live server has them already."""
    from .data import nse_chart, store

    def get(s: str) -> tuple[str, list]:
        try:
            return s, nse_chart.regular_session(nse_chart.candles(s, date.fromisoformat(day)))
        except Exception:  # noqa: BLE001  (a stock without prices just has no minute chart)
            return s, []
    if bars is not None:
        for s in symbols:
            if bars.get(s):
                store.save_intraday(con, s, bars[s], "nse")
        return
    if os.environ.get("TRADELAB_OFFLINE"):
        return
    with ThreadPoolExecutor(8) as pool:
        for s, bars in pool.map(get, symbols):
            if bars:
                store.save_intraday(con, s, bars, "nse")


def prices(con: sqlite3.Connection, market: dict) -> None:
    """Today's prices as if the day ended now. High and low are only known where there are minutes."""
    day = market["at"][:10]
    if con.execute("SELECT 1 FROM daily_bars WHERE date=? LIMIT 1", (day,)).fetchone():
        return
    first = calendar.timegm(date.fromisoformat(day).timetuple())
    seen = {r[0]: r[1:] for r in con.execute("SELECT a.symbol, (SELECT open FROM intraday_bars b WHERE b.symbol=a.symbol AND b.ts>=? ORDER BY ts LIMIT 1), MAX(high), MIN(low) FROM intraday_bars a WHERE ts>=? GROUP BY symbol",
                                             (first, first))}
    con.executemany("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,turnover) VALUES (?,?,'EQ',?,?,?,?,?,?,?)", [
        (s, day, *(seen.get(s) or (p, p, p)), p, round(p / (1 + move / 100), 2), int(money * 1e7 / p), money * 1e7) for s, (p, move, money, *_) in market["s"].items() if p and move is not None])
    for name, p, move, *_ in market.get("index", []):
        if name in INDEX:
            _put(con, "index_bars", name=INDEX[name], date=day, **dict(zip(("open", "high", "low"), seen.get(INDEX[name].upper()) or (p, p, p))), close=p, prev_close=round(p / (1 + move / 100), 2))


def options(con: sqlite3.Connection) -> list[str]:
    """NSE's futures and options file of the last two days. The books keep only its sums."""
    from . import fno
    from .data import bhavcopy, store
    out: list[str] = []
    for ds in [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT 2")][::-1]:
        try:
            d = date.fromisoformat(ds)
            fo = bhavcopy.load_fo(d)
            store.save_fo_summary(con, fno.summarize(fo, d, fno.spot_lookup(con, d)))
            store.save_fo(con, fo)
            out = sorted(fo["underlying"].unique())
        except Exception as exc:  # noqa: BLE001  (not published yet, or offline: the older sums stay)
            print("options:", repr(exc)[:160], file=sys.stderr)
    return out


# ------------------------------------------------------------------ the questions

def ask(out: dict, url: str, fn, *a, **kw) -> None:
    """One question and its answer. A page whose answer fails says so by itself; the others are not touched."""
    t0 = time.time()
    try:
        out[url] = json.loads(json.dumps(fn(*a, **kw), default=str).replace("NaN", "null").replace("-Infinity", "null").replace("Infinity", "null"))
    except Exception as exc:  # noqa: BLE001
        print(f"{url}: {exc!r}"[:300], file=sys.stderr)
    if time.time() - t0 > 2:
        print(f"{url}: {time.time() - t0:.0f} s", file=sys.stderr, flush=True)


def evening(con: sqlite3.Connection, api, days: dict[str, dict]) -> dict[str, dict]:
    """What changes once a day: the diary, the reports, the research pages, futures and options."""
    from . import journal, report
    from .market import next_trading_day
    core: dict = {}
    for ds in sorted(d for d, x in days.items() if x.get("state") == "official"):
        d = date.fromisoformat(ds)
        journal.write(con, d, next_trading_day(d))
        (config.path("reports_dir") / f"{ds}.md").write_text(report.build(con, d))
    con.commit()
    ask(core, "/api/where-money", api.api_where_money)
    ask(core, "/api/journal", api.api_journal)
    for ds in core.get("/api/journal", {}).get("days", []):
        ask(core, f"/api/journal?day={ds}", api.api_journal, ds)
    from . import day_replay
    for ds in day_replay.days_available(con):
        ask(core, f"/api/replay/{ds}", api.replay_view, ds, True)
    ask(core, "/api/report", api.latest_report)
    ask(core, "/api/postmortem", api.postmortem_view)
    ask(core, "/api/lab", api.lab)
    ask(core, "/api/smart", api.smart_view)
    return {"evening": core}


def bets(con: sqlite3.Connection, api) -> dict[str, dict]:
    names, out = options(con), {}
    con.commit()
    ask(out, "/api/fno/desk", api.fno_desk)
    for u in names:
        ask(out, f"/api/fno/chain/{u}", api.fno_chain, u)
    return {"options": out}


def rules(con: sqlite3.Connection, api) -> dict[str, dict]:
    out: dict = {}
    ask(out, "/api/strategies", api.strategies)
    return {"strategies": out}


def pages(con: sqlite3.Connection, shares: dict, mine: list[str]) -> dict[str, dict]:
    """One page for each important stock: its figures, its candle patterns, its company's results."""
    from . import pattern_book, profile
    big = [r[0] for r in con.execute("SELECT symbol FROM daily_bars WHERE date>=(SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT 20)) GROUP BY symbol ORDER BY SUM(turnover) DESC LIMIT ?", (PAGES,))]
    try:
        pattern_book.build(con)
        con.commit()
    except Exception as exc:  # noqa: BLE001
        print("patterns:", repr(exc)[:200], file=sys.stderr)
    book = [{} for _ in range(SHELVES)]
    for s in dict.fromkeys([*mine, *big]):
        at = book[shelf(s)]
        ask(at, f"/api/profile/{s}", profile.build, con, s, online=False)
        ask(at, f"/api/pattern/{s}", pattern_book.lookup, con, s)
    for s, q in shares.get("firms", {}).items():
        if q:
            year = {x[0]: x for x in q}
            grown = lambda x, i: (lambda p: round((x[i] / p[i] - 1) * 100, 1) if p and p[i] and p[i] > 0 and x[i] is not None else None)(year.get(f"{int(x[0][:4]) - 1}{x[0][4:]}"))  # noqa: E731
            book[shelf(s)][f"/api/results/{s}"] = {"symbol": s, "quarters": [{"quarter": x[0], "basis": "", "revenue_cr": x[1], "profit_cr": x[2], "eps": None, "revenue_yoy_pct": grown(x, 1), "profit_yoy_pct": grown(x, 2)} for x in q]}
    return {f"page-{i:02d}": b for i, b in enumerate(book)}


def moment(con: sqlite3.Connection, api, market: dict, day: str | None, mine: list[str]) -> dict:
    """What changes during the day."""
    out: dict = {}
    ask(out, "/api/summary", api.summary)
    if market:
        out["/api/summary"]["updated"] = market["at"]
    ask(out, "/api/guards", api.guards_view)
    for q, b in (("", None), ("?book=intraday", "intraday"), ("?book=swing", "swing")):
        ask(out, "/api/calendar" + q, api.calendar, b)
    for c in out.get("/api/calendar", []):
        ask(out, f"/api/day/{c['d']}", api.day_detail, c["d"])
        ask(out, f"/api/market-day?day={c['d']}", api.market_day_view, c["d"])
        ask(out, f"/api/ideas?day={c['d']}", api.ideas_view, c["d"])
        ask(out, f"/api/book/swing?day={c['d']}", api.book_view, "swing", c["d"])
    for b in ("intraday", "swing"):
        ask(out, f"/api/book/{b}", api.book_view, b)
        ask(out, f"/api/book/{b}?light=true", api.book_view, b, None, True)
    live = con.execute("SELECT COUNT(*) FROM trades WHERE exit_reason='now'").fetchone()[0]
    for q in ("", "?light=true"):
        if f"/api/book/intraday{q}" in out:
            out[f"/api/book/intraday{q}"]["account"]["running"] = live
    extra = json.loads(kv_get(con, "old_result_only") or "[]")                         # an old trade of which only the result is known counts too
    for x in (x["account"] for u, x in out.items() if extra and u.startswith("/api/book/swing") and "account" in x):
        won = round((x["win_pct"] or 0) / 100 * x["trades"]) + sum(v > 0 for v in extra)
        x |= {"equity": round(x["equity"] + sum(extra), 2), "cash_free": round(x["cash_free"] + sum(extra), 2), "net_total": round(x["net_total"] + sum(extra), 2), "trades": x["trades"] + len(extra)}
        x["win_pct"] = round(won / x["trades"] * 100, 1)
    ask(out, "/api/replay-day", api.replay_day_view)
    for c in out.get("/api/calendar?book=intraday", []):
        ask(out, f"/api/book/intraday?day={c['d']}", api.book_view, "intraday", c["d"])
        ask(out, f"/api/replay-day?day={c['d']}", api.replay_day_view, c["d"])
    for url, fn in (("/api/swing-timeline", api.swing_timeline_view), ("/api/predictions", api.predictions), ("/api/trades", api.trades), ("/api/setups", api.setups), ("/api/calls", api.calls), ("/api/news", api.news_view),
                    ("/api/story", api.api_story), ("/api/momentum-book", api.api_momentum_book), ("/api/replay-days", api.replay_days), ("/api/ideas", api.ideas_view)):
        ask(out, url, fn)
    ask(out, "/api/log?limit=60", api.log_tail, 60)
    for p in ("1d", "1w", "1m", "3m"):
        ask(out, f"/api/map?period={p}", api.map_view, p)
    for s in [*mine, "NIFTY 50", "NIFTY BANK"]:
        ask(out, f"/api/chart/{s}?tf=1d", api.chart_view, s, "1d")
    seen = {(r[0], r[1][:10]) for r in con.execute("SELECT symbol, entry_time FROM trades WHERE style='intraday'")}
    for s, ds in sorted(seen):
        ask(out, f"/api/chart/{s}?tf=5m&day={ds}", api.chart_view, s, "5m", 5, ds)
    now = {s: x[0] for s, x in market.get("s", {}).items()}
    held = out.get("/api/momentum-book") or {}
    for book in (held, held.get("calm") or {}):
        gain = 0.0
        for p in book.get("positions", []) if day else []:                                      # the books are closed in the evening; until then at the prices of this moment
            if now.get(p["symbol"]) and p.get("close"):
                gain += p["qty"] * (now[p["symbol"]] - (con.execute("SELECT close FROM daily_bars WHERE symbol=? AND date<? ORDER BY date DESC LIMIT 1", (p["symbol"], day)).fetchone() or [p["close"]])[0])
                p |= {"close": now[p["symbol"]], "value": round(p["qty"] * now[p["symbol"]], 2), "pnl": round(p["qty"] * (now[p["symbol"]] - p["avg_price"]), 2)}
        if book.get("nav") and day and book["nav"][-1]["date"] < day:
            last = book["nav"][-1]
            book["nav"].append(last | {"date": day, "nav": round(last["nav"] + gain, 2), "invested": round((last["invested"] or 0) + gain, 2)})
    preds = [p for p in out.get("/api/predictions", []) if p.get("session_date") == day]
    out["/api/live"] = {"time": market["at"][11:] + ":00", "market_open": bool(market.get("open")), "runner": {"runner": "online server", "heartbeat": market["at"][11:], "age_min": 0, "alive": True},
                        "indices": [{"name": INDEX[n].upper(), "ltp": p, "chg_pct": m} for n, p, m, *_ in market.get("index", []) if n in INDEX],
                        "signals": [p | {"ltp": now.get(p["symbol"]), "open_today": None, "move_pct": None, "hit": None, "replay": None} for p in preds]}
    return out


def small(con: sqlite3.Connection, symbols: list[str]) -> dict:
    """The one-minute prices of our stocks: the page makes 5 and 15 minutes of them."""
    out = {}
    for s in symbols:
        rows = con.execute("SELECT ts, open, high, low, close, volume FROM intraday_bars WHERE symbol=? AND ts>=(SELECT MAX(ts) FROM intraday_bars WHERE symbol=?)-86400*14 ORDER BY ts", (s, s)).fetchall()
        if rows:
            out[s] = [list(r) for r in rows if 33300 <= r[0] % 86400 < 55800]
    return out


PARTS = ["now", "evening", "options", "strategies", "pages"]                          # each in an own process with an own copy: they run side by side


def main(folder: Path, part: str) -> None:
    """Inside the own process. TRADELAB_ROOT is a folder of its own with a copy of the database."""
    os.environ["TZ"] = "Asia/Kolkata"
    time.tzset()
    given, t0 = json.loads((folder / "given.json").read_text()), time.time()
    records, market, shares = given["records"], given["market"], given["stocks"]
    days, old = {r["day"]: r for r in records if r["k"] == "day"}, [r for r in records if r["k"] == "old"]
    from . import api, momentum_book, postmortem
    from .db import session
    with session() as con:
        momentum_book._ensure(con)
        con.execute("DELETE FROM log WHERE kind='cloud' OR message LIKE '%file for % failed%' OR message LIKE '%not published%'")      # NSE's files come late every evening: no problem worth a line
        older(con, records, given.get("books"))
        sectors(con, shares)
        calls(con, days)
        running(con, {d: x for d, x in days.items() if x.get("state") == "official"}, old)              # finished days that this database never booked
        postmortem.run(con)
        con.commit()
        mine = list(dict.fromkeys([r[0] for r in con.execute("SELECT symbol FROM mom_positions UNION SELECT symbol FROM trades")] + [t["s"] for d in days.values() for t in (d.get("plan") or {}).get("trades", [])]))
        if part == "now":
            day = running(con, days, old)
            if day and market.get("at", "")[:10] == day:
                minutes(con, day, [*mine, "NIFTY 50", "NIFTY BANK"], given.get("bars"))
                prices(con, market)
            if market:
                news(con, market, days)
            con.commit()
            out = {"now": moment(con, api, market, day, mine), "minutes": small(con, [*mine, "NIFTY 50", "NIFTY BANK"])}
        else:
            out = evening(con, api, days) if part == "evening" else bets(con, api) if part == "options" else rules(con, api) if part == "strategies" else pages(con, shares, mine)
    for name, x in out.items():
        (folder / "out" / f"{name}.json").write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=str))
    print(f"{part}: {time.time() - t0:.0f} s", file=sys.stderr)


def _part(given: str, part: str) -> tuple[dict[str, bytes], str]:
    with tempfile.TemporaryDirectory() as t:
        folder = Path(t)
        for x in ("data", "out", "config"):
            (folder / x).mkdir()
        shutil.copy(config.ROOT / "config" / "settings.toml", folder / "config")
        (folder / "given.json").write_text(given)
        home, cache = config.path("db"), config.path("cache_dir")
        a, b = sqlite3.connect(f"file:{home}?mode=ro", uri=True), sqlite3.connect(folder / home.relative_to(config.ROOT))
        a.backup(b)
        a.close()
        b.close()
        there = folder / cache.relative_to(config.ROOT)
        there.parent.mkdir(parents=True, exist_ok=True)
        cache.mkdir(parents=True, exist_ok=True)
        there.symlink_to(cache, target_is_directory=True)
        try:
            got = subprocess.run([sys.executable, "-W", "ignore", "-m", "tradelab.screens", str(folder), part], capture_output=True, text=True, timeout=400,
                                 env={**os.environ, "TRADELAB_ROOT": str(folder), "PYTHONPATH": str(Path(__file__).resolve().parent.parent)})
            said = got.stderr
        except subprocess.TimeoutExpired as exc:
            said = f"{part}: too slow {exc!r}"[:200]
        return {f.stem: f.read_bytes() for f in sorted((folder / "out").glob("*.json"))}, said


def answers(records: list[dict], market: dict, shares: dict, books: dict | None = None, everything: bool = False, bars: dict | None = None) -> tuple[dict[str, bytes], str]:
    """({file name: json}, what went wrong or was slow). The real database is only read. A part that fails is left out: the website keeps its older file."""
    given = json.dumps({"records": records, "market": market, "stocks": shares, "books": books, "bars": bars}, default=str)
    files, said = {}, ""
    with ThreadPoolExecutor(3) as pool:
        for f, s in pool.map(lambda p: _part(given, p), PARTS if everything else PARTS[:1]):
            files |= f
            said += s
    return files, said


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
