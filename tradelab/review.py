"""Two books, two reviews.

Intraday book (Rs 10L): reviewed every day - what happened, what went wrong, where we stand.
Swing book   (Rs 20L): reviewed every week - entries, exits, open positions against stop/target, problems.
Plain numbers from the trade log; the "problems" lines are simple rules, not opinions.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

import pandas as pd

from .config import settings
from .db import kv_get

from .risk import account_state, book_start


def _rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def _w(book: str) -> str:
    return "style='intraday'" if book == "intraday" else "style!='intraday'"


def book_summary(con: sqlite3.Connection, book: str, today: str) -> dict:
    """Book totals. For a book with a fresh-start date, the main numbers count only trades since then;
    older trades are reported apart under 'history' so the page never mixes the two."""
    acct = account_state(con, today, book)
    w = _w(book)
    closed = pd.read_sql_query(f"SELECT substr(exit_time,1,10) d, session_date, net_pnl, charges FROM trades "
                               f"WHERE status='closed' AND {w} ORDER BY exit_time", con)
    since = settings()["account"].get("intraday_since") if book == "intraday" else None
    old = closed[closed["session_date"] < since] if since else closed.iloc[0:0]
    cur = closed[closed["session_date"] >= since] if since else closed
    start = book_start(book)

    def stats(df: pd.DataFrame) -> dict:
        n = len(df)
        return {"trades": n,
                "net_total": round(float(df["net_pnl"].sum()), 2) if n else 0.0,
                "charges_total": round(float(df["charges"].fillna(0).sum()), 2) if n else 0.0,
                "win_pct": round(float((df["net_pnl"] > 0).mean() * 100), 1) if n else None}

    def curve(df: pd.DataFrame) -> list[dict]:
        eq = (start + df.groupby("d")["net_pnl"].sum().cumsum()).round(2)
        return [{"d": d, "equity": v} for d, v in eq.items()]

    out = {"book": book, "start": start, "equity": round(acct.capital, 2), "cash_free": round(acct.cash_free, 2),
           "open_value": round(acct.open_value, 2), "open_risk": round(acct.open_risk, 2),
           **stats(cur), "mood": acct.mood, "ceiling": acct.exposure_ceiling, "equity_curve": curve(cur),
           "since": since, "history": None}
    if since and len(old):
        out["history"] = {**stats(old), "from": str(old["session_date"].min()), "to": str(old["session_date"].max()),
                          "equity_curve": curve(old)}
    return out


def _last_day(con: sqlite3.Connection, w: str) -> str | None:
    r = con.execute(f"SELECT MAX(session_date) FROM predictions WHERE {w.replace('style', 'style')}").fetchone()
    t = con.execute(f"SELECT MAX(substr(entry_time,1,10)) FROM trades WHERE {w}").fetchone()
    return max([x for x in (r[0], t[0]) if x], default=None)


def intraday_day(con: sqlite3.Connection, day: str | None = None) -> dict:
    """Daily review of the intraday book."""
    day = day or _last_day(con, "style='intraday'")
    if not day:
        return {"day": None}
    trades = _rows(con.execute("SELECT * FROM trades WHERE style='intraday' AND session_date=? ORDER BY entry_time",
                               (day,)))
    for t in trades:
        p = json.loads(t.pop("plan") or "{}")
        t["quality"] = p.get("quality")
        t.pop("charges_detail", None)
        if t["exit_time"]:
            t["minutes"] = int((pd.Timestamp(t["exit_time"]) - pd.Timestamp(t["entry_time"])).total_seconds() // 60)
    closed = [t for t in trades if t["status"] == "closed"]
    net = sum(t["net_pnl"] or 0 for t in closed)
    gross = sum(t["gross_pnl"] or 0 for t in closed)
    chg = sum(t["charges"] or 0 for t in closed)
    preds = _rows(con.execute("SELECT setup, status, status_note FROM predictions WHERE style='intraday' AND session_date=?",
                              (day,)))
    blocked = Counter((p["status_note"] or "").split(" (")[0].split(";")[0][:70] for p in preds if p["status"] == "blocked")
    by_setup = {}
    for t in closed:
        s = by_setup.setdefault(t["setup"], {"trades": 0, "wins": 0, "net": 0.0})
        s["trades"] += 1
        s["wins"] += (t["net_pnl"] or 0) > 0
        s["net"] = round(s["net"] + (t["net_pnl"] or 0), 2)
    causes = Counter(r[0] for r in con.execute("SELECT cause FROM postmortems WHERE kind='trade' AND outcome='loss' "
                                                "AND session_date=? AND setup LIKE 'intra%'", (day,)))
    alerts = _rows(con.execute("SELECT ts, kind, message FROM log WHERE substr(ts,1,10)=? AND kind IN "
                               "('killswitch','mood','backtest') ORDER BY ts", (day,)))
    open_left = [t["symbol"] for t in trades if t["status"] == "open"]
    losses = [t for t in closed if (t["net_pnl"] or 0) < 0]
    quick = [t for t in losses if t.get("minutes") is not None and t["minutes"] <= 15 and t["exit_reason"] in ("stop", "stop_gap")]
    problems = []
    if open_left:
        problems.append(f"BUG: intraday positions still open after the day: {', '.join(open_left)}")
    if closed and chg > 0 and gross > -chg and net < 0:
        problems.append(f"Charges turned the day into a loss: before charges {gross:+,.0f}, charges {chg:,.0f}")
    elif closed and abs(net) > 0:
        problems.append(f"Charges were {chg:,.0f} ({chg / max(abs(gross), 1) * 100:.0f}% of the gross move)")
    if losses and len(quick) >= max(2, len(losses) // 2):
        problems.append(f"{len(quick)} of {len(losses)} losses hit the stop within 15 minutes: stops may be too tight")
    if causes.get("market", 0) >= 2:
        problems.append(f"{causes['market']} losses came with Nifty falling: entries against the market")
    if causes.get("wrong_direction", 0) >= 2:
        problems.append(f"{causes['wrong_direction']} losses never moved in our favour: entry signals were wrong")
    cap_hits = sum(v for k, v in blocked.items() if "entries a day" in k)
    if cap_hits:
        problems.append(f"{cap_hits} idea{'' if cap_hits == 1 else 's'} came after the daily trade limit was used up")
    if any(a["kind"] == "killswitch" for a in alerts):
        problems.append("Price feed problem: the kill switch paused new entries during the day")
    if not trades:
        problems.append("No intraday trades: no signal met all rules" if preds else "No signals at all (was the runner on?)")
    mood = json.loads(kv_get(con, f"regime_{day}") or "{}")
    return {"day": day, "mood": mood.get("label"), "mood_score": mood.get("score"),
            "summary": {"trades": len(trades), "closed": len(closed), "wins": sum((t["net_pnl"] or 0) > 0 for t in closed),
                        "net": round(net, 2), "gross": round(gross, 2), "charges": round(chg, 2),
                        "signals": len(preds), "blocked": sum(p["status"] == "blocked" for p in preds)},
            "by_setup": by_setup, "loss_causes": dict(causes), "blocked_reasons": blocked.most_common(8),
            "problems": problems, "open_left": open_left, "trades": trades, "alerts": alerts,
            "days": [r[0] for r in con.execute("SELECT DISTINCT session_date FROM trades WHERE style='intraday' "
                                               "ORDER BY session_date DESC LIMIT 60")]}


def _week(d: date) -> tuple[date, date]:
    mon = d - timedelta(days=d.weekday())
    return mon, mon + timedelta(days=4)


def swing_week(con: sqlite3.Connection, any_day: str | None = None) -> dict:
    """Weekly review of the swing book (Monday-Friday containing any_day; default the latest week)."""
    if not any_day:
        r = con.execute("SELECT MAX(MAX(substr(entry_time,1,10)), COALESCE(MAX(substr(exit_time,1,10)),'')) "
                        "FROM trades WHERE style!='intraday'").fetchone()
        any_day = r[0] or date.today().isoformat()
    mon, fri = _week(date.fromisoformat(any_day))
    a, b = mon.isoformat(), fri.isoformat()
    entries = _rows(con.execute("SELECT symbol, setup, qty, entry_time, entry_price, stop, target, status FROM trades "
                                "WHERE style!='intraday' AND substr(entry_time,1,10) BETWEEN ? AND ? ORDER BY entry_time",
                                (a, b)))
    exits = _rows(con.execute("SELECT symbol, setup, qty, entry_time, entry_price, exit_time, exit_price, exit_reason, "
                              "net_pnl, charges FROM trades WHERE style!='intraday' AND status='closed' AND "
                              "substr(exit_time,1,10) BETWEEN ? AND ? ORDER BY exit_time", (a, b)))
    opens = []
    for t in con.execute("SELECT * FROM trades WHERE style!='intraday' AND status='open' ORDER BY entry_time").fetchall():
        p = json.loads(t["plan"] or "{}")
        last = con.execute("SELECT close, date FROM daily_bars WHERE symbol=? AND series='EQ' ORDER BY date DESC LIMIT 1",
                           (t["symbol"],)).fetchone()
        px = float(last[0]) if last else t["entry_price"]
        held = len([x for x in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date>=? AND date<=?",
                                           (t["entry_time"][:10], last[1] if last else t["entry_time"][:10]))])
        tc = p.get("tradecheck") or {}
        opens.append({"symbol": t["symbol"], "setup": t["setup"], "qty": t["qty"], "entry_date": t["entry_time"][:10],
                      "entry": t["entry_price"], "stop": t["stop"], "target": t["target"], "last": px,
                      "last_date": last[1] if last else None, "unrealised": round((px - t["entry_price"]) * t["qty"], 2),
                      "to_stop_pct": round((px / t["stop"] - 1) * 100, 2), "to_target_pct": round((t["target"] / px - 1) * 100, 2),
                      "days_held": held, "max_days": p.get("max_days"), "time_machine": tc.get("verdict")})
    realised = sum(x["net_pnl"] or 0 for x in exits)
    unreal = sum(o["unrealised"] for o in opens)
    causes = Counter(r[0] for r in con.execute(
        "SELECT cause FROM postmortems WHERE kind='trade' AND setup LIKE 'swing%' AND session_date BETWEEN ? AND ?", (a, b)))
    missed = Counter(r[0] for r in con.execute(
        "SELECT cause FROM postmortems WHERE kind='missed' AND setup LIKE 'swing%' AND session_date BETWEEN ? AND ?", (a, b)))
    blocked = Counter((r[0] or "").split(" (")[0].split(";")[0][:70] for r in con.execute(
        "SELECT status_note FROM predictions WHERE style!='intraday' AND status='blocked' AND session_date BETWEEN ? AND ?",
        (a, b)))
    problems = []
    near = [o["symbol"] for o in opens if o["to_stop_pct"] < 2]
    if near:
        problems.append(f"Close to the stop (under 2% away): {', '.join(near)}")
    stale = [o["symbol"] for o in opens if o["max_days"] and o["days_held"] >= o["max_days"] / 2 and o["unrealised"] <= 0]
    if stale:
        problems.append(f"Half the holding time gone and still not in profit: {', '.join(stale)}")
    stops = [x["symbol"] for x in exits if (x["exit_reason"] or "").startswith("stop")]
    if len(stops) >= 2:
        problems.append(f"{len(stops)} stops hit this week: {', '.join(stops)}")
    unfav = [o["symbol"] for o in opens if (o["time_machine"] or "").endswith("unfavourable")]
    if unfav:
        problems.append(f"Time machine said unfavourable at entry: {', '.join(unfav)}")
    if missed.get("would_have_won", 0) > missed.get("would_have_lost", 0):
        problems.append(f"Blocked/expired signals would have won more often ({missed['would_have_won']}) than lost "
                        f"({missed['would_have_lost']}): limits may be too strict")
    return {"week": [a, b], "summary": {"entries": len(entries), "exits": len(exits), "open": len(opens),
                                        "realised": round(realised, 2), "unrealised": round(unreal, 2),
                                        "wins": sum((x["net_pnl"] or 0) > 0 for x in exits)},
            "entries": entries, "exits": exits, "open": opens, "loss_causes": dict(causes),
            "missed": dict(missed), "blocked_reasons": blocked.most_common(8), "problems": problems,
            "weeks": sorted({_week(date.fromisoformat(r[0][:10]))[0].isoformat() for r in con.execute(
                "SELECT entry_time FROM trades WHERE style!='intraday'")}, reverse=True)}


# ------------------------------------------------------------------ short text for notifications and reports

def _inr(x: float) -> str:
    return f"{'-' if x < 0 else '+'}Rs {abs(x):,.0f}"


def intraday_text(con: sqlite3.Connection, day: str | None = None) -> tuple[str, str]:
    """(one-line notification, markdown report) for the intraday day."""
    r = intraday_day(con, day)
    if not r.get("day"):
        return "Intraday: no trades yet", "# Intraday review\n\nNo intraday days yet.\n"
    s = r["summary"]
    line = (f"Intraday {r['day']}: {_inr(s['net'])} after charges ({s['wins']}/{s['closed']} won, "
            f"charges Rs {s['charges']:,.0f})" + (f" - {r['problems'][0]}" if r["problems"] else ""))
    md = [f"# Intraday review {r['day']}\n", f"- Net after charges: {_inr(s['net'])}",
          f"- Before charges: {_inr(s['gross'])}; charges Rs {s['charges']:,.0f}",
          f"- Trades {s['closed']}, won {s['wins']}; signals {s['signals']} ({s['blocked']} not traded)",
          f"- Market mood: {r.get('mood') or '-'}\n", "## Problems"]
    md += [f"- {p}" for p in r["problems"]] or ["- none flagged"]
    md += ["\n## By method"] + [f"- {k}: {v['trades']} trades, {v['wins']} won, {_inr(v['net'])}"
                                for k, v in r["by_setup"].items()]
    return line, "\n".join(md) + "\n"


def swing_text(con: sqlite3.Connection, day: str | None = None) -> tuple[str, str]:
    r = swing_week(con, day)
    s = r["summary"]
    line = (f"Swing week {r['week'][0]}: realised {_inr(s['realised'])}, open {_inr(s['unrealised'])} "
            f"({s['open']} open)" + (f" - {r['problems'][0]}" if r["problems"] else ""))
    md = [f"# Swing review, week {r['week'][0]} to {r['week'][1]}\n",
          f"- Realised: {_inr(s['realised'])}; open positions now: {_inr(s['unrealised'])}",
          f"- Bought {s['entries']}, closed {s['exits']} ({s['wins']} won), open {s['open']}\n", "## Problems"]
    md += [f"- {p}" for p in r["problems"]] or ["- none flagged"]
    md += ["\n## Open positions"] + [
        f"- {o['symbol']}: bought {o['entry']:.2f}, last {o['last']:.2f}, stop {o['to_stop_pct']}% away, "
        f"target {o['to_target_pct']}% to go, day {o['days_held']} of {o['max_days']}, {_inr(o['unrealised'])}"
        for o in r["open"]]
    return line, "\n".join(md) + "\n"


def send(con: sqlite3.Connection, d: date, weekly: bool | None = None) -> list[str]:
    """Write the review reports and send a notification (Mac or phone). Weekly swing review on Fridays."""
    from .config import path
    from .failover import notify
    out = []
    from .market import is_trading_day, previous_trading_day
    while not is_trading_day(d):                      # weekend / holiday: review the last trading day
        d = previous_trading_day(d)
    line, md = intraday_text(con, d.isoformat())
    (path("reports_dir") / f"review_intraday_{d.isoformat()}.md").write_text(md)
    notify("TradeLab intraday", line)
    out.append(line)
    if weekly if weekly is not None else d.weekday() == 4:
        line, md = swing_text(con, d.isoformat())
        (path("reports_dir") / f"review_swing_{_week(d)[0].isoformat()}.md").write_text(md)
        notify("TradeLab swing (weekly)", line)
        out.append(line)
    return out
