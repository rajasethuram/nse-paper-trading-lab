"""Market-day jobs. Each job is safe to re-run: results are rebuilt from stored bars.

  eod(d)            after the close: load Bhavcopy (CM, FO, indices), fill/exit swing trades, scan for tomorrow
  live(d)           market hours: fetch 1-minute bars each minute, run intraday setups, manage intraday trades
  replay(d)         run the intraday logic on archived 1-minute bars of a past session
  report(d)         write the daily report
"""
from __future__ import annotations

import json
import sqlite3
import time as _time
from datetime import date, datetime, timedelta

import pandas as pd

from . import learning, paper, report as report_mod
from .data import bhavcopy, nse_chart, store
from .db import log, session
from .market import (flat_by, is_trading_day, next_trading_day, now, previous_trading_day,
                     save_holidays, session_state)
from .setups import intraday as intra
from .setups import swing

SWING_TOP_N = 10            # predictions per session, best scores first, per setup
INTRADAY_WATCH = 40         # most liquid F&O stocks watched live
INDEXES = ["NIFTY 50", "NIFTY BANK"]


# ---------------------------------------------------------------- data loading

def load_eod(con: sqlite3.Connection, d: date, with_fo: bool = True) -> bool:
    try:
        n = store.save_daily(con, bhavcopy.load_cm(d))
    except bhavcopy.NotPublished:
        log(con, "warning", "data", f"CM bhavcopy for {d} not published (holiday or too early)")
        return False
    except Exception as exc:  # noqa: BLE001
        log(con, "error", "data", f"CM bhavcopy {d} failed: {exc}")
        return False
    msg = [f"CM {n} rows"]
    for name, loader, saver in (("FO", bhavcopy.load_fo, store.save_fo),
                                ("indices", bhavcopy.load_index_close, store.save_index)):
        if name == "FO" and not with_fo:
            continue
        try:
            msg.append(f"{name} {saver(con, loader(d))} rows")
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "data", f"{name} file for {d} failed: {exc}")
    log(con, "info", "data", f"EOD {d}: " + ", ".join(msg))
    return True


def backfill(days: int = 300, fo_days: int = 5) -> None:
    """Load the last `days` trading sessions (needed: 210+ for SMA200 warm-up)."""
    d = previous_trading_day(now().date() + timedelta(days=1))
    if now().time() < datetime.strptime("18:30", "%H:%M").time() and d == now().date():
        d = previous_trading_day(d)
    loaded = 0
    with session() as con:
        have = set(store.daily_dates(con))
        k = 0
        while loaded < days and k < days * 2:
            k += 1
            if d.isoformat() not in have:
                ok = load_eod(con, d, with_fo=loaded < fo_days)
                con.commit()
                if ok:
                    print(f"loaded {d}")
            loaded += 1
            d = previous_trading_day(d)


def refresh_holidays() -> bool:
    from .data.nse_http import shared
    try:
        r = shared().get("https://www.nseindia.com/api/holiday-master?type=trading", api=True,
                         headers={"Referer": "https://www.nseindia.com/resources/exchange-communication-holidays"})
        cm = r.json().get("CM", [])
        dates = [datetime.strptime(x["tradingDate"], "%d-%b-%Y").date().isoformat() for x in cm]
        if dates:
            save_holidays(dates, "nse holiday-master API")
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


# ---------------------------------------------------------------- swing

