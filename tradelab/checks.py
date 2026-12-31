"""Are all repairs still in place? Asked every evening of the real books, not of examples.

Each check is one plain question with what was really seen. ok = True, False, or None while there is nothing to look at yet.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from . import charges, cloud_day, day_brain, momentum_book
from .db import kv_get

OLD_RULES_END = "2026-12-14"             # the last day on which one of the older swing rules bought something
BROKER_RULE = "2026-12-30"               # from this day on only stocks that brokers let us sell short
ALL_FACTS = "prices, futures and options, delivery and news"


def _rs(x: float) -> str:
    return f"₹{x:,.0f}"


def _names(rows: list[str], most: int = 3) -> str:
    return ", ".join(rows[:most]) + (f" and {len(rows) - most} more" if len(rows) > most else "")


def tests(now: dict) -> dict:
    """The result of the automatic tests, written down each time the program is changed."""
    t = now.get("tests") or {}
    return {"what": "Do all automatic tests pass?", "ok": t["failed"] == 0 if t else None, "seen": f"{t['passed']} passed, {t['failed']} failed" if t else "Not yet written down"}


def run(con: sqlite3.Connection, data: dict, d: str) -> list[dict]:
    """data: the website's records (website.load), d: the newest day that is booked."""
    out: list[dict] = []
    c, day = momentum_book.cfg(), data["days"].get(d) or {}
    plan = day.get("plan") or {}

    def say(what: str, ok: bool | None, seen: str) -> None:
        out.append({"what": what, "ok": ok, "seen": seen})

    trades = con.execute("SELECT * FROM trades WHERE setup=? AND session_date=?", (day_brain.SETUP, d)).fetchall()
    buys = con.execute("SELECT o.*, (SELECT MAX(nav) FROM mom_nav n WHERE n.half=o.half) top FROM mom_orders o WHERE side='BUY' AND status='filled'").fetchall()

    # size: one oversized stock lost twice what it should have
    funds = momentum_book.funds()
    buys = [o for o in buys if o["symbol"] not in funds]
    big = max((o["qty"] * o["fill_price"] for o in buys if o["half"] < momentum_book.CALM), default=0)
    each = max((t["qty"] * t["entry_price"] for t in trades), default=0)
    ok = all(o["qty"] * o["fill_price"] <= o["target_value"] * 1.001 and o["target_value"] <= o["top"] * momentum_book.in_stocks(o["half"], o["decided_on"]) / c["top"] * 1.02 or o["half"] >= momentum_book.CALM for o in buys)
    say("Is every trade as small as planned?", ok and each <= 100_000 / day_brain.NAMES * 1.001, f"The largest swing buy was {_rs(big)}, the largest day trade {_rs(each)}")

    # the money: cash and stocks against what was won and lost
    gaps = []
    for b in ("main", "calm"):
        v = momentum_book.view(con, b, d)
        if v["nav"]:
            gaps.append(abs(v["nav"][-1]["nav"] - v["capital"] - v["realised"] - sum(p["pnl"] for p in v["positions"])))
    say("Does the money add up?", max(gaps) < 5 if gaps else None, f"Cash and stocks against all gains and losses: {_rs(max(gaps, default=0))} difference")
    off = [x["s"] for x in day.get("loss", []) if abs(sum(x["p"]) - x["net"]) > 4]
    say("Is every result explained to the rupee?", not off if day.get("loss") else None, f"{len(day.get('loss', [])) - len(off)} of {len(day.get('loss', []))} results" + (f", not {_names(off)}" if off else ""))
    twice = con.execute("SELECT COUNT(*) FROM (SELECT 1 FROM trades GROUP BY symbol, setup, session_date HAVING COUNT(*)>1)").fetchone()[0]
    say("Is no trade counted twice?", twice == 0, f"{twice} found twice")

    # day trades
    slip, right = 1 - charges.slippage_pct("equity_intraday") / 100, 0
    for t in trades:
        b = con.execute("SELECT open FROM daily_bars WHERE symbol=? AND date=? AND series='EQ'", (t["symbol"], d)).fetchone()
        right += bool(b and b[0] and abs(t["entry_price"] / (b[0] * slip) - 1) < .002)
    say("Are the day trades sold at NSE's own opening price?", right == len(trades) if trades else None, f"{right} of {len(trades)}")
    seen = sum(x.get("p0916") is not None for x in day.get("trades", []))
    say("Was every day trade followed minute by minute?", seen == len(day["trades"]) if day.get("trades") else None, f"{seen} of {len(day.get('trades', []))}, with a stop-loss 3% away")
    names, x = [t["symbol"] for t in trades], date.fromisoformat(d)
    if d >= BROKER_RULE and names:
        no, fut = day_brain.refused(con, x), day_brain.futures_stocks(con, x)
        bad, lockable = [s for s in names if s in no], [s for s in names if s not in fut]
        say("Would a broker accept every day trade?", not bad and len(lockable) <= day_brain.LOCKABLE,
            (f"Not {_names(bad)}" if bad else "None is on NSE's watch lists") + f"; {len(lockable)} of {len(names)} without futures, at most {day_brain.LOCKABLE} allowed")
    else:
        say("Would a broker accept every day trade?", None, "This rule starts on 30 December")
    say("Did the brain use everything it learned?", plan["brain"] == ALL_FACTS and not plan.get("missing") if plan.get("brain") else None,
        "Prices, futures, options, delivery and company news" if plan.get("brain") == ALL_FACTS else plan.get("brain") or "The new brain starts on 30 December")
    say("Was the plan written before the open?", plan.get("in_time"), f"At {plan['at']}" if plan.get("at") else "The time is kept from 30 December on")

    # swing
    state, first = momentum_book._state(con), c.get("rule_from", "")
    own = [k for k, v in json.loads(kv_get(con, "mom_decided") or "{}").items()
           if k[:10] >= first and int(k[11:]) < momentum_book.CALM and "top" in v and all("own_pct" in p for p in v["top"])]
    plain = [k for k in json.loads(kv_get(con, "mom_last_decision") or "{}").items() if int(k[0]) < momentum_book.CALM and k[1] >= first]
    say("Does the new swing rule choose the stocks?", len(own) > 0 if plain else None, f"Own strength chose the list on {max(own)[:10]}" if own else "It decides for the first time on the evening of 30 December")
    say("Are the two brakes working?", all(0 < b["share"] <= 1 for b in state.values()) if state else None,
        "; ".join(f"{b['share'] * 100:.0f}% may be in stocks (they swing {b['swing_pct']:.0f}% a year, Nifty is {'below' if b['weak'] else 'above'} its 200-day average)" for b in list(state.values())[:1])
        or "They start with the new rule")
    done = con.execute("SELECT o.symbol, o.side, o.fill_price, b.open, b.close FROM mom_orders o JOIN daily_bars b ON b.symbol=o.symbol AND b.date=o.fill_date AND b.series='EQ' "
                       "WHERE o.status='filled' AND o.fill_date>=?", (momentum_book.BUY_AT_CLOSE,)).fetchall()

    def due(o) -> float:
        s = charges.slippage_pct(momentum_book.product(o["symbol"])) / 100
        return o["close"] * (1 + s) if o["side"] == "BUY" else (o["close"] if o["symbol"] in funds else o["open"]) * (1 - s)
    good = sum(abs(o["fill_price"] / due(o) - 1) < 5e-4 for o in done)
    late = con.execute("SELECT o.symbol, b.high > b.low AND b.open > 0 traded FROM mom_orders o JOIN daily_bars b ON b.symbol=o.symbol AND b.date=? AND b.series='EQ' "
                       "WHERE o.status='pending' AND o.side='SELL' AND o.decided_on<?", (d, d)).fetchall()                  # a sale that did not happen today
    missed, stuck = sorted({o["symbol"] for o in late if o["traded"]}), sorted({o["symbol"] for o in late if not o["traded"]})
    say("Swing: bought at the close, sold at the open?", good == len(done) and not missed if done or late else None,
        (f"{good} of {len(done)} orders" if done or late else "The first such orders are for 31 December")
        + (f"; not sold although it was traded: {_names(missed)}" if missed else "") + (f"; {_names(stuck)} could not be sold, there were no buyers all day" if stuck else ""))
    v = momentum_book.view(con, "main", d)
    if v["nav"] and any(p["fund"] for p in v["positions"]):
        nav, part = v["nav"][-1]["nav"], {k: sum(p["value"] for p in v["positions"] if p["fund"] == k) for k in ("gold", "overnight")}
        cash = v["nav"][-1]["cash"]
        before = con.execute("SELECT MAX(date) FROM mom_nav WHERE date<?", (d,)).fetchone()[0]            # what we hold now was decided the evening before
        work = momentum_book.at_work(0, before) if before else 1.0
        say("Is a quarter in gold, and does no money lie idle?", abs(part["gold"] / nav / work - c["gold_part"]) < c["gold_band"] + .03 and cash / nav < .05,
            f"{part['gold'] / nav / work * 100:.0f}% {'of the money at risk ' if work < 1 else ''}in the gold fund, {part['overnight'] / nav * 100:.0f}% in the overnight fund, {cash / nav * 100:.1f}% cash")
    else:
        say("Is a quarter in gold, and does no money lie idle?", None, "The two funds are bought for the first time on 31 December")
    lost = [p[0] for p in con.execute("SELECT DISTINCT symbol FROM mom_positions") if not momentum_book._bar(con, p[0], d)]
    say("Does every stock we hold have a price?", not lost, f"No price for {_names(lost)}" if lost else "Yes, splits, demergers and new company names included")
    new = con.execute("SELECT COUNT(*) FROM trades WHERE style='swing' AND session_date>?", (OLD_RULES_END,)).fetchone()[0]
    left = [r["s"] for r in data["old"] if r["state"] == "open"]
    say("Are the old swing rules off?", new == 0, "No new trade since 14 December" + (f", still to be sold: {_names(left)}" if left else ", all old trades are closed"))

    # the work itself
    want = [x.isoformat() for x in cloud_day.sessions(x)]
    have = [w for w in want if (data["days"].get(w) or {}).get("state") == "official"]
    say("Is every trading day booked?", have == want, f"{len(have)} of {len(want)} days")
    return out + [tests(data["now"])]
