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
from .config import settings
from .db import kv_get, kv_set, log, session
from .market import (flat_by, is_trading_day, next_trading_day, now, previous_trading_day,
                     save_holidays, session_state)
from .setups import intraday as intra
from .setups import swing

SWING_TOP_N = 10            # predictions per session, best scores first, per setup
INTRADAY_WATCH = 200        # most liquid F&O stocks watched live (about the Nifty 200 by traded value)
FETCH_WORKERS = 6           # parallel 1-minute bar downloads (200 stocks in ~25 s instead of ~140 s)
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
    try:
        msg.append(f"indices {store.save_index(con, bhavcopy.load_index_close(d))} rows")
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "data", f"indices file for {d} failed: {exc}")
    msg.append(load_extras(con, d, fo_detail=with_fo))
    log(con, "info", "data", f"EOD {d}: " + ", ".join(m for m in msg if m))
    return True


def load_extras(con: sqlite3.Connection, d: date, fo_detail: bool = True) -> str:
    """Delivery % and the F&O day (summary always; strike-level detail only when fo_detail)."""
    from . import fno
    msg = []
    try:
        msg.append(f"delivery {store.save_delivery(con, bhavcopy.load_delivery(d))} rows")
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "data", f"delivery file for {d} failed: {exc}")
    try:
        fo = bhavcopy.load_fo(d)
        msg.append(f"FO summary {store.save_fo_summary(con, fno.summarize(fo, d, fno.spot_lookup(con, d)))} rows")
        if fo_detail:
            msg.append(f"FO {store.save_fo(con, fo)} rows")
            store.prune_fo_detail(con)
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "data", f"FO file for {d} failed: {exc}")
    return ", ".join(msg)


def backfill_extras(days: int = 1250, fo_detail_days: int = 30) -> None:
    """Delivery and F&O summaries for days already in daily_bars (newest first). Skips days already done."""
    with session() as con:
        dates = [date.fromisoformat(x) for x in reversed(store.daily_dates(con))][:days]
        have_dl = {r[0] for r in con.execute("SELECT DISTINCT date FROM delivery")}
        have_fo = {r[0] for r in con.execute("SELECT DISTINCT date FROM fo_summary")}
        for i, d in enumerate(dates):
            if d.isoformat() in have_dl and d.isoformat() in have_fo:
                continue
            print(d, load_extras(con, d, fo_detail=i < fo_detail_days), flush=True)
            con.commit()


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

def recheck_pending_swing(con: sqlite3.Connection, d: date) -> dict:
    """Queued swing buys made under older rules: drop switched-off methods and those failing the 4 rules,
    give the rest the trailing exit. Safe to run any time before the fill."""
    from types import SimpleNamespace
    cfg = settings().get("swing", {})
    off = set(cfg.get("disabled_setups", []))
    rows = con.execute("SELECT * FROM predictions WHERE style='swing' AND status='pending' AND session_date<=?",
                       (d.isoformat(),)).fetchall()
    if not rows:
        return {"checked": 0, "dropped": 0, "kept": 0}
    start = (d - timedelta(days=150)).isoformat()
    panel = store.daily_panel(con, start, (d - timedelta(days=1)).isoformat(), series=("EQ",))
    dropped = kept = 0
    for r in rows:
        plan = json.loads(r["plan"] or "{}")
        why = None
        if r["setup"] in off:
            why = "method switched off (failed the 2-year test)"
        else:
            sig = SimpleNamespace(symbol=r["symbol"], setup=r["setup"], target=r["target"], stop=r["stop"],
                                  ref_price=r["trigger_price"], plan=plan, reasons=json.loads(r["reasons"] or "[]"))
            if not _four_rules_ok(con, panel, sig, d):
                why = "fails the swing 4 rules"
            elif cfg.get("four_rules", False):
                con.execute("UPDATE predictions SET plan=?, reasons=? WHERE id=?",
                            (json.dumps(sig.plan, default=paper._np), json.dumps(sig.reasons), r["id"]))
        if why:
            con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?", (why, r["id"]))
            dropped += 1
        else:
            kept += 1
    log(con, "info", "rules", f"rechecked {len(rows)} queued swing buys: {dropped} dropped, {kept} kept")
    return {"checked": len(rows), "dropped": dropped, "kept": kept}


def _split_trade(con: sqlite3.Connection, t: sqlite3.Row, ds: str) -> sqlite3.Row:
    """Split / bonus since the buy: more shares, and entry, stop and target on the new price level. Each split once."""
    plan = json.loads(t["plan"] or "{}")
    done = plan.get("splits", [])
    for r in con.execute("SELECT ex_date, factor FROM corp_actions WHERE symbol=? AND ex_date>? AND ex_date<=? ORDER BY ex_date",
                         (t["symbol"], t["entry_time"][:10], ds)).fetchall():
        f = r["factor"]
        if r["ex_date"] in done or not f or not 0 < f < 1:
            continue
        done.append(r["ex_date"])
        plan["splits"] = done
        if plan.get("atr14"):
            plan["atr14"] *= f
        con.execute("UPDATE trades SET qty=CAST(ROUND(qty/?) AS INTEGER), entry_price=entry_price*?, stop=stop*?, target=target*?, "
                    "risk_per_unit=risk_per_unit*?, plan=? WHERE id=?", (f, f, f, f, f, json.dumps(plan), t["id"]))
        log(con, "info", "swing", f"{t['symbol']}: split on {r['ex_date']}, shares and prices adjusted (x{1 / f:g})")
    return con.execute("SELECT * FROM trades WHERE id=?", (t["id"],)).fetchone()


