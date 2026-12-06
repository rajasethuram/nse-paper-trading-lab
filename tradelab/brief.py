"""Pre-open brief (08:45): what to watch today, from last night's data. Paper trading only."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from .config import DISCLAIMER, path
from .market import is_trading_day, market_status, next_trading_day


def _t(headers: list[str], rows: list[list]) -> str:
    if not rows:
        return "_none_\n"
    out = ["| " + " | ".join(headers) + " |", "|" + " --- |" * len(headers)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def build(con: sqlite3.Connection, d: date) -> str:
    if not is_trading_day(d):
        d = next_trading_day(d)          # weekend/holiday: brief for the next session
    ds = d.isoformat()
    last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    md = [f"# Pre-open brief — {ds}\n", f"_{DISCLAIMER}_\n",
          f"Data as of {last}. Market: {market_status()['state']}."
          + "\n"]
    idx = con.execute("SELECT name, close, prev_close FROM index_bars WHERE date=? AND name IN "
                      "('Nifty 50','Nifty Bank','India VIX') ORDER BY name", (last,)).fetchall()
    md += ["## Last close\n", _t(["Index", "Close", "Change %"],
           [[r["name"], r["close"], round((r["close"] / r["prev_close"] - 1) * 100, 2) if r["prev_close"] else None]
            for r in idx])]
    calls = con.execute("SELECT side, rank, symbol, prob, ref_close, reasons FROM daily_calls WHERE session_date=? "
                        "ORDER BY side DESC, rank", (ds,)).fetchall()
    md.append(f"## Model calls for {ds}\n")
    md.append(_t(["Side", "#", "Symbol", "Prob", "Ref close", "Why"],
                 [[r["side"], r["rank"], r["symbol"], f"{r['prob'] * 100:.1f}%", r["ref_close"],
                   " · ".join(json.loads(r["reasons"] or "[]"))[:120]] for r in calls]) if calls
              else "_No calls for today (calls are made the evening before)._\n")
    from . import news
    nw = [r for r in news.today(con, d) if r["score"]][:15]
    md += ["## In the news this morning (score: + bullish, - bearish)\n",
           _t(["Symbol", "Score", "Gap %", "Tips", "Headline / filing"],
              [[r["symbol"], f"{r['score']:+.0f}", r["gap_pct"],
                ", ".join(t["side"] for t in r["tips"]),
                (r["headlines"][0]["title"][:100] if r["headlines"] else
                 (r["filings"][0]["subject"][:100] if r["filings"] else ""))] for r in nw])]
    preds = con.execute("SELECT symbol, setup, trigger_price, stop, target, reasons FROM predictions "
                        "WHERE session_date=? AND status='pending' ORDER BY score DESC LIMIT 25", (ds,)).fetchall()
    md += ["## Setup triggers to watch (entry at open if valid)\n",
           _t(["Symbol", "Setup", "Ref", "Stop", "Target", "Why"],
              [[r["symbol"], r["setup"], r["trigger_price"], r["stop"], r["target"],
                " · ".join(json.loads(r["reasons"] or "[]"))[:120]] for r in preds])]
    op = con.execute("SELECT symbol, setup, qty, entry_price, stop, target, substr(entry_time,1,10) d FROM trades "
                     "WHERE status='open' ORDER BY entry_time").fetchall()
    md += ["## Open paper positions (stop / target)\n",
           _t(["Symbol", "Setup", "Qty", "Entry", "Stop", "Target", "Since"], [list(r) for r in op])]
    try:
        from . import fno
        desk = fno.desk(con)
        md += ["## Index options\n", _t(["Index", "Spot", "PCR", "Reading", "Max pain", "ATM IV %"],
               [[x["underlying"], x["spot"], x["pcr"], x["pcr_reading"], x["max_pain"], x.get("atm_iv")]
                for x in desk.get("indices", [])])]
    except Exception as exc:  # noqa: BLE001
        md.append(f"_F&O desk unavailable: {exc}_\n")
    ca = con.execute("SELECT symbol, ex_date, subject FROM corp_actions WHERE ex_date BETWEEN ? AND date(?, '+7 day') "
                     "ORDER BY ex_date LIMIT 30", (ds, ds)).fetchall()
    md += ["## Corporate actions in the next 7 days\n", _t(["Symbol", "Ex-date", "Action"], [list(r) for r in ca])]
    md.append("\nRules: every trade has its stop set before entry; daily loss cap stops new entries; "
              "intraday positions close by 15:15. No real orders are placed.\n")
    return "\n".join(md)


def write(con: sqlite3.Connection, d: date) -> str:
    f = path("reports_dir") / f"brief_{d.isoformat()}.md"
    f.write_text(build(con, d))
    return str(f)
