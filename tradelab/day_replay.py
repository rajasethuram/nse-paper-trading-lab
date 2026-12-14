"""Day replay: re-run a past trading day through the live intraday engine, step by step, with today's rules.

Runs in a throw-away in-memory copy of the database (real trades are never touched): yesterday's daily data,
the index data and that day's saved 1-minute bars are copied in, then the bars are released as the clock
advances. Every 5 minutes the engine sees only the bars up to that moment, exactly as it would have live,
and records signals, entries and exits. Exits are walked minute by minute inside the engine, so stepping in
5-minute blocks gives the same fills as stepping every minute.

Use it to answer "what would today's rules have done on that day?" and to compare with what really happened.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta, timezone

from .config import path
from .db import connect, kv_get, kv_set, session


def _epoch(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())   # ts = IST clock as epoch


def days_available(con) -> list[str]:
    rows = con.execute("SELECT DISTINCT date(ts,'unixepoch') d FROM intraday_bars ORDER BY d DESC LIMIT 60").fetchall()
    return [r[0] for r in rows]


def run(d: date, step_minutes: int = 5, db_path: str | None = None) -> dict:
    from . import engine
    t0 = _epoch(d)
    prev_offline = os.environ.get("TRADELAB_OFFLINE")
    os.environ["TRADELAB_OFFLINE"] = "1"                 # no network: past events/sectors come from the copy
    mem = connect(":memory:")
    try:
        mem.execute("ATTACH DATABASE ? AS src", (str(db_path or path("db")),))
        syms = [r[0] for r in mem.execute("SELECT DISTINCT symbol FROM src.intraday_bars WHERE ts>=? AND ts<?",
                                          (t0, t0 + 86400))]
        if not syms:
            return {"day": d.isoformat(), "error": "no saved 1-minute bars for that day"}
        start = (d - timedelta(days=420)).isoformat()
        q = ",".join("?" * len(syms))
        mem.execute(f"INSERT INTO daily_bars SELECT * FROM src.daily_bars WHERE date>=? AND date<? AND symbol IN ({q})",
                    (start, d.isoformat(), *syms))
        mem.execute("INSERT INTO index_bars SELECT * FROM src.index_bars WHERE date>=? AND date<?", (start, d.isoformat()))
        for t in ("sectors",):
            try:
                mem.execute(f"INSERT INTO {t} SELECT * FROM src.{t}")
            except Exception:  # noqa: BLE001
                pass
        for k in ("setup_status", "intraday_backtest", f"regime_{d.isoformat()}"):
            v = mem.execute("SELECT v FROM src.kv WHERE k=?", (k,)).fetchone()
            if v:
                kv_set(mem, k, v[0])
        bars = mem.execute("SELECT * FROM src.intraday_bars WHERE ts>=? AND ts<? ORDER BY ts", (t0, t0 + 86400)).fetchall()
        cols = bars[0].keys()
        mem.commit()
        trade_syms = [s for s in syms if s not in engine.INDEXES + ["INDIA VIX"]]
        released, events = 0, []
        seen_pred, seen_open, seen_closed = set(), set(), set()
        clock = datetime.combine(d, time(9, 15))
        end = datetime.combine(d, time(15, 31))
        while clock <= end:
            clock += timedelta(minutes=step_minutes)
            cut = t0 + (clock.hour * 3600 + clock.minute * 60)
            new = [b for b in bars[released:] if b["ts"] < cut]
            if new:
                mem.executemany(f"INSERT OR REPLACE INTO intraday_bars({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                [tuple(b) for b in new])
                released += len(new)
            done = clock >= end
            engine.intraday_step(mem, d, trade_syms, session_complete=done)
            hhmm = min(clock, end).strftime("%H:%M")
            for p in mem.execute("SELECT id, symbol, setup, status, status_note, trigger_price, plan FROM predictions"):
                if p["id"] not in seen_pred:
                    seen_pred.add(p["id"])
                    q_ = json.loads(p["plan"] or "{}").get("quality")
                    events.append({"time": hhmm, "symbol": p["symbol"], "what": "signal", "setup": p["setup"],
                                   "price": p["trigger_price"], "note": (p["status_note"] or p["status"]) +
                                   (f" · quality {q_:.0f}" if q_ is not None else "")})
            for t in mem.execute("SELECT * FROM trades"):
                if t["id"] not in seen_open:
                    seen_open.add(t["id"])
                    events.append({"time": t["entry_time"][11:16], "symbol": t["symbol"],
                                   "what": "sell short" if t["direction"] == "SHORT" else "buy",
                                   "setup": t["setup"], "price": t["entry_price"], "note": f"qty {t['qty']}, stop {t['stop']}, target {t['target']}"})
                if t["status"] == "closed" and t["id"] not in seen_closed:
                    seen_closed.add(t["id"])
                    events.append({"time": (t["exit_time"] or "")[11:16], "symbol": t["symbol"],
                                   "what": "buy back" if t["direction"] == "SHORT" else "sell",
                                   "setup": t["setup"], "price": t["exit_price"],
                                   "note": f"{t['exit_reason']}, net {t['net_pnl']:+,.0f}"})
            mem.commit()
        trades = [dict(r) for r in mem.execute("SELECT symbol, setup, qty, entry_time, entry_price, exit_time, exit_price, "
                                                "exit_reason, charges, net_pnl FROM trades ORDER BY entry_time")]
        blocked = mem.execute("SELECT COUNT(*) FROM predictions WHERE status='blocked'").fetchone()[0]
    finally:
        mem.close()
        if prev_offline is None:
            os.environ.pop("TRADELAB_OFFLINE", None)
        else:
            os.environ["TRADELAB_OFFLINE"] = prev_offline
    with session(db_path) as con:
        actual = [dict(r) for r in con.execute(
            "SELECT symbol, setup, entry_time, exit_time, exit_reason, net_pnl FROM trades WHERE style='intraday' "
            "AND session_date=? ORDER BY entry_time", (d.isoformat(),))]
        res = {"day": d.isoformat(), "symbols": len(trade_syms), "events": sorted(events, key=lambda e: e["time"]),
               "replay": {"trades": len(trades), "wins": sum((t["net_pnl"] or 0) > 0 for t in trades),
                          "net": round(sum(t["net_pnl"] or 0 for t in trades), 2), "blocked": blocked, "list": trades},
               "actual": {"trades": len(actual), "wins": sum((t["net_pnl"] or 0) > 0 for t in actual),
                          "net": round(sum(t["net_pnl"] or 0 for t in actual), 2), "list": actual},
               "run_at": datetime.now().isoformat(timespec="seconds")}
        kv_set(con, f"day_replay_{d.isoformat()}", json.dumps(res))
    return res