def _trusted_bars(con: sqlite3.Connection, symbol: str, hist: pd.DataFrame, ds: str) -> pd.DataFrame:
    """Bars on today's price level. A jump of more than 40% with no known split is left out until 3 sessions confirm it."""
    from .momentum_book import CONFIRM, JUMP
    split = {r["ex_date"]: r["factor"] for r in con.execute(
        "SELECT ex_date, factor FROM corp_actions WHERE symbol=? AND ex_date<=?", (symbol, ds)) if r["factor"] and 0 < r["factor"] < 1}
    keep: list = []
    cols, good, odd = ["open", "high", "low", "close"], None, 0
    for b in hist[hist["date"] <= ds].sort_values("date").to_dict("records"):
        f = split.get(b["date"])
        if f and good:
            good *= f
            for k in keep:
                k.update({c: k[c] * f for c in cols})
        odd = odd + 1 if good and abs(b["close"] / good - 1) > JUMP else 0
        if odd and odd < CONFIRM:
            continue
        good, odd = b["close"], 0
        keep.append(b)
    return pd.DataFrame(keep, columns=hist.columns)


def swing_manage(con: sqlite3.Connection, d: date) -> None:
    ds = d.isoformat()
    try:
        recheck_pending_swing(con, d)
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "rules", f"recheck of queued swing buys skipped: {exc!r}")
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
        t = _split_trade(con, t, ds)
        hist = _trusted_bars(con, t["symbol"], hist, ds)
        entry_day = t["entry_time"][:10]
        hist["sma5"] = hist["close"].rolling(5).mean()
        after = hist[(hist["date"] >= entry_day) & (hist["date"] <= ds)].reset_index(drop=True)
        ex = paper.daily_exit(t, after[["date", "open", "high", "low", "close"]], after["sma5"])
        if ex:
            paper.close_trade(con, t, f"{ex['date']}T15:30:00", float(ex["price"]), ex["reason"],
                              round(ex["mae"], 2), round(ex["mfe"], 2))


def swing_scan(con: sqlite3.Connection, d: date) -> int:
    start = (d - timedelta(days=420)).isoformat()
    from .data.corp_actions import factors, fix_prev_close
    panel = fix_prev_close(store.daily_panel(con, start, d.isoformat(), series=("EQ",)), factors(con))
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
        if setup in settings().get("swing", {}).get("disabled_setups", []):
            log(con, "info", "learning", f"{setup} is switched off (failed the 2-year test); {len(sigs)} signals skipped")
            continue
        for s in sorted(sigs, key=lambda x: x.score, reverse=True)[:SWING_TOP_N]:
            if not _four_rules_ok(con, panel, s, d):
                continue
            _attach_tradecheck(panel, s)
            if not _smart_swing_ok(con, panel, s):
                continue
            _attach_pattern(con, s)
            if paper.record_prediction(con, s, nxt, nxt, "bhavcopy"):
                made += 1
    log(con, "info", "scan", f"swing scan {d}: {len(signals)} signals, {made} predictions for {nxt}")
    return made


def _four_rules_ok(con: sqlite3.Connection, panel: pd.DataFrame, s, d: date) -> bool:
    """Swing 4 rules (passed both halves of the 2-year test). Fails -> skipped and logged; passes -> trailing exit."""
    cfg = settings().get("swing", {})
    if not cfg.get("four_rules", False):
        return True
    why = []
    move = (s.target - s.ref_price) / s.ref_price * 100
    if move < float(cfg.get("min_move_pct", 5.0)):
        why.append(f"target only {move:.1f}% away")
    n = [r[0] for r in con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date<? ORDER BY date DESC "
                                   "LIMIT 64", (d.isoformat(),))]
    if len(n) >= 50 and n[0] <= sum(n[:50]) / 50:
        why.append("Nifty below its 50-day average")
    px = panel[panel["symbol"] == s.symbol].sort_values("date")["close"].astype(float)
    if len(px) > 64 and len(n) >= 64:
        rs = (px.iloc[-1] / px.iloc[-64] - 1) - (n[0] / n[63] - 1)
        if rs <= 0:
            why.append(f"weaker than Nifty over 3 months ({rs * 100:+.1f}%)")
    if cfg.get("up_last_5_days") and len(px) > 6 and px.iloc[-1] <= px.iloc[-6]:
        why.append(f"down over the last 5 days ({(px.iloc[-1] / px.iloc[-6] - 1) * 100:+.1f}%)")
    if why:
        log(con, "info", "rules", f"{s.symbol} {s.setup}: skipped by swing 4 rules ({'; '.join(why)})")
        return False
    if s.plan.get("exit") != "trail":                  # idempotent: rechecks must not double the time limit
        s.plan["exit"] = "trail"
        s.plan["max_days"] = int(s.plan.get("max_days", 20)) * 2
    note = "passes swing rules: big move, beating Nifty, good mood, rising 5 days; winners run with a trailing stop"
    if note not in s.reasons:
        s.reasons.append(note)
    return True


