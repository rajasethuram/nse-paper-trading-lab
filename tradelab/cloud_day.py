"""The paper day without a phone or laptop: everything is worked out again from NSE's own prices, after the close.

  python -m tradelab cloud-picks                                        (before the open: today's day trades and calls, with reasons)
  python -m tradelab cloud-day --old swing.json --sessions 2026-12-29 --short A,B,C,D --up E,F --down G,H     (after 16:35)

Day trades: the picks written down before the open (--short, --up, --down; without them they are worked out again from what was known
then). They are sold at NSE's official opening price and followed on NSE's 1-minute prices (kept for about 20 sessions).
Momentum: both books are rebuilt from START, so nothing has to be stored. Old swing trades come from a private file (--old),
because the repository is public. Paper trading only: nothing here places an order.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta

from . import autopsy, charges, day_brain, day_facts, engine, market_pages, momentum_book, news, paper, why
from .data import nse_chart, store
from .db import kv_get, kv_set, log
from .market import flat_by, is_trading_day, next_trading_day, now, previous_trading_day

START = date(2026, 12, 28)
HISTORY = day_brain.WINDOW + 5
MARK = "cloud_day_root"
PUBLISHED = "16:35"                      # NSE puts the cash market's daily file out at 16:33 (measured on ten days in Nov and Dec 2026)
CHASED = 8.0                             # % risen in 5 sessions: a stock the crowd has chased (research/why_calls_lost_2026-12-28.md)


def start_clean(con: sqlite3.Connection) -> None:
    """Keep the downloaded prices, forget the last cloud run's trades. Refuses a database that belongs to a phone or laptop."""
    momentum_book._ensure(con)
    if not kv_get(con, MARK) and any(con.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in ("trades", "mom_orders", "mom_nav")):
        raise SystemExit("this database holds a real paper book: the cloud day needs its own empty TRADELAB_ROOT")
    for t in ("trades", "predictions", "mom_positions", "mom_orders", "mom_nav"):
        con.execute(f"DELETE FROM {t}")
    con.execute("DELETE FROM kv WHERE k LIKE 'mom_%' AND k<>'mom_decided' OR k LIKE 'day_brain:%'")      # the past decisions stay as they were
    kv_set(con, MARK, "1")
    con.commit()


def sessions(upto: date) -> list[date]:
    return [d for d in (START + timedelta(days=i) for i in range((upto - START).days + 1)) if is_trading_day(d)]


def load_prices(con: sqlite3.Connection, days: list[date]) -> list[str]:
    """History before START, then each session. Returns sessions NSE has not published."""
    have = set(store.daily_dates(con))
    missing = []
    for d in days:
        if d.isoformat() not in have and not engine.load_eod(con, d, with_fo=False):
            missing.append(d.isoformat())
        con.commit()
        if d.isoformat() not in missing:
            nifty_from_chart(con, d)
    momentum_book.fill_history(con, START, need=HISTORY, max_days=HISTORY + 20)
    return missing


def nifty_from_chart(con: sqlite3.Connection, d: date) -> None:
    """NSE's index file comes later in the evening than the cash file. Until then: Nifty 50 from the chart, which ends with the official close."""
    ds = d.isoformat()
    if con.execute("SELECT 1 FROM index_bars WHERE name='Nifty 50' AND date=?", (ds,)).fetchone():
        return
    try:
        c = [x for x in nse_chart.candles("NIFTY 50", d) if x.get("close") and (x["time"] // 60000) % 1440 >= 555]
        before = con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date<? ORDER BY date DESC LIMIT 1", (ds,)).fetchone()
        con.execute("INSERT INTO index_bars(name, date, open, high, low, close, prev_close) VALUES ('Nifty 50',?,?,?,?,?,?)",
                    (ds, c[0]["open"], max(x["high"] for x in c), min(x["low"] for x in c), c[-1]["close"], before[0] if before else None))
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "data", f"Nifty for {ds} missing: {exc}")


def rise5(con: sqlite3.Connection, symbol: str, d: date) -> float | None:
    """% change over the 5 sessions before d. None when unknown, or so large that it is a split and not a move."""
    c = [r[0] for r in con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? ORDER BY date DESC LIMIT 6",
                                   (symbol, d.isoformat()))]
    if len(c) < 6 or not c[5] or any(abs(a / b - 1) > .25 for a, b in zip(c, c[1:])):
        return None
    return round((c[0] / c[5] - 1) * 100, 2)


