"""Plain-English questions about the paper-trading data, answered locally (rules, no outside AI service).

answer(con, q) returns {"kind", "title", "lines": [str], "symbol"?, "go"?, "cards"?: [trade dicts]}.
Lines are plain text; the page escapes them and turns **x** into bold.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from .viz import skip_group

PAGES = {"chart": "#chart", "map": "#map", "heat": "#map", "replay": "#replay", "bubble": "#home", "swing": "#swing",
         "day trade": "#intraday", "intraday": "#intraday", "news": "#news", "lab": "#lab", "test": "#lab",
         "f&o": "#fno", "option": "#fno", "report": "#journal", "history": "#trades", "guess": "#calls"}
SETUP_NAMES = {"intra_brain_short": "Day-trade brain (sell first)", "intra_orb15": "Opening-range breakout", "intra_vwap_pb": "Bounce off day's average price",
               "intra_candle_sr": "Candle at support", "swing_breakout20": "20-day high breakout",
               "swing_ema20_pullback": "Dip to 20-day average", "swing_rsi2_dip": "Short dip in uptrend",
               "swing_rsi_regime": "RSI trend filter", "swing_ma_cross_5_20": "5/20-day average cross",
               "swing_candle_confluence": "Candle pattern + trend", "swing_bb_squeeze": "Quiet-then-breakout (squeeze)",
               "swing_triple_ema_4_9_18": "Three averages lined up"}
EXAMPLES = ["how did I do today", "best trade this week", "worst trade this month", "what am I holding",
            "why was HDFCAMC skipped", "KFINTECH", "how is the market", "which method works best", "open the heat map"]


def rs(x: float | None) -> str:
    if x is None:
        return "—"
    s = f"{abs(x):,.2f}".rstrip("0").rstrip(".")
    return ("−₹" if x < 0 else "₹") + s


def _last_day(con) -> str | None:
    return con.execute("SELECT MAX(session_date) FROM trades").fetchone()[0]


def _symbol(con, q: str) -> str | None:
    words = re.findall(r"[A-Za-z0-9&\-]{2,}", q)
    stop = {"how", "did", "do", "the", "was", "why", "what", "is", "are", "today", "week", "month", "best", "worst", "trade",
            "trades", "open", "show", "me", "my", "and", "for", "on", "of", "it", "in", "market", "skipped", "about", "tell",
            "holding", "nifty", "map", "chart", "replay", "news", "lab", "this", "ever", "win", "rate", "method"}
    for w in sorted(words, key=len, reverse=True):
        if w.lower() in stop:
            continue
        r = con.execute("SELECT symbol FROM daily_bars WHERE symbol=? LIMIT 1", (w.upper(),)).fetchone()
        if r:
            return r[0]
    return None


def _trade_line(t) -> str:
    name = SETUP_NAMES.get(t["setup"], t["setup"])
    when = (t["entry_time"] or "")[:10]
    return f"**{t['symbol']}** ({name}, {when}): {rs(t['net_pnl'])}"


def _period(q: str) -> tuple[str, str]:
    today = date.today()
    if "today" in q:
        return "today", today.isoformat()
    if "month" in q:
        return "this month", (today - timedelta(days=31)).isoformat()
    if "ever" in q or "all" in q:
        return "so far", "2000-01-01"
    return "this week", (today - timedelta(days=7)).isoformat()


def answer(con: sqlite3.Connection, q: str) -> dict:
    ql = q.lower().strip()
    if not ql:
        return {"kind": "help", "title": "Ask me about your trades", "lines": ["Try one of these:"], "examples": EXAMPLES}

    for k, h in PAGES.items():
        if re.search(rf"\b(open|go to|show)\b.*{re.escape(k)}", ql):
            return {"kind": "nav", "title": f"Opening {k}", "lines": [], "go": h}

    sym = _symbol(con, q)
    if sym:
        return _stock(con, sym, ql)

    if re.search(r"method|setup|strategy|works|win rate", ql):
        rows = con.execute("SELECT setup, COUNT(*) n, SUM(net_pnl>0) w, SUM(net_pnl) p FROM trades WHERE status='closed' "
                           "GROUP BY setup ORDER BY p DESC").fetchall()
        lines = [f"**{SETUP_NAMES.get(r['setup'], r['setup'])}**: {r['n']} trades, {r['w'] / r['n'] * 100:.0f}% won, total {rs(r['p'])}"
                 for r in rows]
        return {"kind": "list", "title": "Buy methods, best to worst (after charges)", "lines": lines}

    if re.search(r"\b(best|worst|biggest|top)\b", ql):
        label, since = _period(ql)
        worst = "worst" in ql
        rows = con.execute("SELECT * FROM trades WHERE status='closed' AND session_date>=? ORDER BY net_pnl "
                           + ("ASC" if worst else "DESC") + " LIMIT 5", (since,)).fetchall()
        if not rows:
            return {"kind": "list", "title": f"No finished trades {label}", "lines": []}
        top = rows[0]
        return {"kind": "list", "title": f"{'Worst' if worst else 'Best'} trades {label}",
                "lines": [_trade_line(t) for t in rows], "symbol": top["symbol"], "cards": [dict(t) for t in rows[:3]]}

    if re.search(r"hold|open position|own|positions", ql):
        rows = con.execute("SELECT * FROM trades WHERE status='open' ORDER BY entry_time").fetchall()
        lines = [f"**{t['symbol']}** bought {t['entry_time'][:10]} at {rs(t['entry_price'])}; stop {rs(t['stop'])}, target {rs(t['target'])}"
                 for t in rows]
        return {"kind": "list", "title": f"Holding {len(rows)} stock{'s' if len(rows) != 1 else ''}", "lines": lines or ["Nothing open."],
                "cards": [dict(t) for t in rows[:6]]}

    if re.search(r"market|nifty|breadth", ql):
        n = con.execute("SELECT date, close, prev_close FROM index_bars WHERE name='Nifty 50' ORDER BY date DESC LIMIT 1").fetchone()
        d = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
        up, tot = con.execute("SELECT SUM(close>prev_close), COUNT(*) FROM daily_bars WHERE date=? AND series='EQ'", (d,)).fetchone()
        lines = []
        if n:
            ch = (n["close"] / n["prev_close"] - 1) * 100
            lines.append(f"Nifty 50 {'rose' if ch >= 0 else 'fell'} **{abs(ch):.2f}%** to {n['close']:,.1f} on {n['date']}.")
        if tot:
            lines.append(f"**{up} of {tot}** stocks went up on {d} ({up / tot * 100:.0f}%).")
        return {"kind": "market", "title": "The market", "lines": lines, "symbol": "NIFTY 50", "go_label": "Open the heat map", "go": "#map"}

    if re.search(r"today|how did|profit|loss|p&l|pnl|result|yesterday", ql):
        day = _last_day(con)
        rows = con.execute("SELECT * FROM trades WHERE session_date=? ORDER BY net_pnl DESC", (day,)).fetchall()
        closed = [t for t in rows if t["net_pnl"] is not None]
        net = sum(t["net_pnl"] for t in closed)
        won = sum(1 for t in closed if t["net_pnl"] > 0)
        lines = [f"On **{day}** you {'made' if net >= 0 else 'lost'} **{rs(abs(net))}** after charges on {len(closed)} finished trades ({won} won)."]
        if closed:
            lines.append(f"Best: {_trade_line(closed[0])}.")
            lines.append(f"Worst: {_trade_line(closed[-1])}.")
        return {"kind": "list", "title": "How the day went", "lines": lines, "cards": [dict(closed[0]), dict(closed[-1])] if len(closed) > 1 else []}

    return {"kind": "help", "title": "I didn't catch that", "lines": ["I answer questions about your own trades, ideas and the market. Try:"],
            "examples": EXAMPLES}


def _stock(con, sym: str, ql: str) -> dict:
    lines = []
    b = con.execute("SELECT date, close, prev_close FROM daily_bars WHERE symbol=? ORDER BY date DESC LIMIT 1", (sym,)).fetchone()
    if b and b["prev_close"]:
        ch = (b["close"] / b["prev_close"] - 1) * 100
        lines.append(f"Last close **{rs(b['close'])}** on {b['date']} ({'+' if ch >= 0 else ''}{ch:.2f}% that day).")
    idea = con.execute("SELECT * FROM predictions WHERE symbol=? ORDER BY session_date DESC, id DESC LIMIT 1", (sym,)).fetchone()
    if idea:
        name = SETUP_NAMES.get(idea["setup"], idea["setup"])
        if idea["status"] == "blocked":
            lines.insert(0 if "why" in ql else len(lines),
                         f"Latest idea ({idea['session_date']}, {name}) was **skipped: {skip_group(idea['status_note']).lower()}**. Rule said: {idea['status_note']}.")
        elif idea["status"] == "triggered":
            lines.append(f"Latest idea ({idea['session_date']}, {name}) was **bought**.")
        else:
            lines.append(f"Latest idea ({idea['session_date']}, {name}) is **waiting** for price {rs(idea['trigger_price'])}.")
    trades = con.execute("SELECT * FROM trades WHERE symbol=? ORDER BY entry_time DESC", (sym,)).fetchall()
    if trades:
        tot = sum(t["net_pnl"] or 0 for t in trades)
        lines.append(f"The system traded it **{len(trades)}** time{'s' if len(trades) > 1 else ''}, total {rs(tot)} after charges.")
    elif not idea:
        lines.append("The system has never had an idea or trade on it.")
    return {"kind": "stock", "title": sym, "lines": lines, "symbol": sym, "cards": [dict(t) for t in trades[:3]], "go": f"#chart/{sym}",
            "go_label": "Open full chart"}