def _smart_swing_ok(con: sqlite3.Connection, panel: pd.DataFrame, s) -> bool:
    """Smart predictor (only when it passed its own test): skip signals with a low chance of profit."""
    try:
        from . import smart
        r = smart.swing_live_prob(con, s, store.adjust(panel[panel["symbol"] == s.symbol]))
        if r is None:
            return True
        prob, th = r
        s.plan["smart_prob"] = round(prob, 3)
        s.reasons.append(f"smart predictor {prob:.0%} chance of profit (needs {th:.0%})")
        if prob < th:
            log(con, "info", "smart", f"{s.symbol} {s.setup}: skipped, smart predictor {prob:.0%} < {th:.0%}")
            return False
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "smart", f"{s.symbol}: smart predictor skipped ({exc!r})")
    return True


def _attach_pattern(con: sqlite3.Connection, s) -> None:
    """Only when the pattern book passed its test: add its odds to the signal's reasons (no gating)."""
    try:
        from . import pattern_book
        book = json.loads(kv_get(con, "pattern_book") or "{}")
        if not book.get("meta", {}).get("passes"):
            return
        p = pattern_book.lookup(con, s.symbol, book)
        if p.get("seen"):
            s.plan["pattern"] = {k: p.get(k) for k in ("word", "seen", "up_pct", "avg_5day_net_pct", "bullish_word")}
            s.reasons.append(f"pattern {p['word']}: up next day {p['up_pct']}% of {p['seen']} times")
    except Exception:  # noqa: BLE001
        pass


def _attach_tradecheck(panel: pd.DataFrame, s) -> None:
    """Replay this signal's stop/target (in ATR units) over the stock's own last 250 sessions."""
    from . import tradecheck
    atr = (s.plan or {}).get("atr14")
    if not atr:
        return
    try:
        g = store.adjust(panel[panel["symbol"] == s.symbol])
        s.plan["tradecheck"] = tradecheck.replay(g, (s.ref_price - s.stop) / atr, (s.target - s.ref_price) / atr,
                                                 int(s.plan.get("max_days", 20)), window=250)
        s.reasons.append(f"replay: {s.plan['tradecheck'].get('verdict')} "
                         f"(target first {s.plan['tradecheck'].get('target_first_pct')}%)")
    except Exception:  # noqa: BLE001
        pass


def eod(d: date | None = None) -> None:
    d = d or now().date()
    with session() as con:
        if not is_trading_day(d):
            log(con, "info", "eod", f"{d} is not a trading day")
            return
        if not load_eod(con, d):
            return
        try:
            from .data import corp_actions
            corp_actions.fetch(con, d - timedelta(days=35), d + timedelta(days=30))
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "data", f"corporate actions refresh failed: {exc}")
        close_stale_intraday(con, d + timedelta(days=1))   # today's too, if the runner died before the close
        swing_manage(con, d)
        try:                                   # swing book: the rule that passed 20 years of prices (tradelab/own_strength.py)
            from . import momentum_book
            mb = momentum_book.run(con, d)
            if mb.get("enabled", True):
                f = mb["fills"]
                log(con, "warning" if mb.get("warning") else "info", "momentum",
                    f"momentum book: bought {f['bought']}, sold {f['sold']}, "
                    + "; ".join(f"half {x['half']} re-decided: +{len(x['buy'])} -{len(x['sell'])} ={len(x['keep'])}"
                                for x in mb["decisions"]) + "".join(f"; {x['why']}" for x in mb["brake"])
                    + "".join(f"; {k.replace('_', ' ')}: {', '.join(mb[k])}" for k in ("renamed", "unlisted", "no_price", "stops") if mb[k])
                    + (f" ({mb['warning']})" if mb.get("warning") else ""))
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "momentum", f"momentum book skipped: {exc!r}")
        _postmortem(con, d)
        try:                                   # big-player footprints: collected daily for future tests
            from .data import big_players
            log(con, "info", "data", "big players: " + big_players.daily(con, d))
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "data", f"big players skipped: {exc!r}")
        try:                                   # mistake book learns from today's losses
            from . import mistake_book
            mb = mistake_book.relearn(con)
            log(con, "info", "mistakes", f"mistake book relearned: {len(mb)} losing patterns blocked")
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "mistakes", f"mistake book relearn skipped: {exc!r}")
        try:
            from . import news
            news.score(con, d)
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "news", f"news scoring failed: {exc!r}")
        changes = learning.update_statuses(con)
        for k, (old, new) in changes.items():
            log(con, "info", "learning", f"{k}: {old} -> {new}")
        swing_scan(con, d)
        model_daily(con, d)
        _brain_picks(con, next_trading_day(d))
        report_mod.build(con, d)
        _maybe_backtest(con)
        try:                                   # daily intraday review (+ weekly swing review on Fridays)
            from . import review
            review.send(con, d)
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "review", f"review skipped: {exc!r}")
        try:                                   # the diary: yesterday's mistakes, what changed, tomorrow's plan
            from . import journal
            journal.write(con, d, next_trading_day(d))
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "journal", f"journal skipped: {exc!r}")
        import os
        kv_set(con, f"eod_done:{d.isoformat()}", os.environ.get("TRADELAB_RUNNER") or "this device")


