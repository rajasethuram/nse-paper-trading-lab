"""Break the system on purpose: past years replayed day by day through the REAL momentum code, with things going wrong.

  python -m tradelab simulate            every year and every break on a computer with several years of prices

Each run copies real NSE prices for one stretch into a throwaway database, then calls momentum_book.run() once per past
session, exactly as the evening job does. A "break" changes the prices, the machine or the market. After every session the
book is checked: money adds up, no negative cash or shares, no order filled twice.
System breaks are compared with the clean run of the same year; market breaks show how much would have been lost.
Nothing here touches the lab's own database, and nothing is tuned here: these are tests, not a search for a better rule.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import date

from . import charges, momentum_book as mb
from .db import SCHEMA

SESSIONS = 122                          # six months, like the live test
SYSTEM = ("phone misses 1 evening in 5", "phone dead for 10 days", "evening job runs twice", "wrong price printed for a day",
          "split announced 2 days late", "phone dead on split days", "restart in the middle of saving")
MARKET = ("covid crash", "crash and fast rebound", "three limit-down days", "a holding stops trading", "costs three times higher")
FUNDS = ("GOLDBEES", "LIQUIDCASE", "LIQUIDBEES")      # before 2024 the older overnight fund stands in (its price never moves: no interest)
MAX_WRONG = 0.03                        # a system break may change the result by 3 points of the book at most


def load(src: str, start: str, sessions: int = SESSIONS) -> tuple[sqlite3.Connection, list[str], list[str]]:
    """A private in-memory market: 285 sessions of warm-up, then `sessions` sessions to trade."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.execute("ATTACH ? AS s", (src,))
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM s.index_bars WHERE name='Nifty 50' ORDER BY date")]
    i = next(k for k, d in enumerate(days) if d >= start)
    i = max(i, 285)
    a, b = days[i - 285], days[min(i + sessions - 1, len(days) - 1)]
    con.execute("CREATE TEMP TABLE keep AS SELECT symbol FROM s.daily_bars WHERE date>=? AND date<=? GROUP BY symbol "
                "ORDER BY SUM(turnover) DESC LIMIT 600", (a, b))
    con.execute("INSERT INTO keep SELECT DISTINCT symbol FROM s.daily_bars WHERE date>=? AND date<=? AND symbol IN (?,?,?) AND symbol NOT IN (SELECT symbol FROM keep)", (a, b, *FUNDS))
    con.execute("INSERT INTO daily_bars SELECT * FROM s.daily_bars WHERE date>=? AND date<=? AND symbol IN (SELECT symbol FROM keep)", (a, b))
    con.execute("INSERT INTO index_bars SELECT * FROM s.index_bars WHERE name='Nifty 50' AND date>=? AND date<=?", (a, b))
    con.execute("INSERT INTO corp_actions SELECT * FROM s.corp_actions WHERE ex_date>=? AND ex_date<=?", (a, b))
    con.commit()
    con.execute("DETACH s")
    mb._ensure(con)
    con.commit()
    return con, days[i:i + sessions], days


