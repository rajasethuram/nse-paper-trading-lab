"""Daily report (markdown) for the owner's 2-week watch and for the phone."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from .config import DISCLAIMER, path, settings
from . import tax
from .learning import setup_stats
from .market import market_status, next_trading_day


def _table(headers: list[str], rows: list[list]) -> str:
    if not rows:
        return "_none_\n"
    out = "| " + " | ".join(headers) + " |\n| " + " | ".join("---" for _ in headers) + " |\n"
    for r in rows:
        out += "| " + " | ".join("" if v is None else str(v) for v in r) + " |\n"
    return out


def _rs(x: float | None) -> str:
    return "" if x is None else f"₹{x:,.0f}"


def build(con: sqlite3.Connection, d: date) -> str:
    ds = d.isoformat()
    cap0 = settings()["account"]["virtual_capital"]
    realised = con.execute("SELECT COALESCE(SUM(net_pnl),0) FROM trades WHERE status='closed'").fetchone()[0]
    today_net = con.execute("SELECT COALESCE(SUM(net_pnl),0), COUNT(*) FROM trades WHERE status='closed' "
                            "AND substr(exit_time,1,10)=?", (ds,)).fetchone()
    preds = con.execute("SELECT * FROM predictions WHERE session_date=? ORDER BY style, score DESC", (ds,)).fetchall()
    nxt = next_trading_day(d).isoformat()
    made_today = con.execute("SELECT * FROM predictions WHERE session_date=? ORDER BY setup, score DESC",
                             (nxt,)).fetchall()
    exits = con.execute("SELECT * FROM trades WHERE status='closed' AND substr(exit_time,1,10)=? ORDER BY exit_time",
                        (ds,)).fetchall()
    opens = con.execute("SELECT * FROM trades WHERE status='open' ORDER BY entry_time").fetchall()
    logs = con.execute("SELECT ts, level, kind, message FROM log WHERE substr(ts,1,10)=? AND level IN "
                       "('warning','error') ORDER BY ts", (ds,)).fetchall()
    ms = market_status()

    md = [f"# Paper trading report — {ds}\n",
          f"_{DISCLAIMER}_\n",
          f"Market: **{ms['state']}** {ms['reason']} · next session {ms['next_session']}\n",
          "## Account\n",
          _table(["Virtual capital", "Realised net P&L (all time)", "Equity", "Closed today", "Net today"],
                 [[_rs(cap0), _rs(realised), _rs(cap0 + realised), today_net[1], _rs(today_net[0])]]),
          f"\n## Predictions for {ds} ({len(preds)})\n",
          _table(["Symbol", "Setup", "Ref", "Stop", "Target", "Status", "Note"],
                 [[p["symbol"], p["setup"], p["trigger_price"], p["stop"], p["target"], p["status"],
                   (p["status_note"] or "")[:80]] for p in preds]),
          f"\n## Exits today ({len(exits)})\n",
          _table(["Symbol", "Setup", "Qty", "Entry", "Exit", "Reason", "Charges", "Net", "Net R", "Est. tax",
                  "Tax rule"],
                 [[t["symbol"], t["setup"], t["qty"], t["entry_price"], t["exit_price"], t["exit_reason"],
                   _rs(t["charges"]), _rs(t["net_pnl"]), t["r_net"], _rs(tx["tax_est"]), tx["tax_rule"]]
                  for t in exits for tx in [tax.estimate(t["product"], t["net_pnl"] or 0, t["entry_time"],
                                                         t["exit_time"])]]),
          f"_Tax is an estimate (rules as of {tax.AS_OF}, slab from config); losses not set off._\n",
          f"\n## Open positions ({len(opens)})\n",
          _table(["Symbol", "Setup", "Qty", "Entry", "Stop", "Target", "Since"],
                 [[t["symbol"], t["setup"], t["qty"], t["entry_price"], t["stop"], t["target"],
                   t["entry_time"][:16]] for t in opens]),
          f"\n## Predictions for the next session, {nxt} ({len(made_today)})\n",
          _table(["Symbol", "Setup", "Close", "Stop", "Target", "Score", "Why"],
                 [[p["symbol"], p["setup"], p["trigger_price"], p["stop"], p["target"], p["score"],
                   "; ".join(json.loads(p["reasons"] or "[]"))[:120]] for p in made_today[:40]]),
          ]
    stats = setup_stats(con)
    md.append("\n## Setup scorecard (closed trades, after charges)\n")
    md.append(_table(["Setup", "Trades", "Win %", "Avg net R", "Avg gross R", "Net P&L", "Max DD", "t", "Status",
                      "Last 20 avg R", "Decay", "Bad-luck DD (R)"],
                     [[r.setup, r.trades, r.win_rate, r.avg_r_net, r.avg_r_gross, _rs(r.net_pnl),
                       _rs(r.max_drawdown), r.t_stat, r.status, r.recent_r, r.decay, r.mc_dd95_r]
                      for r in stats.itertuples()] if len(stats) else []))
    from . import postmortem
    pm = [r for r in postmortem.recent(con, 200) if r["session_date"] == ds]
    md.append(f"\n## Post-mortem: why today's trades won or lost ({len(pm)})\n")
    md.append(_table(["Kind", "Symbol", "Setup", "Outcome", "Cause", "Tags", "Index move %", "Best R reached"],
                     [[r["kind"], r["symbol"], r["setup"], r["outcome"], r["cause"], ", ".join(r["tags"]),
                       r["detail"].get("index_move_pct"), r["detail"].get("mfe_r")] for r in pm]))
    md.append("\n## What the mistakes teach, per setup\n")
    md.append(_table(["Setup", "Losses", "Stop too tight %", "Wrong direction %", "Market %", "Gap %",
                      "Skipped signals that would have won", "Suggestion"],
                     [[r["setup"], r["losses"], r["loss_causes_pct"]["stop_too_tight"],
                       r["loss_causes_pct"]["wrong_direction"], r["loss_causes_pct"]["market"],
                       r["loss_causes_pct"]["gap"], f"{r['missed_would_have_won']}/{r['missed_signals']}",
                       r["suggestion"]] for r in postmortem.summary(con)]))
    from . import news
    nsc = news.scorecard(con)
    md.append("\n## News and tips: how often each source was right\n")
    md.append(_table(["Source", "Calls", "Hit rate %"], [[x["source"], x["calls"], x["hit_rate_pct"]] for x in nsc]))
    md.append(f"\n## Things that looked wrong today ({len(logs)})\n")
    md.append(_table(["Time", "Level", "Kind", "Message"],
                     [[l["ts"][11:19], l["level"], l["kind"], l["message"][:160]] for l in logs]))
    text = "\n".join(md)
    (path("reports_dir") / f"{ds}.md").write_text(text)
    return text


def short_summary(con: sqlite3.Connection, d: date) -> str:
    """Two-line summary for a phone notification."""
    ds = d.isoformat()
    net, n = con.execute("SELECT COALESCE(SUM(net_pnl),0), COUNT(*) FROM trades WHERE status='closed' "
                         "AND substr(exit_time,1,10)=?", (ds,)).fetchone()
    o = con.execute("SELECT COUNT(*) FROM trades WHERE status='open'").fetchone()[0]
    w = con.execute("SELECT COUNT(*) FROM log WHERE substr(ts,1,10)=? AND level IN ('warning','error')",
                    (ds,)).fetchone()[0]
    return f"{ds}: {n} closed, net ₹{net:,.0f}; {o} open; {w} warnings."