def _maybe_backtest(con: sqlite3.Connection) -> None:
    """Re-run the intraday past-data test once a week (about 60 requests to Yahoo; cached)."""
    try:
        from . import backtest_intraday as bt
        last = json.loads(kv_get(con, "intraday_backtest") or "{}").get("run_at")
        every = int(settings().get("backtest", {}).get("rerun_days", 7))
        if last and datetime.fromisoformat(last) > datetime.now() - timedelta(days=every):
            return
        res = bt.run(con)
        if "error" not in res:
            bt.write_report(res)
            from . import candle_model
            cm = candle_model.train_and_test(res.get("_trades", []), res["split_date"])
            kv_set(con, "candle_model", json.dumps(cm))
            log(con, "info", "backtest", f"candle predictor: AUC {cm.get('auc')}, "
                                         f"{'switched on' if cm.get('passes') else 'off (did not pass)'}")
            from . import smart
            sm = smart.run_intraday(con, res.get("_trades", []), res["split_date"])
            log(con, "info", "backtest", f"smart intraday predictor: test PF {sm.get('kept', {}).get('pf')} vs all "
                                         f"{sm.get('all', {}).get('pf')}, {'ON' if sm.get('passes') else 'off'}")
            off = [k for k, v in res["setups"].items() if v["filtered"]["verdict"] == "fail"]
            log(con, "info", "backtest", "intraday past-data test done" + (f"; switched off: {', '.join(off)}" if off else ""))
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "backtest", f"intraday past-data test skipped: {exc!r}")
    try:                                               # smart swing predictor: retrained weekly
        from . import smart
        last = json.loads(kv_get(con, "smart_swing") or "{}").get("run_at")
        every = int(settings().get("backtest", {}).get("rerun_days", 7))
        if not last or datetime.fromisoformat(last) <= datetime.now() - timedelta(days=every):
            sm = smart.run_swing(con)
            log(con, "info", "backtest", f"smart swing predictor: test PF {sm.get('kept', {}).get('pf')} vs all "
                                         f"{sm.get('all', {}).get('pf')}, {'ON' if sm.get('passes') else 'off'}")
    except ImportError as exc:
        log(con, "info", "backtest", f"smart swing predictor runs on the Mac only ({exc.name} is not on this device)")
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "backtest", f"smart swing predictor skipped: {exc!r}")
    try:                                               # mistake book: fresh past-data trades weekly
        from . import mistake_book
        if mistake_book.needs_backtest(con):
            mistake_book.refresh_backtest_rows(con)
            log(con, "info", "mistakes", "mistake book past-data trades refreshed")
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "mistakes", f"mistake book refresh skipped: {exc!r}")
    try:                                               # pattern book: rebuilt at most weekly
        from . import pattern_book
        pb = pattern_book.maybe_rebuild(con)
        if pb:
            pattern_book.write_report(pb)
            log(con, "info", "pattern", f"pattern book rebuilt: {'PASS' if pb['passes'] else 'not proven'} "
                                        f"(5-day PF {pb['test']['five_day']['selected'].get('pf')} vs base "
                                        f"{pb['test']['five_day']['base'].get('pf')})")
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "pattern", f"pattern book skipped: {exc!r}")


def _postmortem(con: sqlite3.Connection, d: date) -> None:
    from . import postmortem
    try:
        n = postmortem.run(con, d.isoformat())
        if n:
            log(con, "info", "postmortem", f"{n} trades/signals analysed")
    except Exception as e:  # noqa: BLE001
        log(con, "error", "postmortem", f"post-mortem failed: {e!r}")


def model_daily(con: sqlite3.Connection, d: date) -> None:
    """Score today's next-day calls, then make calls for the next session. Errors are logged, not fatal."""
    from . import model
    try:
        n = model.score_calls(con, d)
        if n:
            log(con, "info", "model", f"scored {n} calls for {d}")
        model.make_calls(con, d)
    except ImportError as e:
        log(con, "info", "model", f"next-day guesses run on the Mac only ({e.name} is not on this device)")
    except Exception as e:  # noqa: BLE001
        log(con, "error", "model", f"model step failed: {e!r}")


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


def _setup_on(con: sqlite3.Connection, setup: str) -> bool:
    """The live scorecard can switch a setup off completely."""
    return learning.is_enabled(con, setup)


