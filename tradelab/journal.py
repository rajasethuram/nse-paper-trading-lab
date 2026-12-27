"""Daily journal: what went wrong yesterday, what the lab changed, and the plan for the next session.

Written every evening by the eod job, from facts the lab already records (closed trades, post-mortems,
skipped signals that would have won, the log, the setup scorecard, tomorrow's pending orders). It is the
lab's diary: kept in kv `journal:<date>` (the latest also in `journal`) and in reports/journal_<date>.md,
and shown on the website.

The journal only REPORTS lessons. Rules change by the evidence rules elsewhere (scorecard after 30 trades,
mistake book after 15, post-mortem suggestions after 30 losses), never because of one bad day.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date

from .config import path
from .db import kv_get, kv_set

CAUSE_WORDS = {
    "gap": "the price jumped past the stop at the open, so the stop could not protect",
    "stop_too_tight": "the stop was hit, then the price went on to the target: stop too close",
    "market": "the whole market fell during the trade",
    "wrong_direction": "the price never moved our way: the entry signal was wrong",
    "normal": "a normal loss inside the method's odds",
}
WARN_KINDS = ("killswitch", "intraday", "data", "risk", "backtest", "live", "eod")


def _rows(con: sqlite3.Connection, q: str, p: tuple = ()) -> list[dict]:
    return [dict(r) for r in con.execute(q, p).fetchall()]


def _has(con: sqlite3.Connection, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def build(con: sqlite3.Connection, d: date, next_day: date | None = None) -> dict:
    ds = d.isoformat()
    closed = _rows(con, "SELECT symbol, setup, style, net_pnl, exit_reason, flags FROM trades WHERE status='closed' "
                        "AND substr(exit_time,1,10)=? ORDER BY net_pnl", (ds,))
    books = {}
    for b in ("intraday", "swing"):
        g = [t for t in closed if (t["style"] == "intraday") == (b == "intraday")]
        books[b] = {"trades": len(g), "net": round(sum(t["net_pnl"] or 0 for t in g), 2),
                    "won": sum(1 for t in g if (t["net_pnl"] or 0) > 0)}

    mistakes, missed = [], []
    if _has(con, "postmortems"):
        for r in _rows(con, "SELECT p.symbol, p.setup, p.cause, t.net_pnl FROM postmortems p JOIN trades t "
                            "ON p.kind='trade' AND p.ref_id=t.id WHERE p.outcome='loss' AND substr(t.exit_time,1,10)=?",
                       (ds,)):
            mistakes.append({**r, "why": CAUSE_WORDS.get(r["cause"], r["cause"])})
        missed = _rows(con, "SELECT symbol, setup FROM postmortems WHERE kind='missed' AND cause='would_have_won' "
                            "AND session_date=?", (ds,))
    for t in closed:
        if "stale_close" in (t["flags"] or ""):
            mistakes.append({"symbol": t["symbol"], "setup": t["setup"], "cause": "stale",
                             "net_pnl": t["net_pnl"], "why": "a day trade was left open by a crash and closed late"})

    problems = [r["message"] for r in _rows(con, "SELECT message FROM log WHERE level IN ('warning','error') "
                                                 "AND substr(ts,1,10)=? ORDER BY id", (ds,))]
    changes = [r["message"] for r in _rows(con, "SELECT message FROM log WHERE kind IN ('learning','mistakes') "
                                                "AND substr(ts,1,10)=? ORDER BY id", (ds,))]

    # running memory: which mistakes keep coming back (last 20 losing trades)
    recent = []
    if _has(con, "postmortems"):
        recent = [r["cause"] for r in _rows(con, "SELECT p.cause FROM postmortems p JOIN trades t ON p.kind='trade' "
                                                 "AND p.ref_id=t.id WHERE p.outcome='loss' ORDER BY t.exit_time DESC "
                                                 "LIMIT 20")]
    repeat = [{"cause": c, "times": n, "of": len(recent), "why": CAUSE_WORDS.get(c, c)}
              for c, n in Counter(recent).most_common(3) if n >= 3]

    status = json.loads(kv_get(con, "setup_status", "{}") or "{}")
    off = sorted(k for k, v in status.items() if v == "disabled")
    proven = sorted(k for k, v in status.items() if v == "promoted")
    pending = _rows(con, "SELECT symbol, setup, direction FROM predictions WHERE style='swing' AND status='pending' "
                         "ORDER BY score DESC")
    open_swing = con.execute("SELECT COUNT(*) FROM trades WHERE style='swing' AND status='open'").fetchone()[0]

    plan = []
    if pending:
        plan.append(f"buy at the open if the risk rules allow: {', '.join(p['symbol'] for p in pending[:10])}"
                    + (f" and {len(pending) - 10} more" if len(pending) > 10 else ""))
    if open_swing:
        plan.append(f"manage {open_swing} open swing positions (stops, targets, time exits)")
    for r in repeat:
        plan.append(f"watch: {r['times']} of the last {r['of']} losses were '{r['cause']}' ({r['why']}); "
                    "a rule changes only after 30 losses show it")
    if off:
        plan.append(f"switched off by the evidence: {', '.join(off)}")
    if proven:
        plan.append(f"proven (t-stat 3+): {', '.join(proven)}")
    if not plan:
        plan.append("no orders planned: keep collecting evidence")

    j = {"date": ds, "next_session": next_day.isoformat() if next_day else None, "books": books,
         "mistakes": mistakes, "missed_winners": missed, "problems": problems[-12:], "changes": changes,
         "repeat_mistakes": repeat, "plan": plan, "pending_swing": len(pending), "open_swing": open_swing}
    return j


def to_markdown(j: dict) -> str:
    b = j["books"]
    out = [f"# Journal {j['date']}", "",
           "## Result",
           f"- Day trades: {b['intraday']['trades']} closed, {b['intraday']['won']} won, net Rs {b['intraday']['net']:,.0f}",
           f"- Swing: {b['swing']['trades']} closed, {b['swing']['won']} won, net Rs {b['swing']['net']:,.0f}", "",
           "## Mistakes"]
    out += [f"- {m['symbol']} ({m['setup']}): {m['why']}" for m in j["mistakes"]] or ["- none recorded"]
    if j["missed_winners"]:
        out += ["", "## Skipped signals that would have won"]
        out += [f"- {m['symbol']} ({m['setup']})" for m in j["missed_winners"]]
    if j["problems"]:
        out += ["", "## Problems in the run"] + [f"- {p}" for p in j["problems"]]
    if j["changes"]:
        out += ["", "## What the lab changed"] + [f"- {c}" for c in j["changes"]]
    out += ["", f"## Plan for {j['next_session'] or 'the next session'}"] + [f"- {p}" for p in j["plan"]]
    out += ["", "_Paper trading only. Lessons change rules only when the evidence rules say so._"]
    return "\n".join(out) + "\n"


def write(con: sqlite3.Connection, d: date, next_day: date | None = None) -> dict:
    j = build(con, d, next_day)
    kv_set(con, f"journal:{j['date']}", json.dumps(j, default=str))
    kv_set(con, "journal", json.dumps(j, default=str))
    (path("reports_dir") / f"journal_{j['date']}.md").write_text(to_markdown(j))
    return j


def get(con: sqlite3.Connection, day: str | None = None) -> dict | None:
    raw = kv_get(con, f"journal:{day}" if day else "journal")
    return json.loads(raw) if raw else None


def days(con: sqlite3.Connection, limit: int = 60) -> list[str]:
    return [r[0][8:] for r in con.execute("SELECT k FROM kv WHERE k LIKE 'journal:%' ORDER BY k DESC LIMIT ?",
                                          (limit,))]
