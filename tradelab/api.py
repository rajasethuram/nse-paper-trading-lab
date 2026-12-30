"""Local dashboard API. Runs on 127.0.0.1 only (Mac-first, single user)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd

try:
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
except ImportError:                              # the phone: same site on the standard library
    from .lite import FastAPI, FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Request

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


@app.get("/vendor/lightweight-charts.js")
def chart_lib() -> FileResponse:
    return FileResponse(WEB / "vendor" / "lightweight-charts.standalone.production.js", media_type="text/javascript")


@app.get("/api/chart/{symbol}")
def chart_view(symbol: str, tf: str = "1d", days: int = 5, day: str | None = None) -> dict:
    from . import chart
    if tf not in ("1d", *chart.TF_SECONDS):
        tf = "1d"
    with session() as con:
        return chart.build(con, symbol, tf, max(1, min(days, 30)), day)


@app.get("/api/map")
def map_view(period: str = "1d") -> dict:
    from . import viz
    with session() as con:
        return viz.market_map(con, period)


@app.get("/api/market-day")
def market_day_view(day: str) -> dict:
    from . import viz
    with session() as con:
        return viz.market_day(con, day)


@app.get("/api/swing-timeline")
def swing_timeline_view() -> dict:
    from . import viz
    with session() as con:
        return viz.swing_timeline(con)


@app.get("/api/replay-day")
def replay_day_view(day: str | None = None) -> dict:
    from . import viz
    with session() as con:
        return viz.replay(con, day)


@app.get("/api/ideas")
def ideas_view(day: str | None = None) -> dict:
    from . import viz
    with session() as con:
        return viz.ideas(con, day)


@app.get("/api/ask")
def ask_view(q: str = "") -> dict:
    from . import ask
    with session() as con:
        return ask.answer(con, q[:200])


@app.get("/api/quotes")
def quotes_view(s: str) -> dict:
    from . import chart
    syms = [x.strip().upper() for x in s.split(",") if x.strip()][:60]
    with session() as con:
        return chart.quotes(con, syms)


@app.get("/icon.svg")
def icon() -> FileResponse:
    return FileResponse(WEB / "icon.svg", media_type="image/svg+xml")


_LIVE: dict = {"t": 0.0, "data": None}
_REPLAY: dict = {}


def _replay_for(con, p: dict) -> dict | None:
    """Time machine for one swing signal: same stop/target (in ATR units) replayed on the stock's last 250 days.
    Computed on read from daily bars, so the phone's state sync can never overwrite it. Cached per signal."""
    if p["style"] != "swing" or not p.get("trigger_price") or not p.get("stop"):
        return None
    key = (p["id"], p["trigger_price"], p["stop"], p["target"])
    if key in _REPLAY:
        return _REPLAY[key]
    from . import indicators as ind
    from . import tradecheck
    from .data import store
    out = None
    try:
        d = pd.read_sql_query("SELECT * FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? ORDER BY date",
                              con, params=[p["symbol"], p["session_date"]])
        if len(d) > 60:
            g = store.adjust(d)
            plan = json.loads(p.get("plan") or "{}")
            atr = plan.get("atr14") or float(ind.atr(g).iloc[-1])
            if atr and atr > 0:
                r = tradecheck.replay(g, (p["trigger_price"] - p["stop"]) / atr, (p["target"] - p["trigger_price"]) / atr,
                                      int(plan.get("max_days", 20)), window=250)
                out = {k: r.get(k) for k in ("target_first_pct", "stop_first_pct", "avg_r_net", "breakeven_win_pct",
                                             "verdict")}
    except Exception:  # noqa: BLE001
        out = None
    _REPLAY[key] = out
    return out