def covid(src: str) -> list[float]:
    """Nifty's own daily moves from 20 Feb to 23 Mar 2020."""
    con = sqlite3.connect(src)
    c = [r[0] for r in con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date BETWEEN '2020-02-19' AND '2020-03-23' ORDER BY date")]
    con.close()
    return [y / x - 1 for x, y in zip(c, c[1:])]


def shock(con: sqlite3.Connection, days: list[str], moves: list[float], beta: float = 1.2) -> None:
    """Every stock moves by an extra beta x move on each given day; later prices stay on the new level. Gold and overnight funds do not."""
    level, other = 1.0, f" AND symbol NOT IN ({','.join('?' * len(FUNDS))})"
    for d, m in zip(days, moves):
        old, level = level, level * (1 + beta * m)
        con.execute("UPDATE daily_bars SET open=open*?, high=high*?, low=low*?, close=close*?, prev_close=prev_close*? WHERE date=?" + other,
                    ((old + level) / 2, max(old, level), min(old, level), level, old, d, *FUNDS))
        con.execute("UPDATE index_bars SET close=close*? WHERE date=?", (level, d))
    for t, cols, but in (("daily_bars", ("open", "high", "low", "close", "prev_close"), other), ("index_bars", ("close",), "")):
        con.execute(f"UPDATE {t} SET " + ", ".join(f"{c}={c}*{level}" for c in cols) + " WHERE date>?" + but, (days[len(moves) - 1], *(FUNDS if but else ())))


def check(con: sqlite3.Connection, d: str) -> list[str]:
    bad = []
    for h, cash in mb._cash(con).items():
        inv, nav = mb._nav(con, h, d, cash)
        if cash < -1:
            bad.append(f"{d}: half {h} cash is negative ({cash:.0f})")
        saved = con.execute("SELECT nav FROM mom_nav WHERE date=? AND half=?", (d, h)).fetchone()
        if saved and abs(saved[0] - nav) > 1:
            bad.append(f"{d}: half {h} money does not add up ({saved[0]:.0f} against {nav:.0f})")
        n = con.execute("SELECT COUNT(*) FROM mom_positions WHERE half=?", (h,)).fetchone()[0]
        if n > mb.cfg()["top"] * 1.6:
            bad.append(f"{d}: half {h} holds {n} stocks")
    if con.execute("SELECT 1 FROM mom_positions WHERE qty<=0").fetchone():
        bad.append(f"{d}: zero or negative shares")
    if con.execute("SELECT 1 FROM mom_orders WHERE side='BUY' AND status='filled' GROUP BY half, symbol, fill_date HAVING COUNT(*)>1").fetchone():
        bad.append(f"{d}: bought twice")
    return bad


_MARKETS: dict = {}


def _fresh(src: str, start: str, sessions: int) -> tuple[sqlite3.Connection, list[str]]:
    """A clean copy of one stretch (the prices are read from disk once per worker)."""
    k = (src, start, sessions)
    if k not in _MARKETS:
        _MARKETS.clear()
        _MARKETS[k] = load(src, start, sessions)
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    _MARKETS[k][0].backup(con)
    return con, _MARKETS[k][1]


def replay(src: str, start: str, how: str = "clean", seed: int = 1, sessions: int = SESSIONS, settings: dict | None = None) -> dict:
    rng = random.Random(seed)
    con, days = _fresh(src, start, sessions)
    n = len(days)
    skip: set = set()
    if how == "phone misses 1 evening in 5":
        skip = {k for k in range(2, n - 1) if rng.random() < 0.2}
    elif how == "phone dead for 10 days":
        k = rng.randrange(15, max(16, n - 30))
        skip = set(range(k, k + 10))
    elif how == "covid crash":
        shock(con, days[30:], covid(src))
    elif how == "crash and fast rebound":
        shock(con, days[30:], [-0.05] * 4 + [0.045] * 4)
    elif how == "three limit-down days":
        shock(con, days[30:], [-0.10, -0.10, -0.10], beta=1.0)
    real_slip, real_cfg, real_close = charges.slippage_pct, mb.cfg, mb.BUY_AT_CLOSE
    idle = {} if con.execute("SELECT 1 FROM daily_bars WHERE symbol=? AND date<=?", (real_cfg().get("idle"), days[0])).fetchone() else {"idle": FUNDS[2]}
    mb.cfg, mb.BUY_AT_CLOSE = lambda: real_cfg() | {"rule_from": "", "funds_from": ""} | (idle if real_cfg().get("idle") else {}) | (settings or {}), ""      # past years are played with today's rule
    if how == "costs three times higher":
        charges.slippage_pct = lambda product: real_slip(product) * 3
    problems, navs, hit, late = [], [], 0, []
    split_navs: dict = {"main": [], "calm": []}
    start_money = sum(mb._cash(con).values())
    try:
        for k, d in enumerate(days):
            held = [r[0] for r in con.execute("SELECT DISTINCT symbol FROM mom_positions ORDER BY symbol")]
            marks = ",".join("?" * len(held))
            splits = con.execute(f"SELECT symbol, factor FROM corp_actions WHERE ex_date=? AND symbol IN ({marks})", (d, *held)).fetchall()
            real = [s for s in splits if s["factor"] and 0 < s["factor"] < 1]
            if how == "phone dead on split days" and real:
                skip.add(k)
                hit += 1
            if how == "split announced 2 days late" and real:
                hit += 1
                con.executemany("DELETE FROM corp_actions WHERE symbol=? AND ex_date=?", [(s["symbol"], d) for s in real])
                late.append((k + 2, d, [(s["symbol"], d, s["factor"]) for s in real]))
            for due, _, rows in late:
                if due == k:
                    con.executemany("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor) VALUES (?,?,?)", rows)
            if how == "wrong price printed for a day" and held and k in (20, 45, 70, 95):
                hit += 1
                f = 0.1 if k in (20, 70) else 10
                con.execute("UPDATE daily_bars SET close=close*?, low=low*? WHERE symbol=? AND date=?", (f, min(f, 1), rng.choice(held), d))
            if how == "a holding stops trading" and held and k == 30:
                hit += 1
                con.execute("DELETE FROM daily_bars WHERE symbol=? AND date>=?", (rng.choice(held), d))
            if k in skip:
                continue
            if how == "restart in the middle of saving" and k % 7 == 3:       # the job dies before its commit, then runs again
                con.commit()
                mb.run(con, date.fromisoformat(d))
                con.rollback()
            mb.run(con, date.fromisoformat(d))
            if how == "evening job runs twice":
                mb.run(con, date.fromisoformat(d))
            con.commit()
            problems += check(con, d)
            each = {h: mb._nav(con, h, d, c)[1] for h, c in mb._cash(con).items()}
            navs.append(sum(each.values()))
            split_navs["main"].append(sum(v for h, v in each.items() if h < mb.CALM))
            split_navs["calm"].append(sum(v for h, v in each.items() if h >= mb.CALM))
    finally:
        charges.slippage_pct, mb.cfg, mb.BUY_AT_CLOSE = real_slip, real_cfg, real_close
    c = mb.cfg()

    def result(series: list[float], money: float) -> tuple[float, float]:
        peak, fall = money, 0.0
        for v in series:
            peak = max(peak, v)
            fall = min(fall, v / peak - 1)
        return round((series[-1] / money - 1) * 100, 2), round(fall * 100, 1)
    pct, fall = result(navs, start_money)
    books = {"main": result(split_navs["main"], c["capital"])}
    if c.get("calm_capital"):
        books["calm"] = result(split_navs["calm"], c["calm_capital"])
    nif = [r[0] for r in con.execute("SELECT close FROM index_bars WHERE date>=? AND date<=? ORDER BY date", (days[0], days[-1]))]
    out = {"start": days[0], "how": how, "pct": pct, "fall": fall, "books": books,
           "nifty": round((nif[-1] / nif[0] - 1) * 100, 1), "hit": hit, "problems": problems[:5], "n_problems": len(problems),
           "stops": con.execute("SELECT COUNT(*) FROM mom_orders WHERE note LIKE 'stop-loss%'").fetchone()[0]}
    con.close()
    return out


def _job(a: tuple) -> dict:
    os.environ["TRADELAB_OFFLINE"] = "1"
    return replay(*a)


def run_all(src: str, starts: list[str], breaks: tuple = SYSTEM + MARKET, workers: int = 4) -> list[dict]:
    from multiprocessing import Pool
    jobs = [(src, s, h) for s in starts for h in ("clean", *breaks)]
    with Pool(workers) as p:
        rows = p.map(_job, jobs, chunksize=(1 + len(breaks) + 1) // 2)
    clean = {r["start"]: r for r in rows if r["how"] == "clean"}
    for r in rows:
        r["vs_clean"] = round(r["pct"] - clean[r["start"]]["pct"], 2)
        r["ok"] = not r["n_problems"] and (r["how"] not in SYSTEM or abs(r["vs_clean"]) <= MAX_WRONG * 100)
    return rows


def starts(src: str, every: int = 137) -> list[str]:
    con = sqlite3.connect(src)
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM index_bars WHERE name='Nifty 50' ORDER BY date")]
    con.close()
    return days[285:len(days) - SESSIONS + 1:every]


def summary(rows: list[dict]) -> dict:
    """What the website shows: one line per break."""
    med = lambda v: round(sorted(v)[len(v) // 2], 1)  # noqa: E731
    out = {"stretches": len({r["start"] for r in rows}), "from": min(r["start"] for r in rows), "system": [], "market": []}
    for how in ("clean", *SYSTEM, *MARKET):
        g = [r for r in rows if r["how"] == how]
        if not g:
            continue
        if how in SYSTEM:
            out["system"].append({"name": how, "ok": sum(r["ok"] for r in g), "of": len(g), "worst_gap": max((abs(r["vs_clean"]) for r in g)),
                                  "money_errors": sum(r["n_problems"] for r in g)})
        else:
            line = {"name": "nothing broken" if how == "clean" else how, "money_errors": sum(r["n_problems"] for r in g)}
            for b in ("main", "calm"):
                line[b] = {"middle": med([r["books"][b][0] for r in g]), "worst": min(r["books"][b][0] for r in g),
                           "fall": min(r["books"][b][1] for r in g)}
            out["market"].append(line)
    return out


def main(src: str | None = None) -> dict:
    from pathlib import Path

    from .config import path
    src = src or str(path("db"))
    os.environ["TRADELAB_OFFLINE"] = "1"
    s = summary(run_all(src, starts(src)))
    f = Path(__file__).resolve().parent.parent / "research" / "break_tests.json"
    f.write_text(json.dumps(s, indent=1))
    print(json.dumps(s, indent=1))
    return s