def trap_net(trades: list[dict]) -> float:
    """The same trades and the same total money, with a double share on chased stocks. Side record only."""
    w = [2 if (t["rise5"] or 0) >= CHASED else 1 for t in trades]
    return round(sum((t["net"] or 0) * x for t, x in zip(trades, w)) * len(w) / max(sum(w), 1), 2)


def choose(con: sqlite3.Connection, d: date) -> dict:
    """The brain's picks for d, after getting NSE's futures, delivery and news data of the days before."""
    if day_brain.weights().get("full"):
        day_facts.prepare(con, [x for x in store.daily_dates(con) if x < d.isoformat()], d)
    return day_brain.pick(con, d, refresh=True)


def day_trades(con: sqlite3.Connection, d: date, planned: list[str] | None = None) -> dict:
    ds = d.isoformat()
    got = {"picks": [[s, 0.0] for s in planned]} if planned else choose(con, d)
    if got.get("error"):
        return {"day": ds, "error": got["error"], "trades": []}
    prev = previous_trading_day(d).isoformat()
    opens = {}
    for s, _ in got["picks"]:
        r = con.execute("SELECT a.open, b.close FROM daily_bars a JOIN daily_bars b ON b.symbol=a.symbol AND b.series='EQ' AND b.date=? "
                        "WHERE a.symbol=? AND a.series='EQ' AND a.date=?", (prev, s, ds)).fetchone()
        if r and r[0] and r[1]:
            opens[s] = {"iep": r[0], "gap_pct": (r[0] / r[1] - 1) * 100}
    n = 0
    for sig in day_brain.signals(d, got["picks"], opens, "NSE official open"):
        if n >= day_brain.NAMES:
            break
        pid = paper.record_prediction(con, sig, ds, ds, "NSE official open")
        row = con.execute("SELECT * FROM predictions WHERE id=?", (pid,)).fetchone() if pid else None
        if row and paper.open_trade(con, row, f"{ds}T09:15:00", float(sig.ref_price), ds, data_source="NSE official open"):
            n += 1
    syms = [r[0] for r in con.execute("SELECT symbol FROM trades WHERE setup=? AND session_date=?", (day_brain.SETUP, ds))]
    engine.fetch_bars(con, d, syms)
    cas = set(store.fo_underlyings(con)) or set(news.preopen("FO"))          # F&O stocks have to be closed earlier
    stay = keep_profit(con, d, cas)
    for s in syms:
        bars = engine._bars_df(con, s, d)
        if not bars.empty:
            engine._manage_intraday_exits(con, s, bars, d, cas, True)
    engine.close_stale_intraday(con, d + timedelta(days=1))          # no minute prices: that day's official close
    out = []
    for t in con.execute("SELECT * FROM trades WHERE setup=? AND session_date=? ORDER BY id", (day_brain.SETUP, ds)).fetchall():
        b = engine._bars_df(con, t["symbol"], d)
        late = b[b["dt"].dt.strftime("%H:%M") == "09:16"] if not b.empty else b
        out.append({"symbol": t["symbol"], "qty": t["qty"], "sold": t["entry_price"], "bought": t["exit_price"],
                    "time": (t["exit_time"] or "")[11:16], "why": t["exit_reason"], "net": t["net_pnl"], "rise5": rise5(con, t["symbol"], d),
                    "price_0916": float(late["open"].iloc[0]) if len(late) else None})
    return {"day": ds, "trades": out, "net": round(sum(t["net"] or 0 for t in out), 2), "crowd_trap_net": trap_net(out)} | ({"stay": stay} if stay else {})


