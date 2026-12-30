"""The 6-month test: 28 December 2026 to 30 June 2027. Which method has earned the right to a little real money?

The rules were written on 27 December 2026, before the first trade, and must not be loosened during the test.
From 30 December (day 3) the day trades come from the brain with two learners, and stocks that brokers do not let us sell short are left out; the rules
stayed the same. After that the brain only changes at the quarterly training. From the same day the swing book buys new stocks at the close, not at the
open, and from that evening on it chooses them by their own strength, with two brakes (tradelab/own_strength.py). The pass and fail rules did not change.
Everything is after charges and read from this device's own records. Each result is also shown per Rs 1 lakh, so books
of different sizes compare. The lab never places a real order: "ready" only means the owner may decide to start small.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from .config import settings
from .market import is_trading_day, now

START, END = date(2026, 12, 28), date(2027, 6, 30)
FIRST_REAL_MONEY = 25_000
FNO = ("108 ways tested on Nifty since 2020: 100 option trades on real option prices and 8 futures trend rules. None passed. The best "
       "option trade was no better than chance, and the futures rules lost money or earned less than simply holding Nifty. No F&O "
       "trades until a method passes.")
# research/momentum_calm_2026-12-28.md and research/swing_own_strength_2026-12-30.md: every 6-month stretch (they overlap, so this is a rough guide)
PAST = {"day": "In 20,000 made-up 6-month periods built from the past test: 95 of 100 made a profit, but only about half passed the profit, "
               "months and fall rules. If the method were pure luck, 1 of 100 would pass.",
        "main": "Of 100 past 6-month stretches since 2007: 68 made a profit, 67 beat Nifty, 54 passed all three rules. Since 2021: 79, 73 and 69.",
        "calm": "Of 100 past 6-month stretches: 75 made a profit and none fell more than 25%. Chosen after seeing these numbers, "
                "so expect less."}


def _sessions(a: date, b: date) -> int:
    return sum(is_trading_day(date.fromordinal(x)) for x in range(a.toordinal(), b.toordinal() + 1))


def _curve(capital: float, points: list[tuple[str, float]]) -> dict:
    """points = (day, money at that day's end), oldest first."""
    peak, fall, months, prev = capital, 0.0, {}, capital
    for d, v in points:
        peak = max(peak, v)
        fall = min(fall, v / peak - 1)
        months[d[:7]] = v
    out = []
    for m, v in months.items():
        out.append({"month": m, "net": round(v - prev), "pct": round((v / prev - 1) * 100, 2)})
        prev = v
    last = points[-1][1] if points else capital
    pct = (last / capital - 1) * 100
    return {"net": round(last - capital), "pct": round(pct, 2), "per_lakh": round(pct * 1000), "fall_pct": round(fall * 100, 1),
            "months": out, "green_months": sum(m["net"] > 0 for m in out)}


def _booked(capital: float, closed: list[dict]) -> list[tuple[str, float]]:
    days: dict = {}
    for t in closed:
        days[t["exit_time"][:10]] = days.get(t["exit_time"][:10], 0) + (t["net_pnl"] or 0)
    v, out = capital, []
    for d in sorted(days):
        v += days[d]
        out.append((d, v))
    return out


def _nifty(con: sqlite3.Connection) -> dict:
    rows = [(r[0], r[1]) for r in con.execute("SELECT date, close FROM index_bars WHERE name='Nifty 50' AND date>=? AND date<=? "
                                              "ORDER BY date", (START.isoformat(), END.isoformat()))]
    base = con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date<? ORDER BY date DESC LIMIT 1",
                       (START.isoformat(),)).fetchone()
    if not rows or not base:
        return _curve(100_000, [])
    return _curve(100_000, [(d, 100_000 * c / base[0]) for d, c in rows])


def _rule(text: str, now_is: str, ok: bool | None) -> dict:
    return {"rule": text, "now": now_is, "ok": ok}


