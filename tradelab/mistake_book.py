"""Mistake book: learn from losing intraday trades and refuse to repeat the same losing pattern.

Every trade gets plain tags (method, time of day, gap, market direction, stock vs Nifty, volume pace, stop
width, target size). A pattern = a pair of tags. A pattern becomes a "mistake" only with evidence:
at least MIN_N past trades, won at most MAX_WIN % of them, and lost money overall (PF <= MAX_PF).
New trades that match a mistake are skipped.

Tested walk-forward: on each day the book knows only the trades before that day, exactly as it would live.
"""
from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd

MIN_N, MAX_WIN, MAX_PF, WARMUP_DAYS = 15, 25.0, 0.6, 15


def tags(r: dict) -> list[str]:
    t = [f"method={r['setup']}"]
    h = r.get("time") or "12:00"
    t.append("time=" + ("09:15-10:00" if h < "10:00" else "10:00-11:00" if h < "11:00" else
                        "11:00-13:00" if h < "13:00" else "after 13:00"))
    g = r.get("gap")
    if g is not None:
        t.append("gap=" + ("up >1%" if g > 1 else "down >1%" if g < -1 else "flat"))
    nm, sm = r.get("nifty_move"), r.get("stock_move")
    if nm is not None:
        t.append("nifty=" + ("up" if nm > 0.2 else "down" if nm < -0.2 else "flat"))
    if nm is not None and sm is not None:
        t.append("stock vs nifty=" + ("stronger" if sm > nm else "weaker"))
    v = r.get("vol_pace")
    if v is not None:
        t.append("volume=" + ("low <0.8x" if v < 0.8 else "high >1.5x" if v > 1.5 else "normal"))
    sp = r.get("stop_pct")
    if sp is not None:
        t.append("stop=" + ("tight <0.5%" if sp < 0.5 else "wide >1.2%" if sp > 1.2 else "normal"))
    mp = r.get("move_pct")
    if mp is not None:
        t.append("target=" + ("small <1%" if mp < 1 else "big"))
    return t


def _pf(p: np.ndarray):
    g, l = p[p > 0].sum(), -p[p < 0].sum()
    return float(g / l) if l > 0 else None


def _side(r: dict) -> str:
    return "short" if r.get("side") == "short" or str(r.get("setup", "")).startswith("short_") else "long"


def learn(rows: list[dict], col: str = "fixed") -> list[dict]:
    """Mistake patterns from past trades, learned separately for longs and shorts (a losing pattern for
    buys says nothing about sells: 'Nifty down' hurts a buy and helps a short)."""
    out = []
    for side in ("long", "short"):
        out += [{**m, "side": side} for m in _learn_one([r for r in rows if _side(r) == side], col)]
    return sorted(out, key=lambda x: x["net"])


def _learn_one(rows: list[dict], col: str) -> list[dict]:
    stats: dict[tuple, list] = {}
    for r in rows:
        tg = sorted(tags(r))
        for pair in combinations(tg, 2):
            stats.setdefault(pair, []).append(r[col])
    out = []
    for pair, pnl in stats.items():
        p = np.array(pnl)
        if len(p) < MIN_N:
            continue
        win, pf = (p > 0).mean() * 100, _pf(p)
        if win <= MAX_WIN and (pf is not None and pf <= MAX_PF) and p.sum() < 0:
            out.append({"pattern": " + ".join(pair), "pair": pair, "trades": len(p), "win_pct": round(win, 1),
                        "pf": round(pf, 2), "net": round(float(p.sum()), 0)})
    return sorted(out, key=lambda x: x["net"])


def matches(r: dict, mistakes: list[dict]) -> dict | None:
    tg, side = set(tags(r)), _side(r)
    for m in mistakes:
        if m.get("side", "long") == side and set(m["pair"]) <= tg:
            return m
    return None


def walk_forward(rows: list[dict], col: str = "fixed") -> dict:
    t = sorted(rows, key=lambda r: (r["date"], r.get("time") or ""))
    days = sorted({r["date"] for r in t})
    kept, skipped, base = [], [], []
    for d in days[WARMUP_DAYS:]:
        past = [r for r in t if r["date"] < d]
        book = learn(past, col)
        for r in (r for r in t if r["date"] == d):
            base.append(r[col])
            (skipped if matches(r, book) else kept).append(r[col])

    def st(p):
        p = np.array(p)
        return {"trades": int(len(p)), "win_pct": round(float((p > 0).mean() * 100), 1) if len(p) else None,
                "pf": None if _pf(p) is None else round(_pf(p), 2), "net": round(float(p.sum()), 0)}
    return {"days_tested": len(days) - WARMUP_DAYS, "all": st(base), "kept": st(kept), "skipped": st(skipped),
            "book_now": learn(t, col)[:15]}


