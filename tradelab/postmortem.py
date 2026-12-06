"""Post-mortem: why each paper trade lost (or won), and which skipped signals would have won.

Uses what price did AFTER the exit (intraday: rest of the session; swing: next 10 sessions).

Loss causes (first match wins; all matches are kept as tags):
  gap              exit at the open beyond the stop (overnight / bar gap) - the stop could not protect fully
  stop_too_tight   after the stop, price went on to the target before falling another 1R
                   ("paper lost, but the real move won")
  market           the index fell during the trade (intraday NIFTY 50 < -0.3%, swing Nifty 50 < -1%)
  wrong_direction  never moved 0.5R in our favour: the entry signal was wrong
  normal           a normal loss inside the setup's odds
Winners: target / left_money (exited, then price ran 1R+ further) / small_win.
Missed: expired or blocked signals that would have hit the target before the stop.

Rule changes are only SUGGESTED, and only after 30 losses of a setup: changing rules after a few trades is
how overfitting starts. A suggestion is tried in the replay check before anyone adopts it.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import pandas as pd

from .data import store

MIN_LOSSES = 30
SCHEMA = """CREATE TABLE IF NOT EXISTS postmortems (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, ref_id INTEGER NOT NULL, setup TEXT, symbol TEXT,
  session_date TEXT, outcome TEXT, cause TEXT, tags TEXT, detail TEXT, created_at TEXT,
  UNIQUE(kind, ref_id))"""


def _after_intraday(con, symbol: str, day: str, after: str) -> pd.DataFrame:
    df = store.intraday_day(con, symbol, datetime.fromisoformat(day).date())
    return df[df["dt"] > pd.Timestamp(after).tz_localize(None)] if not df.empty else df


def _after_daily(con, symbol: str, after_day: str, n: int = 10) -> pd.DataFrame:
    return pd.read_sql_query("SELECT date, open, high, low, close FROM daily_bars WHERE symbol=? AND series='EQ' "
                             "AND date>? ORDER BY date LIMIT ?", con, params=[symbol, after_day[:10], n])


def _first_hit(bars: pd.DataFrame, up: float, down: float) -> str | None:
    """Which level is touched first (down checked first inside a bar: the cautious reading)."""
    for b in bars.itertuples(index=False):
        if b.low <= down:
            return "down"
        if b.high >= up:
            return "up"
    return None


def _index_move(con, t, intraday: bool) -> float | None:
    if intraday:
        df = store.intraday_day(con, "NIFTY 50", datetime.fromisoformat(t["session_date"]).date())
        if df.empty:
            return None
        a = df[df["dt"] <= pd.Timestamp(t["entry_time"]).tz_localize(None)]
        b = df[df["dt"] <= pd.Timestamp(t["exit_time"]).tz_localize(None)]
        if a.empty or b.empty:
            return None
        return (b["close"].iloc[-1] / a["close"].iloc[-1] - 1) * 100
    r = con.execute("SELECT (SELECT close FROM index_bars WHERE name='Nifty 50' AND date<=? ORDER BY date DESC LIMIT 1),"
                    " (SELECT close FROM index_bars WHERE name='Nifty 50' AND date<=? ORDER BY date DESC LIMIT 1)",
                    (t["entry_time"][:10], t["exit_time"][:10])).fetchone()
    return (r[1] / r[0] - 1) * 100 if r[0] and r[1] else None


def analyse_trade(con: sqlite3.Connection, t) -> dict:
    intraday = t["style"] == "intraday"
    risk = t["risk_per_unit"] or (t["entry_price"] - t["stop"])
    after = (_after_intraday(con, t["symbol"], t["session_date"], t["exit_time"]) if intraday
             else _after_daily(con, t["symbol"], t["exit_time"]))
    idx = _index_move(con, t, intraday)
    tags, detail = [], {}
    if idx is not None:
        detail["index_move_pct"] = round(idx, 2)
    detail["mfe_r"] = round((t["mfe"] or 0) / risk, 2) if risk else None
    if (t["net_pnl"] or 0) < 0:
        if t["exit_reason"] in ("stop_gap", "breakeven_gap"):
            tags.append("gap")
        if t["exit_reason"] in ("stop", "stop_gap") and len(after):
            hit = _first_hit(after, t["target"], t["exit_price"] - risk)
            detail["after_exit"] = hit
            if hit == "up":
                tags.append("stop_too_tight")
        if idx is not None and idx < (-0.3 if intraday else -1.0):
            tags.append("market")
        if risk and (t["mfe"] or 0) < 0.5 * risk:
            tags.append("wrong_direction")
        outcome, cause = "loss", (tags[0] if tags else "normal")
    else:
        outcome = "win"
        if t["exit_reason"] == "target":
            cause = "target"
        elif len(after) and risk and after["high"].max() >= t["exit_price"] + risk:
            cause = "left_money"
        else:
            cause = "small_win"
    return {"outcome": outcome, "cause": cause, "tags": tags, "detail": detail}


def analyse_missed(con: sqlite3.Connection, p) -> dict | None:
    plan = json.loads(p["plan"] or "{}")
    if p["style"] == "intraday":
        start = plan.get("signal_bar_end")
        if not start:
            return None
        bars = _after_intraday(con, p["symbol"], p["session_date"], start)
    else:
        bars = _after_daily(con, p["symbol"], p["session_date"], int(plan.get("max_days", 20)))
        bars = pd.concat([pd.read_sql_query(
            "SELECT date, open, high, low, close FROM daily_bars WHERE symbol=? AND series='EQ' AND date=?",
            con, params=[p["symbol"], p["session_date"]]), bars])
    if bars.empty:
        return None
    hit = _first_hit(bars, p["target"], p["stop"])
    return {"outcome": "missed", "cause": {"up": "would_have_won", "down": "would_have_lost"}.get(hit, "undecided"),
            "tags": [p["status"]], "detail": {"status_note": p["status_note"]}}


def run(con: sqlite3.Connection, through: str | None = None) -> int:
    """Analyse every closed trade and every expired/blocked signal not analysed yet. Safe to re-run."""
    con.execute(SCHEMA)
    now = datetime.now().isoformat(timespec="seconds")
    made = 0
    q = ("SELECT * FROM trades WHERE status='closed' AND id NOT IN (SELECT ref_id FROM postmortems WHERE kind='trade')"
         + (" AND session_date<=?" if through else ""))
    for t in con.execute(q, (through,) if through else ()).fetchall():
        r = analyse_trade(con, t)
        con.execute("INSERT OR IGNORE INTO postmortems(kind, ref_id, setup, symbol, session_date, outcome, cause, tags,"
                    " detail, created_at) VALUES ('trade',?,?,?,?,?,?,?,?,?)",
                    (t["id"], t["setup"], t["symbol"], t["session_date"] or t["entry_time"][:10], r["outcome"],
                     r["cause"], json.dumps(r["tags"]), json.dumps(r["detail"]), now))
        made += 1
    q = ("SELECT * FROM predictions WHERE status IN ('expired','blocked') AND id NOT IN "
         "(SELECT ref_id FROM postmortems WHERE kind='missed')" + (" AND session_date<=?" if through else ""))
    for p in con.execute(q, (through,) if through else ()).fetchall():
        r = analyse_missed(con, p)
        if not r or r["cause"] == "undecided":
            continue      # not enough bars yet: try again tomorrow
        con.execute("INSERT OR IGNORE INTO postmortems(kind, ref_id, setup, symbol, session_date, outcome, cause, tags,"
                    " detail, created_at) VALUES ('missed',?,?,?,?,?,?,?,?,?)",
                    (p["id"], p["setup"], p["symbol"], p["session_date"], r["outcome"], r["cause"],
                     json.dumps(r["tags"]), json.dumps(r["detail"]), now))
        made += 1
    return made


def summary(con: sqlite3.Connection) -> list[dict]:
    """Per setup: loss causes, missed winners, and a suggestion once there are enough losses."""
    con.execute(SCHEMA)
    df = pd.read_sql_query("SELECT kind, setup, outcome, cause, tags FROM postmortems", con)
    out = []
    for setup, g in df.groupby("setup"):
        losses = g[(g.kind == "trade") & (g.outcome == "loss")]
        tags = pd.Series([t for x in losses["tags"] for t in json.loads(x or "[]")]).value_counts()
        n = len(losses)
        share = {k: round(int(tags.get(k, 0)) / n * 100, 1) if n else 0.0
                 for k in ("stop_too_tight", "wrong_direction", "market", "gap")}
        missed = g[g.kind == "missed"]
        mw = int((missed["cause"] == "would_have_won").sum())
        blocked_w = int(((missed["cause"] == "would_have_won") &
                         missed["tags"].str.contains("blocked")).sum())
        if n < MIN_LOSSES:
            sug = f"collecting evidence ({n}/{MIN_LOSSES} losses)"
        else:
            s = []
            if share["stop_too_tight"] >= 35:
                s.append("stops look too tight: replay-test a 1.25x wider stop")
            if share["wrong_direction"] >= 50:
                s.append("entries are often wrong: test an extra trend or volume filter")
            if share["market"] >= 40:
                s.append("losses follow the index: test trading only when Nifty is above its VWAP / 20-day average")
            if share["gap"] >= 25:
                s.append("gaps hurt: avoid holding over results / events, or size down")
            sug = "; ".join(s) or "losses look like normal odds: no change"
        if len(missed) >= 10 and blocked_w / max(1, len(missed)) >= 0.3:
            sug += "; risk rules blocked many would-be winners: review the caps"
        out.append({"setup": setup, "trades": int((g.kind == "trade").sum()), "losses": n,
                    "loss_causes_pct": share, "left_money": int((g.cause == "left_money").sum()),
                    "missed_signals": len(missed), "missed_would_have_won": mw, "suggestion": sug})
    return out


def recent(con: sqlite3.Connection, limit: int = 50) -> list[dict]:
    con.execute(SCHEMA)
    rows = [dict(r) for r in con.execute("SELECT * FROM postmortems ORDER BY session_date DESC, id DESC LIMIT ?",
                                          (limit,))]
    for r in rows:
        r["tags"], r["detail"] = json.loads(r["tags"] or "[]"), json.loads(r["detail"] or "{}")
    return rows
