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


def learn(rows: list[dict], col: str = "fixed") -> list[dict]:
    """Mistake patterns from past trades."""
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
    tg = set(tags(r))
    for m in mistakes:
        if set(m["pair"]) <= tg:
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