def _failed_backtest(con: sqlite3.Connection, setup: str) -> bool:
    """A setup that fails the past-data test still records its signals (so the post-mortem can see whether
    they would have won) but does not trade."""
    if not settings().get("backtest", {}).get("gate", True):
        return False
    from .backtest_intraday import verdict
    return verdict(con, setup) == "fail"


def _short_gate(con: sqlite3.Connection, s, bars: pd.DataFrame, nifty: pd.DataFrame, d: date) -> None:
    """Shorts use only the rules they were tested with (14 Dec 2026, 61 days): Nifty falling more than 0.1%
    since the open, stock weaker than Nifty by more than strength_margin_pct points, target at least
    min_move_pct away, plus the short side of the mistake book. The 0-100 quality score is built for buys
    (it rewards a rising daily trend), so it is not used here. A failed rule sets plan['gate_block']."""
    from . import mistake_book
    ic = settings().get("intraday", {})
    why = []
    try:
        row = mistake_book.live_row(con, s, bars, nifty, d)
        s.plan["mb_row"] = row
        margin = float(ic.get("strength_margin_pct", 0))
        fall = float(ic.get("no_buys_when_nifty_below_pct", -0.1))
        if row["stock_move"] is None or row["nifty_move"] is None:
            why.append("no price since the open to compare with Nifty")
        else:
            if row["nifty_move"] >= fall:
                why.append(f"Nifty not falling since the open ({row['nifty_move']:+.2f}%): no shorts")
            if row["nifty_move"] - row["stock_move"] <= margin:
                why.append(f"not clearly weaker than Nifty ({row['stock_move']:+.2f}% vs {row['nifty_move']:+.2f}%, "
                           f"needs {margin:.2f} points less)")
        if row["move_pct"] < float(ic.get("min_move_pct", 0)):
            why.append(f"target only {row['move_pct']:.2f}% away: too small to pay charges")
        if settings().get("mistakes", {}).get("enabled", False):
            m = mistake_book.matches(row, mistake_book.current(con))
            if m:
                why.append(f"mistake book: '{m['pattern']}' lost before ({m['win_pct']:.0f}% won of {m['trades']})")
    except Exception as exc:  # noqa: BLE001
        why.append(f"short rules could not be checked ({exc!r})")
    s.reasons += why
    if why:
        s.plan["gate_block"] = "; ".join(why)
    else:
        s.reasons.append("passes the tested short rules: Nifty falling, stock weaker, target 1%+")


def _quality_gate(con: sqlite3.Connection, s, bars: pd.DataFrame, nifty: pd.DataFrame, d: date) -> None:
    """Score the signal 0-100 (guards.quality); below the minimum it is recorded but blocked."""
    if s.direction == "SHORT":
        return _short_gate(con, s, bars, nifty, d)
    from . import guards
    from .indicators import resample_minutes
    try:
        end = pd.Timestamp((s.plan or {}).get("signal_bar_end"))
        idx_up = intra.index_above_vwap(nifty[nifty["dt"] < end]) if len(nifty) else None
        q = guards.quality(con, s, resample_minutes(bars, 5), idx_up, d)
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "quality", f"{s.symbol}: quality score skipped ({exc!r})")
        return
    try:                                               # candle predictor: only if it passed its own test
        from . import candle_model
        prob = candle_model.probability(s, bars, nifty)
        if prob is not None:
            s.plan["candle_prob"] = round(prob, 3)
            s.reasons.append(f"candle predictor {prob:.0%} chance of profit")
            if prob < 0.5:
                q["score"] = min(q["score"], q["min"] - 1)    # below the bar: recorded, not traded
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "quality", f"{s.symbol}: candle predictor skipped ({exc!r})")
    try:                                               # smart predictor: only if it passed its own test
        from . import candle_model, smart
        if smart.load("intraday") is not None:
            cf = candle_model.features(s, bars, nifty)
            op = float(bars["open"].iloc[0]) if len(bars) else None
            r = smart.probability("intraday", None if cf is None else
                                  cf + smart.intraday_context(smart.Context(con), s.symbol, d.isoformat(), op, q["score"]))
            if r is not None:
                s.plan["smart_prob"] = round(r[0], 3)
                s.reasons.append(f"smart predictor {r[0]:.0%} chance of profit (needs {r[1]:.0%})")
                if r[0] < r[1]:
                    q["score"] = min(q["score"], q["min"] - 1)    # below the bar: recorded, not traded
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "quality", f"{s.symbol}: smart predictor skipped ({exc!r})")
    try:                                               # intraday loss reducer + mistake book
        from . import mistake_book
        row = mistake_book.live_row(con, s, bars, nifty, d)
        s.plan["mb_row"] = row
        ic = settings().get("intraday", {})
        margin = float(ic.get("strength_margin_pct", 0))
        if ic.get("stronger_than_nifty") and row["stock_move"] is not None and row["nifty_move"] is not None \
                and row["stock_move"] - row["nifty_move"] <= margin:
            s.reasons.append(f"not clearly stronger than Nifty since the open ({row['stock_move']:+.2f}% vs "
                             f"{row['nifty_move']:+.2f}%, needs {margin:.2f} points more)")
            q["score"] = min(q["score"], q["min"] - 1)
        fall = ic.get("no_buys_when_nifty_below_pct")
        if fall is not None and row["nifty_move"] is not None and row["nifty_move"] < float(fall):
            s.reasons.append(f"Nifty falling since the open ({row['nifty_move']:+.2f}%): no buys")
            q["score"] = min(q["score"], q["min"] - 1)
        if row["move_pct"] < float(ic.get("min_move_pct", 0)):
            s.reasons.append(f"target only {row['move_pct']:.2f}% away: too small to pay charges")
            q["score"] = min(q["score"], q["min"] - 1)
        if settings().get("mistakes", {}).get("enabled", False):
            m = mistake_book.matches(row, mistake_book.current(con))
            if m:
                s.reasons.append(f"mistake book: '{m['pattern']}' lost before ({m['win_pct']:.0f}% won of {m['trades']})")
                q["score"] = min(q["score"], q["min"] - 1)    # recorded, not traded
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "quality", f"{s.symbol}: mistake book skipped ({exc!r})")
    s.plan["quality"] = q["score"]
    s.plan["quality_parts"] = q["parts"]
    if q["flags"]:
        s.plan["day_flags"] = q["flags"]
    s.reasons.append(f"quality {q['score']:.0f}/100 (min {q['min']:.0f})")