def build(con: sqlite3.Connection, trades: list[dict]) -> dict:
    a = settings()["account"]
    today = now().date()
    done = _sessions(START, min(today, END)) if today >= START else 0
    over = today > END
    s, e = START.isoformat(), END.isoformat()
    closed = [t for t in trades if not t["open"] and s <= (t["exit_time"] or "")[:10] <= e]
    # a position opened before the test belongs to the old record, not to this test
    day = [t for t in closed if t["book"] == "day" and t["entry_time"][:10] >= s]
    swing = [t for t in closed if t["book"] == "swing" and t["entry_time"][:10] >= s]
    held = [t for t in trades if t["open"] and t["book"] == "swing" and t["entry_time"][:10] >= s]
    nifty = _nifty(con)

    d = _curve(a["intraday_capital"], _booked(a["intraday_capital"], day))
    slip = [(x["ours"] / x["09:16"] - 1) * 100 for r in con.execute("SELECT v FROM kv WHERE k LIKE 'brain_fills:%'")
            for x in json.loads(r[0]) if x.get("09:16")]
    worse = round(sum(slip) / len(slip), 3) if slip else None

    pts = _booked(a["swing_capital"], swing)
    if held:                                        # open positions count at the last close
        pts.append((today.isoformat(), (pts[-1][1] if pts else a["swing_capital"]) + sum(t["paper_pnl"] or 0 for t in held)))
    w = _curve(a["swing_capital"], pts)

    from . import momentum_book
    cap = momentum_book.cfg()["capital"]
    calm_cap = momentum_book.cfg().get("calm_capital", 0)

    def nav(book: str, capital: float) -> dict:
        return _curve(capital, [(r[0], r[1]) for r in con.execute(
            f"SELECT date, SUM(nav) FROM mom_nav WHERE date>=? AND date<=? AND {momentum_book.BOOKS[book]} GROUP BY date ORDER BY date",
            (s, e))])
    m = nav("main", cap)
    if momentum_book.at_work(0, today.isoformat()) < 1:                          # judged on the money at work, without the interest of the money that waits
        w_ = _curve(cap, [(d_, cap * v) for d_, v in momentum_book.working(con) if s <= d_ <= e])
        m |= {k: w_[k] for k in ("pct", "fall_pct")}

    def later(ok: bool, started: bool) -> bool | None:
        """Results can still turn, so nothing is called passed or failed before there is something to judge."""
        return ok if started else None

    beat = lambda c: _rule("Beats Nifty over the same days", f"{c['pct']:+.1f}% against {nifty['pct']:+.1f}%",  # noqa: E731
                           later(c["pct"] > nifty["pct"], bool(c["months"]) and bool(nifty["months"])))
    profit = lambda c: _rule("In profit after charges", f"{'−' if c['net'] < 0 else ''}₹{abs(c['net']):,}", later(c["net"] > 0, bool(c["months"])))  # noqa: E731

    def fall(c: dict, limit: int) -> dict:
        return _rule(f"Never falls more than {limit}% from its best", f"{c['fall_pct']:.1f}%", later(c["fall_pct"] > -limit, bool(c["months"])))

    def count(rows: list, need: int) -> dict:
        return _rule(f"At least {need} finished trades", str(len(rows)), True if len(rows) >= need else (False if over else None))

    books = [
        {"name": "Day trades (brain)", "capital": a["intraday_capital"], **d, "trades": len(day),
         "won": sum((t["net_pnl"] or 0) > 0 for t in day), "rules": [
             profit(d), _rule("At least 4 months in profit", str(d["green_months"]), True if d["green_months"] >= 4 else (False if over else None)),
             fall(d, 10), count(day, 400),
             _rule("One minute after the open, prices are not more than 0.1% worse than ours",
                   "no trades yet" if worse is None else f"{worse:+.2f}%", later(worse is not None and worse <= 0.1, len(slip) >= 20))],
         "past": PAST["day"]},
        {"name": "Swing book", "capital": cap, **m, "trades": len([t for t in closed if t["book"] == "momentum"]),
         "won": sum((t["net_pnl"] or 0) > 0 for t in closed if t["book"] == "momentum"), "rules": [profit(m), beat(m), fall(m, 25)],
         "past": PAST["main"]},
        {"name": "Old swing trades", "capital": a["swing_capital"], **w, "trades": len(swing),
         "won": sum((t["net_pnl"] or 0) > 0 for t in swing), "rules": [profit(w), beat(w), fall(w, 10), count(swing, 100)]}]
    if calm_cap:
        k = nav("calm", calm_cap)
        mine = [t for t in closed if t["book"] == "calm"]
        books.insert(2, {"name": "Swing, calm trial", "capital": calm_cap, **k, "trades": len(mine),
                         "won": sum((t["net_pnl"] or 0) > 0 for t in mine), "past": PAST["calm"], "rules": [
                             profit(k), beat(k), fall(k, 25),
                             _rule("Falls less than the main swing book", f"{k['fall_pct']:.1f}% against {m['fall_pct']:.1f}%",
                                   later(k["fall_pct"] >= m["fall_pct"], bool(k["months"])))]})
    for b in books:
        ok = [r["ok"] for r in b["rules"]]
        broken = any(r["ok"] is False and r["rule"].startswith("Never falls") for r in b["rules"])
        b["verdict"] = ("ready" if all(ok) else "not ready") if over else \
            "failed" if broken else "waiting" if not b["months"] else "on track" if False not in ok else "behind"
    return {"start": s, "end": e, "day": done, "days": _sessions(START, END), "over": over, "nifty": nifty, "books": books,
            "total_net": sum(b["net"] for b in books), "fno": FNO, "first_real_money": FIRST_REAL_MONEY}