def swing_manage(con: sqlite3.Connection, d: date) -> None:
    ds = d.isoformat()
    has_bars = con.execute("SELECT COUNT(*) FROM daily_bars WHERE date=?", (ds,)).fetchone()[0] > 0
    # 1) fill predictions made for this session at today's open, best-ranked of each setup first (round-robin),
    #    so the 5-entries-a-day cap does not hand every slot to one setup
    pend = con.execute("SELECT * FROM predictions WHERE style='swing' AND status='pending' AND session_date<=? "
                       "ORDER BY setup, score DESC", (ds,)).fetchall()
    ranked: dict[str, list] = {}
    for p in pend:
        ranked.setdefault(p["setup"], []).append(p)
    order = [lst[i] for i in range(max((len(v) for v in ranked.values()), default=0))
             for lst in ranked.values() if i < len(lst)]
    for p in order:
        bar = con.execute("SELECT open, series FROM daily_bars WHERE symbol=? AND date=?", (p["symbol"], ds)).fetchone()
        if not has_bars:
            continue
        if bar is None or p["session_date"] < ds:
            con.execute("UPDATE predictions SET status='expired', status_note=? WHERE id=?",
                        ("no trade on the planned session" if bar is None else "missed session", p["id"]))
            continue
        paper.open_trade(con, p, f"{ds}T09:15:00", float(bar["open"]), ds, series=bar["series"] or "EQ",
                         data_source="bhavcopy open")
    # 2) walk open swing trades through today's bar
    for t in con.execute("SELECT * FROM trades WHERE style='swing' AND status='open'").fetchall():
        hist = store.daily_history(con, t["symbol"], 400)
        if hist.empty:
            continue
        entry_day = t["entry_time"][:10]
        hist["sma5"] = hist["close"].rolling(5).mean()
        after = hist[(hist["date"] >= entry_day) & (hist["date"] <= ds)].reset_index(drop=True)
        ex = paper.daily_exit(t, after[["date", "open", "high", "low", "close"]], after["sma5"])
        if ex:
            paper.close_trade(con, t, f"{ex['date']}T15:30:00", float(ex["price"]), ex["reason"],
                              round(ex["mae"], 2), round(ex["mfe"], 2))


def swing_scan(con: sqlite3.Connection, d: date) -> int:
    start = (d - timedelta(days=420)).isoformat()
    panel = store.daily_panel(con, start, d.isoformat(), series=("EQ",))
    if panel.empty:
        return 0
    last = panel.groupby("symbol")["date"].transform("max")
    panel = panel[last == d.isoformat()]  # only symbols that traded today
    signals = swing.scan_panel(panel)
    nxt = next_trading_day(d).isoformat()
    made = 0
    by_setup: dict[str, list] = {}
    for s in signals:
        by_setup.setdefault(s.setup, []).append(s)
    for setup, sigs in by_setup.items():
        if not learning.is_enabled(con, setup):
            log(con, "info", "learning", f"{setup} is disabled by the scorecard; {len(sigs)} signals skipped")
            continue
        for s in sorted(sigs, key=lambda x: x.score, reverse=True)[:SWING_TOP_N]:
            if paper.record_prediction(con, s, nxt, nxt, "bhavcopy"):
                made += 1
    log(con, "info", "scan", f"swing scan {d}: {len(signals)} signals, {made} predictions for {nxt}")
    return made


def eod(d: date | None = None) -> None:
    d = d or now().date()
    with session() as con:
        if not is_trading_day(d):
            log(con, "info", "eod", f"{d} is not a trading day")
            return
        if not load_eod(con, d):
            return
        swing_manage(con, d)
        changes = learning.update_statuses(con)
        for k, (old, new) in changes.items():
            log(con, "info", "learning", f"{k}: {old} -> {new}")
        swing_scan(con, d)
        report_mod.build(con, d)


# ---------------------------------------------------------------- intraday

def watchlist(con: sqlite3.Connection, n: int = INTRADAY_WATCH) -> list[str]:
    last = store.latest_date(con)
    if not last:
        return []
    fo = store.fo_underlyings(con)
    start = (date.fromisoformat(last) - timedelta(days=40)).isoformat()
    rows = con.execute("SELECT symbol, AVG(turnover) t FROM daily_bars WHERE date>=? AND series='EQ' "
                       "GROUP BY symbol ORDER BY t DESC", (start,)).fetchall()
    syms = [r["symbol"] for r in rows if not fo or r["symbol"] in fo]
    return syms[:n]


def _bars_df(con: sqlite3.Connection, symbol: str, d: date) -> pd.DataFrame:
    df = store.intraday_day(con, symbol, d)
    if df.empty:
        return df
    t = df["dt"].dt.time
    return df[(t >= datetime.strptime("09:15", "%H:%M").time()) & (t < datetime.strptime("15:30", "%H:%M").time())
              ].reset_index(drop=True)