def intraday_step(con: sqlite3.Connection, d: date, symbols: list[str], session_complete: bool,
                  allow_new: bool = True) -> None:
    ds = d.isoformat()
    nifty = _bars_df(con, "NIFTY 50", d)
    cas = store.fo_underlyings(con)
    for sym in symbols:
        bars = _bars_df(con, sym, d)
        if bars.empty:
            continue
        sigs = []
        if not allow_new:                                  # price-feed kill switch: manage exits only
            _manage_intraday_exits(con, sym, bars, d, cas, session_complete)
            continue
        if _setup_on(con, "intra_orb15"):
            sigs.append(intra.orb15(sym, bars))
        if _setup_on(con, "intra_vwap_pb"):
            sigs.append(intra.vwap_pullback(sym, bars, nifty))
        if _setup_on(con, "intra_candle_sr"):
            pdl = con.execute("SELECT low FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                              "ORDER BY date DESC LIMIT 1", (sym, ds)).fetchone()
            sigs.append(intra.candle_support(sym, bars, pdl["low"] if pdl else None))
        k = float(settings().get("guards", {}).get("intraday_stop_atr", 0))
        ic = settings().get("intraday", {})
        if ic.get("shorts_enabled") and _setup_on(con, "short_vwap_pb"):
            sigs.append(intra.vwap_rejection_short(sym, bars, nifty, k))
        until = ic.get("entry_until")
        for s in filter(None, sigs):
            s = intra.widen_stop(s, bars, k)            # room for normal wobbles (stop-too-tight fix)
            _quality_gate(con, s, bars, nifty, d)
            pid = paper.record_prediction(con, s, ds, ds, "nse_chart 1m")
            q = (s.plan or {}).get("quality")
            minq = float(settings().get("guards", {}).get("min_quality", 60))
            late = until and pd.Timestamp(s.plan["signal_bar_end"]).strftime("%H:%M") > until
            if pid and late:
                con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                            (f"after {until}: no new intraday entries (tested: later entries lost money)", pid))
            elif pid and s.plan.get("gate_block"):
                con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                            (s.plan["gate_block"], pid))
            elif pid and _failed_backtest(con, s.setup):
                con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                            ("setup failed the past-data test (reports/intraday_backtest.md): watch only", pid))
            elif pid and q is not None and q < minq:
                con.execute("UPDATE predictions SET status='blocked', status_note=? WHERE id=?",
                            (f"quality {q:.0f}/100 below {minq:.0f}", pid))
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
        _manage_intraday_exits(con, sym, bars, d, cas, session_complete)
    if session_complete:
        for t in con.execute("SELECT * FROM trades WHERE style='intraday' AND status='open' AND session_date=?",
                             (ds,)).fetchall():
            log(con, "warning", "intraday", f"{t['symbol']} intraday trade left open with no bars; closed at entry")
            paper.close_trade(con, t, f"{ds}T15:30:00", t["entry_price"], "no_data", flags=["no_data"])


def _brain_picks(con: sqlite3.Connection, d: date, refresh: bool = False) -> dict:
    """Day-trade brain: tomorrow's (or today's) shorts, chosen from what was known before the open. {} = off or not possible."""
    from . import day_brain
    if not settings().get("intraday", {}).get("day_brain", False) or not _setup_on(con, day_brain.SETUP):
        return {}
    try:
        before = kv_get(con, f"day_brain:{d.isoformat()}")
        r = day_brain.pick(con, d, refresh)
        fresh = kv_get(con, f"day_brain:{d.isoformat()}") != before
        if r.get("error"):
            log(con, "warning", "day_brain", f"no picks for {d}: {r['error']}")
            return {}
        if fresh:
            log(con, "info", "day_brain", f"picks for {d}: " + ", ".join(s for s, _ in r["picks"][:day_brain.NAMES])
                + f" ({r['formulas']} formulas, {r.get('brain', 'prices only')})")
        return r
    except Exception as exc:  # noqa: BLE001
        log(con, "warning", "day_brain", f"picks skipped: {exc!r}")
        return {}