def keep_profit(con: sqlite3.Connection, d: date, cas: set[str]) -> dict | None:
    """Once the day's profit has halved (day_brain.keep_profit), all day trades that still run are bought back in the next minute.
    Returns what waiting would have brought instead, or None when the rule did not act."""
    rows, seen = con.execute("SELECT * FROM trades WHERE setup=? AND session_date=? AND status='open'", (day_brain.SETUP, d.isoformat())).fetchall(), []
    for t in rows:
        b = engine._bars_df(con, t["symbol"], d)
        b = b if b.empty else b[(b["dt"].dt.hour * 60 + b["dt"].dt.minute).between(555, 929)]
        ex = None if b.empty else paper.intraday_exit(t, b, datetime.combine(d, flat_by(t["symbol"] in cas)), True)
        back = ex and round(ex["price"] * (1 + charges.slippage_pct("equity_intraday") / 100), 2)
        seen.append({"sold": t["entry_price"], "qty": t["qty"], "bars": [(x.dt.hour * 60 + x.dt.minute, x.open, x.high, x.low, x.close) for x in b.itertuples(index=False)] if ex else [],
                     "out": ex and ex["time"].hour * 60 + ex["time"].minute,
                     "net": ex and (t["entry_price"] - back) * t["qty"] - charges.round_trip("equity_intraday", t["entry_price"], back, t["qty"], "SHORT").total})
    leave = day_brain.keep_profit(d.isoformat(), seen)
    if not leave:
        return None
    for t, x in zip(rows, seen):
        if x["out"] > leave and (now_ := next((b for b in x["bars"] if b[0] >= leave), None)) and now_[0] < x["out"]:
            paper.close_trade(con, t, f"{d.isoformat()}T{now_[0] // 60:02d}:{now_[0] % 60:02d}:00", float(now_[1]), "keep_profit")
    return {"net": round(sum(x["net"] for x in seen), 2), "at": f"{leave // 60:02d}:{leave % 60:02d}"}


def score_calls(con: sqlite3.Connection, d: date, planned: dict | None = None) -> dict:
    """The brain's UP and DOWN calls for d against the official closes. For learning: these calls are never traded."""
    calls = planned or choose(con, d).get("calls")
    if not calls:
        return {"day": d.isoformat(), "calls": []}
    prev, out = previous_trading_day(d).isoformat(), []
    move = {r[0]: (r[1] / r[2] - 1) * 100 for r in con.execute(
        "SELECT a.symbol, a.close, b.close FROM daily_bars a JOIN daily_bars b ON b.symbol=a.symbol AND b.series='EQ' AND b.date=? "
        "WHERE a.series='EQ' AND a.date=? AND b.close>0", (prev, d.isoformat()))}
    for side, names in calls.items():
        out += [{"symbol": s, "call": side.upper(), "move_pct": round(move[s], 2), "hit": move[s] > 0 if side == "up" else move[s] < 0}
                for s in names if s in move and abs(move[s]) < 21]
    return {"day": d.isoformat(), "all_stocks_up_pct": round(100 * sum(m > 0 for m in move.values()) / max(len(move), 1), 1), "calls": out,
            "hits": {k: f"{sum(c['hit'] for c in out if c['call'] == k)}/{sum(c['call'] == k for c in out)}" for k in ("UP", "DOWN")}}


def told(rows: list[list], d: date) -> dict[str, str]:
    """The one message of each company that can have moved its price: the weightiest between the close before and the close of d, in its own words.
    Meetings with analysts, votes and NSE's own questions about a price are no reasons."""
    real = lambda words: day_facts.kind_of(words, "")[0] not in ("routine", "meets", "query") or day_facts.BAD_TEXT.search(words.lower())  # noqa: E731
    out: dict[str, str] = {}
    for symbol, at, words, _, weight in sorted(rows, key=lambda x: (-x[4], x[1])):
        if at <= f"{d}T15:30" and (weight >= 3 or real(words)):
            out.setdefault(symbol, words)
    return out


