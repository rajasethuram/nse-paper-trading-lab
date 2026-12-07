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


import os
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse


def _token() -> str | None:
    """LAN mode (serve --lan) requires this token; localhost-only mode needs none."""
    return os.environ.get("TRADELAB_TOKEN")


@app.middleware("http")
async def lan_guard(request: Request, call_next):
    tok = _token()
    if tok and request.client and request.client.host not in ("127.0.0.1", "::1"):
        given = request.query_params.get("t") or request.cookies.get("tl_t")
        if not given or not secrets.compare_digest(given, tok):
            return JSONResponse({"error": "token required: open the link printed by `serve --lan`"}, 401)
        if request.query_params.get("t"):
            resp = RedirectResponse(str(request.url.remove_query_params("t")))
            resp.set_cookie("tl_t", tok, httponly=True, samesite="strict", max_age=60 * 60 * 24 * 90)
            return resp
    return await call_next(request)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/manifest.json")
def manifest() -> FileResponse:
    return FileResponse(WEB / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker() -> FileResponse:
    return FileResponse(WEB / "sw.js", media_type="text/javascript")


@app.get("/icon.svg")
def icon() -> FileResponse:
    return FileResponse(WEB / "icon.svg", media_type="image/svg+xml")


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
    from . import tax
    q = "SELECT * FROM trades" + ("" if status == "all" else " WHERE status=?") + " ORDER BY entry_time DESC LIMIT ?"
    with session() as con:
        rows = _rows(con.execute(q, ((status, limit) if status != "all" else (limit,))))
    for t in rows:
        if t["status"] == "closed" and t.get("exit_time"):
            t.update(tax.estimate(t["product"], t["net_pnl"] or 0, t["entry_time"], t["exit_time"]))
    return rows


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


# ------------------------------------------------------------------ calls, profile, F&O, strategies

@app.get("/api/calls")
def calls(day: str | None = None) -> dict:
    from . import model
    with session() as con:
        day = day or con.execute("SELECT MAX(session_date) FROM daily_calls").fetchone()[0]
        rows = _rows(con.execute("SELECT * FROM daily_calls WHERE session_date=? ORDER BY side DESC, rank",
                                 (day,))) if day else []
        for r in rows:
            r["reasons"] = json.loads(r["reasons"] or "[]")
        hist = _rows(con.execute(
            "SELECT session_date, side, COUNT(*) n, SUM(hit) hits, AVG(net_pct) net FROM daily_calls "
            "WHERE hit IS NOT NULL GROUP BY session_date, side ORDER BY session_date"))
        return {"session": day, "calls": rows, "scorecard": model.calls_scorecard(con), "history": hist,
                "model": json.loads(con.execute("SELECT v FROM kv WHERE k='model_info'").fetchone()["v"])
                if con.execute("SELECT 1 FROM kv WHERE k='model_info'").fetchone() else None}


@app.get("/api/search")
def search(q: str) -> list[dict]:
    q = q.upper().strip()
    if not q:
        return []
    with session() as con:
        last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
        return _rows(con.execute(
            "SELECT symbol, close, turnover FROM daily_bars WHERE date=? AND series='EQ' AND symbol LIKE ? "
            "ORDER BY (symbol=?) DESC, turnover DESC LIMIT 12", (last, q + "%", q)))


@app.get("/api/profile/{symbol}")
def stock_profile(symbol: str, online: bool = True) -> dict:
    from . import profile
    with session() as con:
        return profile.build(con, symbol, online=online)


@app.get("/api/fno/desk")
def fno_desk(day: str | None = None) -> dict:
    from . import fno
    with session() as con:
        return fno.desk(con, day)


@app.get("/api/fno/chain/{underlying}")
def fno_chain(underlying: str, day: str | None = None) -> dict:
    from . import fno
    with session() as con:
        return fno.chain(con, underlying.upper(), day)


def _cached(con, key: str, fn):
    """Daily cache in kv for heavy research views."""
    last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    row = con.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    if row:
        v = json.loads(row["v"])
        if v.get("_as_of") == last:
            return v
    v = fn()
    v = json.loads(json.dumps(v, default=str))
    v["_as_of"] = last
    con.execute("INSERT INTO kv(k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, json.dumps(v)))
    return v


@app.get("/api/strategies")
def strategies() -> dict:
    from . import momentum, pairs
    with session() as con:
        mom = _cached(con, "view_momentum", lambda: {**momentum.research(con),
                                                    "picks_now": momentum.current_picks(con)})
        pr = _cached(con, "view_pairs", lambda: pairs.scan(con))
        return {"momentum": mom, "pairs": pr}


@app.get("/api/lab")
def lab() -> dict:
    rd = path("reports_dir") / "model_walkforward.md"
    return {"model_walkforward": rd.read_text() if rd.exists() else "Not run yet: python -m tradelab model-test"}


@app.get("/api/postmortem")
def postmortem_view() -> dict:
    from . import postmortem
    with session() as con:
        return {"summary": postmortem.summary(con), "recent": postmortem.recent(con, 60)}


@app.get("/api/news")
def news_view(day: str | None = None) -> dict:
    from datetime import date as _date
    from . import news
    with session() as con:
        news.SCHEMA and con.execute(news.SCHEMA)
        day = day or con.execute("SELECT MAX(session_date) FROM morning_news").fetchone()[0]
        return {"session": day, "rows": news.today(con, _date.fromisoformat(day)) if day else [],
                "scorecard": news.scorecard(con), "stats": news.stats(con, _date.fromisoformat(day)) if day else {}}