def brain_prepare(d: date) -> dict:
    """07:00 job: make sure everything the brain needs is here (a new phone needs about 13 months of prices), then pick.
    The evening job may have picked before NSE's futures and delivery files were out: then the picks are worked out again."""
    from . import day_brain, day_facts
    if not is_trading_day(d) or not settings().get("intraday", {}).get("day_brain", False):
        return {}
    with session() as con:
        have = [x for x in store.daily_dates(con) if x < d.isoformat()]
    if len(have) < day_brain.WINDOW or max(have) < previous_trading_day(d).isoformat():
        backfill(day_brain.WINDOW, 1)
    with session() as con:
        if day_brain.weights().get("full"):
            day_facts.prepare(con, [x for x in store.daily_dates(con) if x < d.isoformat()], d)
            con.commit()
        return _brain_picks(con, d, refresh=True)


def _brain_open(con: sqlite3.Connection, d: date, picks: dict) -> bool:
    """Sell the picks at NSE's opening price (published about 09:08). True = finished for today.

    In real life the sell order goes in before 09:08, so every pick is taken whatever its opening price is. The spare
    picks are used only when a risk limit refuses one of the first four."""
    from . import day_brain, news
    if not picks or con.execute("SELECT 1 FROM predictions WHERE setup=? AND session_date=?",
                                (day_brain.SETUP, d.isoformat())).fetchone():
        return True
    if now().strftime("%H:%M") >= "09:20":              # started late: that price was not available to us
        log(con, "warning", "day_brain", "started after 09:20: the opening price is gone, no brain trades today")
        return True
    pre = news.preopen("ALL")
    opens = {s: pre[s] for s, _ in picks["picks"] if s in pre and pre[s].get("iep")}
    if len(opens) < len(picks["picks"]) / 2:
        return False                                    # not published yet: asked again in a minute
    ds, n = d.isoformat(), 0
    for sig in day_brain.signals(d, picks["picks"], opens, "NSE opening auction"):
        if n >= day_brain.NAMES:
            break
        pid = paper.record_prediction(con, sig, ds, ds, "NSE opening auction")
        row = con.execute("SELECT * FROM predictions WHERE id=?", (pid,)).fetchone() if pid else None
        if row and paper.open_trade(con, row, f"{ds}T09:15:00", float(sig.ref_price), ds, data_source="NSE opening auction"):
            n += 1
    log(con, "info", "day_brain", f"sold {n} stocks at the opening price")
    return True


def _brain_fill_check(con: sqlite3.Connection, d: date) -> None:
    """How far the first market minutes were from our fill: the thing that decides if this method works for real."""
    from . import day_brain
    out = []
    for t in con.execute("SELECT symbol, entry_price FROM trades WHERE setup=? AND session_date=?",
                         (day_brain.SETUP, d.isoformat())).fetchall():
        b = _bars_df(con, t["symbol"], d)
        r = {"symbol": t["symbol"], "ours": t["entry_price"]}
        for hm in ("09:15", "09:16", "09:20"):
            x = b[b["dt"] == pd.Timestamp(f"{d.isoformat()} {hm}")] if not b.empty else b
            if len(x):
                r[hm] = float(x["open"].iloc[0])
        out.append(r)
    if out:
        kv_set(con, f"brain_fills:{d.isoformat()}", json.dumps(out))


def _manage_intraday_exits(con: sqlite3.Connection, sym: str, bars: pd.DataFrame, d: date, cas,
                           session_complete: bool) -> None:
    fb = pd.Timestamp(datetime.combine(d, flat_by(sym in cas)))
    for t in con.execute("SELECT * FROM trades WHERE style='intraday' AND status='open' AND symbol=? "
                         "AND session_date=?", (sym, d.isoformat())).fetchall():
        ex = paper.intraday_exit(t, bars, fb, session_complete)
        if ex:
            paper.close_trade(con, t, pd.Timestamp(ex["time"]).isoformat(), float(ex["price"]), ex["reason"],
                              round(ex["mae"], 2), round(ex["mfe"], 2))


def fetch_bars(con: sqlite3.Connection, d: date, symbols: list[str]) -> int:
    """Download in parallel threads; write to SQLite only from this thread."""
    from concurrent.futures import ThreadPoolExecutor

    def get(sym):
        try:
            return sym, nse_chart.candles(sym, d), None
        except Exception as exc:  # noqa: BLE001
            return sym, None, exc
    ok = 0
    with ThreadPoolExecutor(FETCH_WORKERS) as ex:
        for sym, bars, err in ex.map(get, symbols):
            if err is not None:
                log(con, "warning", "data", f"1-minute bars for {sym} failed: {err}")
                continue
            store.save_intraday(con, sym, bars, "nse_chart")
            ok += 1
    con.commit()
    return ok