def went_wrong(con: sqlite3.Connection, d: date, trades: list[dict], calls: list[dict]) -> dict:
    """The losing day trades and the wrong calls of d, each with the most likely reason."""
    try:
        filed = told(market_pages.news(d, datetime.combine(d, time(15, 30))), d)
    except Exception as e:  # noqa: BLE001
        log(con, "warn", "why", f"company news not looked up: {e}"[:200])
        filed = None                                                                          # then nothing is said about news
    return why.wrong(con, d, [(t["symbol"], "SHORT") for t in trades if (t["net"] or 0) < 0] + [(c["symbol"], c["call"]) for c in calls if not c["hit"]], filed)


def old_swing(con: sqlite3.Connection, rows: list[dict], d: date) -> list[dict]:
    """Finish the open swing trades by their own rules. rows: symbol, setup, qty, bought, entry, stop, target, plan;
    with "sell_on": "2026-12-30" the trade ends at that session's opening price (its rule is switched off)."""
    for r in rows:
        con.execute("INSERT INTO trades(symbol,setup,style,product,direction,qty,entry_time,entry_price,stop,target,risk_per_unit,plan,"
                    "session_date) VALUES (?,?,'swing','equity_delivery','LONG',?,?,?,?,?,?,?,?)",
                    (r["symbol"], r["setup"], r["qty"], r["bought"] + "T09:15:00", r["entry"], r["stop"], r["target"],
                     r["entry"] - r["stop"], json.dumps(r["plan"]), r["bought"]))
    for day, names in sorted({r["sell_on"]: [x["symbol"] for x in rows if x.get("sell_on") == r["sell_on"]] for r in rows if r.get("sell_on")}.items()):
        if day > d.isoformat():
            continue
        engine.swing_manage(con, previous_trading_day(date.fromisoformat(day)))          # a stop before that morning comes first
        for t in con.execute("SELECT * FROM trades WHERE style='swing' AND status='open'").fetchall():
            bar = con.execute("SELECT open FROM daily_bars WHERE symbol=? AND date=?", (t["symbol"], day)).fetchone()
            if t["symbol"] in names and bar:
                paper.close_trade(con, engine._split_trade(con, t, day), day + "T09:15:00", float(bar["open"]), "rule_switched_off")
    engine.swing_manage(con, d)
    out = []
    for t in con.execute("SELECT * FROM trades WHERE style='swing' ORDER BY id").fetchall():
        last = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<=? ORDER BY date DESC LIMIT 1",
                           (t["symbol"], d.isoformat())).fetchone()
        px = t["exit_price"] if t["status"] == "closed" else (last[0] if last else t["entry_price"])
        out.append({"symbol": t["symbol"], "qty": t["qty"], "bought": t["session_date"], "entry": t["entry_price"], "status": t["status"],
                    "price": px, "sold_on": (t["exit_time"] or "")[:10], "why": t["exit_reason"],
                    "pnl": t["net_pnl"] if t["status"] == "closed" else round((px - t["entry_price"]) * t["qty"], 2)})
    return out


def picks(con: sqlite3.Connection, d: date) -> dict:
    """Before the open of d: the day trades and calls, each with its reasons, and what the companies said since the last close."""
    have, last = set(store.daily_dates(con)), previous_trading_day(d)
    if last.isoformat() not in have and not engine.load_eod(con, last, with_fo=False):
        return {"day": d.isoformat(), "error": f"NSE has not published {last}"}
    con.commit()
    momentum_book.fill_history(con, d, need=HISTORY, max_days=HISTORY + 20)
    con.execute("DELETE FROM kv WHERE k=?", (f"day_brain:{d.isoformat()}",))
    got = choose(con, d)
    if got.get("error"):
        return got
    names = [s for s, _ in got["picks"]]
    got["rise5"] = {s: rise5(con, s, d) for s in names}
    got["why"] = why.reasons(con, d, names, facts=got.get("facts"))
    con.commit()
    return got