# ------------------------------------------------------------------ live use
import json  # noqa: E402
import pickle  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402

from .db import kv_get, kv_set  # noqa: E402

ROWS_FILE = "research_intraday_rows.pkl"


def _rows_path():
    from .config import ROOT
    p = ROOT / "data" / ROWS_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def live_row(con, s, bars: pd.DataFrame, nifty: pd.DataFrame, d) -> dict:
    """The same tags the past-data test used, built from what is known at the signal bar."""
    end = pd.Timestamp((s.plan or {}).get("signal_bar_end"))
    so = bars[bars["dt"] < end] if len(bars) else bars
    ns = nifty[nifty["dt"] < end] if len(nifty) else nifty
    entry = float(s.ref_price)
    stock = (so["close"].iloc[-1] / so["open"].iloc[0] - 1) * 100 if len(so) else None
    nmove = (ns["close"].iloc[-1] / ns["open"].iloc[0] - 1) * 100 if len(ns) else None
    ds = d.isoformat()
    avgv = con.execute("SELECT AVG(volume) FROM (SELECT volume FROM daily_bars WHERE symbol=? AND series='EQ' "
                       "AND date<? ORDER BY date DESC LIMIT 20)", (s.symbol, ds)).fetchone()[0]
    mins = max(1, len(so))
    pace = float(so["volume"].sum() / (avgv * mins / 375)) if avgv and len(so) else None
    pc = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? ORDER BY date DESC "
                     "LIMIT 1", (s.symbol, ds)).fetchone()
    gap = (float(bars["open"].iloc[0]) / pc[0] - 1) * 100 if pc and pc[0] and len(bars) else None
    sign = -1 if s.direction == "SHORT" else 1           # distances measured in the trade's direction
    return {"setup": s.setup, "side": "short" if sign < 0 else "long", "time": end.strftime("%H:%M"), "gap": gap,
            "nifty_move": nmove, "stock_move": stock, "vol_pace": pace,
            "stop_pct": sign * (entry - s.stop) / entry * 100, "move_pct": sign * (s.target - entry) / entry * 100}


def _live_closed(con) -> list[dict]:
    out = []
    for r in con.execute("SELECT session_date, plan, net_pnl FROM trades WHERE style='intraday' AND status='closed'"):
        row = json.loads(r["plan"] or "{}").get("mb_row")
        if row:
            out.append({**row, "date": r["session_date"], "fixed": float(r["net_pnl"] or 0)})
    return out


def relearn(con) -> list[dict]:
    """Past-data trades + every closed live intraday trade -> today's mistake list (run every evening)."""
    rows = []
    try:
        rows = pickle.load(open(_rows_path(), "rb"))
    except Exception:  # noqa: BLE001
        pass
    live = _live_closed(con)
    book = learn(rows + live)
    if not rows:                     # phone: no past-data file - keep the patterns synced from the laptop
        old = json.loads(kv_get(con, "mistake_book") or "{}").get("mistakes", [])
        have = {tuple(m["pair"]) for m in book}
        book += [{**m, "pair": tuple(m["pair"])} for m in old if tuple(m["pair"]) not in have]
    kv_set(con, "mistake_book", json.dumps({"run_at": datetime.now().isoformat(timespec="seconds"),
                                            "past_trades": len(rows), "live_trades": len(live),
                                            "mistakes": [{k: v for k, v in m.items()} for m in book]}))
    return book


def current(con) -> list[dict]:
    raw = kv_get(con, "mistake_book")
    if not raw:
        return relearn(con)
    return [{**m, "pair": tuple(m["pair"])} for m in json.loads(raw).get("mistakes", [])]


def needs_backtest(con, every_days: int = 7) -> bool:
    raw = kv_get(con, "mistake_rows_at")
    return not raw or datetime.fromisoformat(raw) < datetime.now() - timedelta(days=every_days)


def refresh_backtest_rows(con) -> None:
    from . import research_ideas
    r = research_ideas.intraday(con)
    if r.get("_rows"):
        pickle.dump(r["_rows"], open(_rows_path(), "wb"))
        kv_set(con, "mistake_rows_at", datetime.now().isoformat(timespec="seconds"))
        relearn(con)