def close_stale_intraday(con: sqlite3.Connection, d: date) -> int:
    """Close day trades left open from an EARLIER session (the runner crashed before the close).

    A day trade must never live past its own day: left open it keeps holding the intraday book's money and
    blocks every new entry. Each one is closed on its own day's prices: replayed over that day's 1-minute
    bars when we have them (stop, target or flat-by, as the live loop would have done), else at that day's
    official close, else at the entry price. All are flagged 'stale_close'. Returns how many were closed."""
    cas = store.fo_underlyings(con)
    n = 0
    for t in con.execute("SELECT * FROM trades WHERE style='intraday' AND status='open' AND session_date<?",
                         (d.isoformat(),)).fetchall():
        day = date.fromisoformat(t["session_date"])
        ex = None
        bars = _bars_df(con, t["symbol"], day)
        if not bars.empty:
            fb = pd.Timestamp(datetime.combine(day, flat_by(t["symbol"] in cas)))
            ex = paper.intraday_exit(t, bars, fb, session_complete=True)
        if ex:
            paper.close_trade(con, t, pd.Timestamp(ex["time"]).isoformat(), float(ex["price"]), ex["reason"],
                              round(ex["mae"], 2), round(ex["mfe"], 2), flags=["stale_close"])
        else:
            row = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date=?",
                              (t["symbol"], t["session_date"])).fetchone()
            price, flags = (row["close"], ["stale_close", "daily_close"]) if row else \
                (t["entry_price"], ["stale_close", "no_data"])
            paper.close_trade(con, t, f"{t['session_date']}T15:30:00", float(price), "session_end", flags=flags)
        log(con, "warning", "intraday", f"{t['symbol']}: day trade from {t['session_date']} was still open; "
                                        f"closed on that day's prices")
        n += 1
    return n


def live(d: date | None = None, poll_seconds: int = 60, tick=None) -> bool:
    """Run the intraday loop. tick(con) -> False stops early (failover lost the lease). True = session done."""
    d = d or now().date()
    with session() as con:
        if not is_trading_day(d):
            log(con, "info", "live", f"{d} is not a trading day")
            return False
        syms = watchlist(con)
        if not syms:
            log(con, "error", "live", "no watchlist: run backfill first")
            return False
        try:                                   # refresh the morning news with NSE pre-open gaps, add news stocks
            from . import news
            # always re-scan at start: the 07:00 scan runs before the 08:15 AI news file exists, and a runner
            # that starts at 09:00 would otherwise never pick it up (scan adds pre-open gaps itself after 09:08)
            news.scan(con, d)
            extra = [s for s in news.watch_symbols(con, d) if s not in syms]
            syms += extra
            if extra:
                log(con, "info", "news", f"added {len(extra)} stocks in the news to the watchlist: {', '.join(extra)}")
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "news", f"news watchlist skipped: {exc!r}")
        if close_stale_intraday(con, d):
            con.commit()
        brain = _brain_picks(con, d)                    # normally chosen last evening
        brain_done = not brain
        syms += [s for s, _ in brain.get("picks", []) if s not in syms]
        con.commit()
        log(con, "info", "live", f"live loop started for {len(syms)} symbols")
        try:
            from . import guards
            m = guards.regime(con, d)
            log(con, "info", "mood", f"market mood {m.get('label')} ({m.get('score')}/5): "
                                     f"{int(m.get('ceiling', 1) * 100)}% of the usual entries and money")
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "mood", f"market mood skipped: {exc!r}")
        con.commit()
        g = settings().get("guards", {})
        bad, paused = 0, False
        while session_state() in ("pre_open", "open"):
            t0 = _time.monotonic()
            if not brain_done and now().strftime("%H:%M") >= "09:08":
                brain_done = _brain_open(con, d, brain)
                con.commit()
            if session_state() == "open":
                ok = fetch_bars(con, d, INDEXES + syms)
                bad = bad + 1 if ok < float(g.get("feed_fail_ratio", 0.5)) * len(INDEXES + syms) else 0
                if bad >= int(g.get("feed_fail_loops", 3)) and not paused:
                    paused = True
                    log(con, "error", "killswitch", f"price feed failing ({ok}/{len(INDEXES + syms)} symbols): "
                                                    "new entries paused, exits still managed")
                    try:
                        from .failover import notify
                        notify("TradeLab", "Price feed failing: new paper entries paused")
                    except Exception:  # noqa: BLE001
                        pass
                elif paused and bad == 0:
                    paused = False
                    log(con, "info", "killswitch", "price feed back: new entries allowed again")
                intraday_step(con, d, syms, session_complete=False, allow_new=not paused)
                con.commit()
            if tick and not tick(con):
                con.commit()
                return False
            _time.sleep(max(5, poll_seconds - (_time.monotonic() - t0)))
        fetch_bars(con, d, INDEXES + syms)
        intraday_step(con, d, syms, session_complete=True)
        _brain_fill_check(con, d)
        _postmortem(con, d)
        log(con, "info", "live", "live loop finished")
        report_mod.build(con, d)
        return True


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