def run(con: sqlite3.Connection, upto: date, days: list[date] | None = None, old: list[dict] | None = None, plan: dict | None = None, look_up: bool = False) -> dict:
    """plan: {"short": [...], "up": [...], "down": [...]} as written down before the open of the newest day in `days`."""
    plan = plan or {}
    all_days = sessions(upto)
    out: dict = {"upto": upto.isoformat(), "not_published": load_prices(con, all_days), "day_trades": [], "calls": [], "momentum": {}}
    good = [d for d in all_days if d.isoformat() not in out["not_published"]]
    if not good:
        return out | {"error": "NSE has not published any session yet"}
    for d in good:
        if days is None or d in days:
            now_ = plan if days and d == max(days) else {}
            out["day_trades"].append(day_trades(con, d, now_.get("short")))
            out["calls"].append(score_calls(con, d, {k: now_.get(k) or [] for k in ("up", "down")} if now_.get("up") or now_.get("down") else None))
        r = momentum_book.run(con, d)
        con.commit()
    out["momentum_alerts"] = {k: r[k] for k in ("splits", "renamed", "unlisted", "no_price", "stops", "brake", "warning") if r.get(k)}
    if out["day_trades"]:
        last = out["day_trades"][-1]
        out["wrong"] = went_wrong(con, date.fromisoformat(last["day"]), last["trades"], out["calls"][-1]["calls"])
    for b in ("main", "calm"):
        v = momentum_book.view(con, b, good[-1].isoformat())
        out["momentum"][b] = {"nav": v["nav"][-1] if v["nav"] else None, "holding": sum(not p["fund"] for p in v["positions"]), "realised": v["realised"],
                              "positions": v["positions"], "brake": v["brake"], "orders": [{k: o[k] for k in ("decided_on", "half", "symbol", "side", "status", "qty", "target_value", "fill_date", "fill_price", "pnl", "note")}
                                         for o in v["orders"] if o["decided_on"] >= good[-1].isoformat()
                                                                      or o["fill_date"] == good[-1].isoformat()]}
    if old:
        out["old_swing"] = old_swing(con, old, good[-1])
    late = {t["symbol"]: t["price_0916"] for t in (out["day_trades"] or [{"trades": []}])[-1]["trades"] if t["price_0916"]}
    out["where_money_went"] = autopsy.report(con, good[-1], late, look_up=look_up, plan_money=autopsy.plan_money())
    out["next_day"] = next_trading_day(good[-1]).isoformat()          # its day trades are chosen in the morning: `cloud-picks`
    log(con, "info", "cloud", f"cloud day finished up to {good[-1]}")
    con.commit()
    return out


def main_picks(day: date | None = None) -> None:
    from .db import session
    engine.refresh_holidays()
    t = now()
    d = day or (t.date() if is_trading_day(t.date()) and t.strftime("%H:%M") < "15:30" else next_trading_day(t.date()))
    with session() as con:
        print(json.dumps(picks(con, d), indent=1, default=str))


def main(old_file: str | None, days: str | None, plan: dict | None = None) -> None:
    from .db import session
    engine.refresh_holidays()                    # without the list, 25 December would count as a trading day
    t = now()
    upto = t.date() if t.strftime("%H:%M") >= PUBLISHED else previous_trading_day(t.date())
    old = json.loads(open(old_file).read()) if old_file else None
    with session() as con:
        start_clean(con)
        print(json.dumps(run(con, upto, [date.fromisoformat(x) for x in days.split(",")] if days else None, old, plan, look_up=True),
                         indent=1, default=str))