@app.get("/api/live")
def live_view() -> dict:
    """Live panel: who is trading (lease), live indices, and today's signals at the live price. Cached 60 s."""
    import time as _t
    from concurrent.futures import ThreadPoolExecutor
    if _LIVE["data"] and _t.time() - _LIVE["t"] < 60:
        return _LIVE["data"]
    from . import failover
    from .data import nse_chart
    d = now().date()
    runner = None
    try:
        lease = failover.read_lease(d) if failover.enabled() else None
        if lease:
            hb = pd.Timestamp(lease["heartbeat"])
            age = (pd.Timestamp(now()) - hb).total_seconds() / 60
            runner = {"runner": lease["runner"], "heartbeat": lease["heartbeat"][11:16], "age_min": round(age, 1),
                      "alive": age <= failover.cfg()["stale_minutes"]}
    except Exception:  # noqa: BLE001
        runner = None
    with session() as con:
        preds = _rows(con.execute("SELECT id, session_date, symbol, style, setup, trigger_price, stop, target, status, "
                                  "status_note, plan FROM predictions WHERE session_date=? ORDER BY status, setup",
                                  (d.isoformat(),)))
        for p in preds:
            p["replay"] = _replay_for(con, p)
            p.pop("plan", None)
        prev = {r["name"].upper(): r["close"] for r in con.execute(
            "SELECT b.name, b.close FROM index_bars b JOIN (SELECT name, MAX(date) d FROM index_bars WHERE date<? "
            "GROUP BY name) m ON b.name=m.name AND b.date=m.d", (d.isoformat(),))}
    names = ["NIFTY 50", "NIFTY BANK", "INDIA VIX"]
    syms = sorted({p["symbol"] for p in preds})[:40]
    is_open = market_status().get("is_open")

    def q(sym):
        try:
            if not is_open:
                return sym, None
            bars = nse_chart.regular_session(nse_chart.candles(sym, d))
            return sym, ({"open": bars[0]["open"], "ltp": bars[-1]["close"]} if bars else None)
        except Exception:  # noqa: BLE001
            return sym, None
    with ThreadPoolExecutor(8) as ex:
        px = dict(ex.map(q, names + syms))
    idx = []
    for n in names:
        p = px.get(n)
        pc = prev.get(n)
        idx.append({"name": n, "ltp": p and p["ltp"],
                    "chg_pct": round((p["ltp"] / pc - 1) * 100, 2) if p and pc else None})
    for p in preds:
        x = px.get(p["symbol"])
        p["open_today"], p["ltp"] = (x["open"], x["ltp"]) if x else (None, None)
        ref = p["open_today"] if p["style"] == "swing" else p["trigger_price"]
        p["move_pct"] = round((p["ltp"] / ref - 1) * 100, 2) if x and ref else None
        p["hit"] = ("target" if x and p["ltp"] >= p["target"] else "stop" if x and p["ltp"] <= p["stop"] else None)
    out = {"time": now().strftime("%H:%M:%S"), "market_open": bool(is_open), "runner": runner,
           "indices": idx, "signals": preds}
    _LIVE.update(t=_t.time(), data=out)
    return out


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
                        "max_entries": settings()["account"]["max_entries_per_day"],
                        "intraday_entries_today": acct.intraday_entries_today,
                        "max_intraday_entries": settings()["account"].get("max_intraday_entries_per_day")},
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
def calendar(book: str | None = None) -> list[dict]:
    """Per day: closed trades and net P&L (by exit day), wins, and buys made that day (by entry day).
    book=intraday or swing limits it to that book."""
    w, args = ("AND style=?", (book,)) if book in ("intraday", "swing") else ("", ())
    with session() as con:
        closed = {r["d"]: r for r in _rows(con.execute(
            "SELECT substr(exit_time,1,10) d, COUNT(*) n, SUM(net_pnl) net, SUM(net_pnl>0) wins FROM trades "
            f"WHERE status='closed' {w} GROUP BY d", args))}
        bought = {r["d"]: r["b"] for r in _rows(con.execute(
            f"SELECT substr(entry_time,1,10) d, COUNT(*) b FROM trades WHERE 1=1 {w} GROUP BY d", args))}
    days = sorted(set(closed) | set(bought))
    return [{"d": d, "n": (closed.get(d) or {}).get("n", 0), "net": (closed.get(d) or {}).get("net"),
             "wins": (closed.get(d) or {}).get("wins", 0), "bought": bought.get(d, 0)} for d in days]


@app.get("/api/day/{day}")
def day_detail(day: str) -> dict:
    """Every trade bought or sold on one day, with the day's totals."""
    with session() as con:
        rows = _rows(con.execute(
            "SELECT id, symbol, style, setup, direction, qty, entry_time, entry_price, stop, target, exit_time, exit_price, "
            "exit_reason, charges, net_pnl, status FROM trades WHERE substr(entry_time,1,10)=? "
            "OR substr(exit_time,1,10)=? ORDER BY entry_time", (day, day)))
    sold = [r for r in rows if (r["exit_time"] or "")[:10] == day]
    return {"day": day, "trades": rows, "bought": sum(1 for r in rows if r["entry_time"][:10] == day),
            "sold": len(sold), "wins": sum(1 for r in sold if (r["net_pnl"] or 0) > 0),
            "net": round(sum(r["net_pnl"] or 0 for r in sold), 2),
            "charges": round(sum(r["charges"] or 0 for r in sold), 2)}


@app.get("/api/log")
def log_tail(limit: int = 50) -> list[dict]:
    with session() as con:
        return _rows(con.execute("SELECT ts, level, kind, message FROM log ORDER BY id DESC LIMIT ?", (limit,)))


