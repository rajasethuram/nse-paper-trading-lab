"""Local dashboard API. Runs on 127.0.0.1 only (Mac-first, single user)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse

from .config import DISCLAIMER, path, settings
from .db import session
from .learning import setup_stats
from .market import market_status, now
from .risk import account_state

app = FastAPI(title="NSE Paper Trading Lab", docs_url=None, redoc_url=None)
WEB = Path(__file__).parent / "web"


def _rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/api/summary")
def summary() -> dict:
    today = now().date().isoformat()
    with session() as con:
        acct = account_state(con, today)
        cap0 = settings()["account"]["virtual_capital"]
        eq = pd.read_sql_query("SELECT substr(exit_time,1,10) d, SUM(net_pnl) pnl FROM trades WHERE status='closed' "
                               "GROUP BY d ORDER BY d", con)
        eq["equity"] = cap0 + eq["pnl"].cumsum()
        idx = _rows(con.execute(
            "SELECT b.* FROM index_bars b JOIN (SELECT name, MAX(date) d FROM index_bars GROUP BY name) m "
            "ON b.name=m.name AND b.date=m.d WHERE b.name IN ('Nifty 50','Nifty Bank','India VIX',"
            "'NIFTY 50','NIFTY BANK','INDIA VIX')"))
        last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
        breadth = con.execute("SELECT SUM(close>prev_close), SUM(close<prev_close), COUNT(*) FROM daily_bars "
                              "WHERE date=? AND series='EQ'", (last,)).fetchone() if last else (0, 0, 0)
        today_net = con.execute("SELECT COALESCE(SUM(net_pnl),0) FROM trades WHERE status='closed' "
                                "AND substr(exit_time,1,10)=?", (today,)).fetchone()[0]
        risk_cap = acct.capital * settings()["account"]["daily_loss_cap_pct"] / 100
        risk_used = max(0.0, -acct.today_realised) + acct.today_open_risk
        return {
            "disclaimer": DISCLAIMER, "market": market_status(),
            "account": {"start": cap0, "equity": round(acct.capital, 2), "cash_free": round(acct.cash_free, 2),
                        "open_risk": round(acct.open_risk, 2), "today_net": round(today_net, 2),
                        "risk_used_today": round(risk_used, 2), "risk_cap_today": round(risk_cap, 2),
                        "entries_today": acct.entries_today,
                        "max_entries": settings()["account"]["max_entries_per_day"]},
            "equity_curve": eq[["d", "equity"]].to_dict("records"),
            "indices": idx, "data_as_of": last,
            "breadth": {"up": breadth[0] or 0, "down": breadth[1] or 0, "total": breadth[2] or 0},
        }


@app.get("/api/predictions")
def predictions(day: str | None = None) -> list[dict]:
    with session() as con:
        if day is None:
            day = con.execute("SELECT MAX(session_date) FROM predictions").fetchone()[0] or now().date().isoformat()
        out = _rows(con.execute("SELECT * FROM predictions WHERE session_date=? ORDER BY style, score DESC", (day,)))
    for p in out:
        p["reasons"] = json.loads(p["reasons"] or "[]")
    return out


@app.get("/api/trades")
def trades(status: str = "all", limit: int = 200) -> list[dict]:
    q = "SELECT * FROM trades" + ("" if status == "all" else " WHERE status=?") + " ORDER BY entry_time DESC LIMIT ?"
    with session() as con:
        return _rows(con.execute(q, ((status, limit) if status != "all" else (limit,))))


@app.get("/api/setups")
def setups() -> list[dict]:
    with session() as con:
        s = setup_stats(con)
        return s.to_dict("records") if len(s) else []


@app.get("/api/calendar")
def calendar() -> list[dict]:
    with session() as con:
        return _rows(con.execute("SELECT substr(exit_time,1,10) d, COUNT(*) n, SUM(net_pnl) net FROM trades "
                                 "WHERE status='closed' GROUP BY d ORDER BY d"))


@app.get("/api/log")
def log_tail(limit: int = 50) -> list[dict]:
    with session() as con:
        return _rows(con.execute("SELECT ts, level, kind, message FROM log ORDER BY id DESC LIMIT ?", (limit,)))


@app.get("/api/report", response_class=PlainTextResponse)
def latest_report(day: str | None = None) -> str:
    rd = path("reports_dir")
    f = rd / f"{day}.md" if day else max(rd.glob("*.md"), default=None)
    return f.read_text() if f and f.exists() else "No report yet."