def intraday_step(con: sqlite3.Connection, d: date, symbols: list[str], session_complete: bool) -> None:
    ds = d.isoformat()
    nifty = _bars_df(con, "NIFTY 50", d)
    cas = store.fo_underlyings(con)
    for sym in symbols:
        bars = _bars_df(con, sym, d)
        if bars.empty:
            continue
        sigs = []
        if learning.is_enabled(con, "intra_orb15"):
            sigs.append(intra.orb15(sym, bars))
        if learning.is_enabled(con, "intra_vwap_pb"):
            sigs.append(intra.vwap_pullback(sym, bars, nifty))
        for s in filter(None, sigs):
            paper.record_prediction(con, s, ds, ds, "nse_chart 1m")
        # fill pending predictions at the open of the first 1-minute bar after the signal bar ends
        for p in con.execute("SELECT * FROM predictions WHERE style='intraday' AND status='pending' "
                             "AND session_date=? AND symbol=?", (ds, sym)).fetchall():
            end = pd.Timestamp(json.loads(p["plan"])["signal_bar_end"])
            nxt = bars[bars["dt"] >= end]
            if len(nxt):
                b = nxt.iloc[0]
                paper.open_trade(con, p, b["dt"].isoformat(), float(b["open"]), ds, data_source="nse_chart 1m")
            elif session_complete:
                con.execute("UPDATE predictions SET status='expired', status_note='no bar after signal' WHERE id=?",
                            (p["id"],))
        # manage open intraday trades
        fb = pd.Timestamp(datetime.combine(d, flat_by(sym in cas)))
        for t in con.execute("SELECT * FROM trades WHERE style='intraday' AND status='open' AND symbol=? "
                             "AND session_date=?", (sym, ds)).fetchall():
            ex = paper.intraday_exit(t, bars, fb, session_complete)
            if ex:
                paper.close_trade(con, t, pd.Timestamp(ex["time"]).isoformat(), float(ex["price"]), ex["reason"],
                                  round(ex["mae"], 2), round(ex["mfe"], 2))
    if session_complete:
        for t in con.execute("SELECT * FROM trades WHERE style='intraday' AND status='open' AND session_date=?",
                             (ds,)).fetchall():
            log(con, "warning", "intraday", f"{t['symbol']} intraday trade left open with no bars; closed at entry")
            paper.close_trade(con, t, f"{ds}T15:30:00", t["entry_price"], "no_data", flags=["no_data"])


def fetch_bars(con: sqlite3.Connection, d: date, symbols: list[str]) -> int:
    ok = 0
    for sym in symbols:
        try:
            bars = nse_chart.candles(sym, d)
            store.save_intraday(con, sym, bars, "nse_chart")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "data", f"1-minute bars for {sym} failed: {exc}")
    con.commit()
    return ok


def live(d: date | None = None, poll_seconds: int = 60) -> None:
    d = d or now().date()
    with session() as con:
        if not is_trading_day(d):
            log(con, "info", "live", f"{d} is not a trading day")
            return
        syms = watchlist(con)
        if not syms:
            log(con, "error", "live", "no watchlist: run backfill first")
            return
        log(con, "info", "live", f"live loop started for {len(syms)} symbols")
        con.commit()
        while session_state() in ("pre_open", "open"):
            t0 = _time.monotonic()
            if session_state() == "open":
                fetch_bars(con, d, INDEXES + syms)
                intraday_step(con, d, syms, session_complete=False)
                con.commit()
            _time.sleep(max(5, poll_seconds - (_time.monotonic() - t0)))
        fetch_bars(con, d, INDEXES + syms)
        intraday_step(con, d, syms, session_complete=True)
        log(con, "info", "live", "live loop finished")
        report_mod.build(con, d)


def archive(d: date | None = None) -> None:
    """Save today's 1-minute bars for the watchlist and indices (run after the close)."""
    d = d or now().date()
    with session() as con:
        syms = INDEXES + ["INDIA VIX"] + watchlist(con)
        n = fetch_bars(con, d, syms)
        log(con, "info", "archive", f"archived 1-minute bars for {n}/{len(syms)} symbols on {d}")


def replay(d: date) -> None:
    with session() as con:
        syms = [r[0] for r in con.execute(
            "SELECT DISTINCT symbol FROM intraday_bars WHERE ts BETWEEN ? AND ?",
            (int(pd.Timestamp(d.isoformat()).timestamp()), int(pd.Timestamp(d.isoformat()).timestamp()) + 86399))
            if r[0] not in INDEXES + ["INDIA VIX"]]
        intraday_step(con, d, syms, session_complete=True)
        report_mod.build(con, d)


def report(d: date | None = None) -> str:
    d = d or now().date()
    with session() as con:
        return report_mod.build(con, d)