@app.get("/api/report", response_class=PlainTextResponse)
def latest_report(day: str | None = None) -> str:
    rd = path("reports_dir")
    f = rd / f"{day}.md" if day else max(rd.glob("20*.md"), default=None)   # not journal_*.md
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


@app.get("/api/results/{symbol}")
def results_view(symbol: str) -> dict:
    """Quarterly results from NSE's own XBRL filings (revenue, profit, EPS, year-on-year growth)."""
    from .data import nse_results
    try:
        return {"symbol": symbol.upper(), "quarters": nse_results.quarterly(symbol.upper())}
    except Exception as exc:  # noqa: BLE001
        return {"symbol": symbol.upper(), "quarters": [], "error": repr(exc)}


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


@app.get("/api/book/{book}")
def book_view(book: str, day: str | None = None, light: bool = False) -> dict:
    """One book (intraday or swing): account, curve, and its review (daily for intraday, weekly for swing)."""
    from . import review
    if book not in ("intraday", "swing"):
        return {"error": "book must be intraday or swing"}
    with session() as con:
        out = {"account": review.book_summary(con, book, now().date().isoformat())}
        if not light:
            out["review"] = review.intraday_day(con, day) if book == "intraday" else review.swing_week(con, day)
        con.commit()
    return out


@app.get("/api/pattern/{symbol}")
def pattern_view(symbol: str) -> dict:
    """Today's 3-candle word for a stock and what followed it in about 5 years (pattern book)."""
    from . import pattern_book
    with session() as con:
        return pattern_book.lookup(con, symbol.upper())


@app.get("/api/replay-days")
def replay_days() -> dict:
    from . import day_replay
    with session() as con:
        return {"days": day_replay.days_available(con)}


@app.get("/api/replay/{day}")
def replay_view(day: str, run: bool = False) -> dict:
    """Saved replay of a past day; run=true re-runs it with today's rules (about 30-60 seconds)."""
    from datetime import date as _d
    from . import day_replay
    from .db import kv_get
    if not run:
        with session() as con:
            raw = kv_get(con, f"day_replay_{day}")
        if raw:
            return json.loads(raw)
    return day_replay.run(_d.fromisoformat(day))


@app.get("/api/guards")
def guards_view() -> dict:
    """Market mood for today, day flags, and the intraday past-data test."""
    from . import guards
    d = now().date()
    with session() as con:
        mood = guards.regime(con, d)
        from .db import kv_get
        raw = kv_get(con, "intraday_backtest")
        con.commit()
    return {"mood": mood, "flags": guards.day_flags(d), "expiry": guards.monthly_expiry(d).isoformat(),
            "backtest": json.loads(raw) if raw else None,
            "min_quality": settings().get("guards", {}).get("min_quality", 60)}


@app.get("/api/lab")
def lab() -> dict:
    rd = path("reports_dir") / "model_walkforward.md"
    return {"model_walkforward": rd.read_text() if rd.exists() else "Not run yet: python -m tradelab model-test"}


@app.get("/api/smart")
def smart_view() -> dict:
    """Smart predictor test results for both books (weekly)."""
    from .db import kv_get
    with session() as con:
        out = {b: json.loads(kv_get(con, f"smart_{b}") or "null") for b in ("swing", "intraday")}
        con.commit()
    return out


@app.get("/api/postmortem")
def postmortem_view() -> dict:
    from . import postmortem
    with session() as con:
        return {"summary": postmortem.summary(con), "recent": postmortem.recent(con, 60)}


@app.get("/api/momentum-book")
def api_momentum_book():
    from . import momentum_book
    with session() as con:
        return {**momentum_book.view(con), "calm": momentum_book.view(con, "calm"), "long_test": momentum_book.long_test()}


@app.get("/api/where-money")
def api_where_money() -> dict:
    """Every result split into market, industry, stock, exit, slippage and charges: the last session's day trades, and swing at its close."""
    from . import autopsy
    with session() as con:
        d = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
        return autopsy.report(con, d, plan_money=autopsy.plan_money()) if d else {}


@app.get("/api/story")
def api_story() -> dict:
    from . import story
    with session() as con:
        return story.build(con)


@app.get("/api/journal")
def api_journal(day: str | None = None):
    from . import journal
    with session() as con:
        return {"journal": journal.get(con, day), "days": journal.days(con)}


@app.get("/api/news")
def news_view(day: str | None = None) -> dict:
    from datetime import date as _date
    from . import news
    with session() as con:
        news.SCHEMA and con.execute(news.SCHEMA)
        day = day or con.execute("SELECT MAX(session_date) FROM morning_news").fetchone()[0]
        return {"session": day, "rows": news.today(con, _date.fromisoformat(day)) if day else [],
                "scorecard": news.scorecard(con), "stats": news.stats(con, _date.fromisoformat(day)) if day else {}}
