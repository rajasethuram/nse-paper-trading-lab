"""Command line: python -m tradelab <command>

  init                     create the database
  backfill [--days 300]    load past Bhavcopy sessions (needed once; 210+ days for SMA200)
  backfill-extras [--days] delivery % and F&O summaries for loaded days
  news [--date]            07:00 morning scan: headlines, tips, NSE filings (+ pre-open gaps after 09:08)
  brief                    pre-open brief for today (reports/brief_<date>.md)
  simulate                 break the system on purpose: past years through the real code (about 10 minutes)
  sectors                  fetch sector per F&O stock (Moneycontrol, cached 30 days)
  momentum                 Varsity momentum portfolio research (variants, DSR, PBO)
  factors                  weekly factor ranking on the top-100 liquid stocks (IC, walk-forward, DSR, PBO)
  edge                     7-year test of published portfolio rules (momentum, low volatility, trend), with timing luck
  pairs                    Varsity pair-trading scan (regression + ADF)
  holidays                 refresh NSE trading holidays
  eod [--date YYYY-MM-DD]  after-close job: load data, manage swing trades, scan for next session, report
  failover [--role laptop|phone]  start-of-day runner: trades unless the other device is alive (see failover.py)
  state-key                create/show the key that encrypts results on the public repo's state branch
  sync-in / sync-out       import / push shared state (private state repo)
  cloud-seed               write the private state store from this database (once; see cloud.py)
  cloud-picks [--date D]   before the open: the day trades and calls with reasons (prices, futures, delivery, news)
  cloud-day [--old F] [--sessions D,D]  the paper day worked out from NSE prices in an empty folder: no phone or laptop needed
  site-morning | site-live | site-evening [--date D]   fill the one website: plan before the open, live result, official books (see website.py)
  site-note --file F       texts for the website (news, reasons, lessons); site-build writes its two files again
  live [--until 12:20] the newest prices for the owner's page every minute while the market is open (see live_feed.py)
  online [--file F] [--all] [--again] everything of the website that is due now, on the free server (see online.py); online-link shows the private link
  where-money [--date]     every result split into market, industry, stock, exit, slippage and charges, with news, insiders and business of the losers
  cloud-run [--date]       evening job in a fresh cloud session: restore, eod, save, push
  live                     market-hours intraday loop (run from 09:10; exits after the close)
  archive [--date]         save 1-minute bars for the watchlist
  replay --date            rerun intraday logic on archived bars
  report [--date]          write and print the daily report
  status                   market status, account and open positions
  model-test               walk-forward test of the next-day model -> reports/model_walkforward.md
  model-train              retrain the next-day model on all history
  calls [--date]           score calls for that session and make calls for the next one
  serve [--port 8765] [--lan]  dashboard; --lan also serves your phone on the same Wi-Fi (token protected)
      dashboard at http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import os
import json
from datetime import date

from . import phone

if __name__ == "__main__" and phone.retire():         # before the rest is loaded: the phone's old jobs end by themselves
    raise SystemExit(0)

from . import engine  # noqa: E402
from .db import session  # noqa: E402
from .market import is_trading_day, market_status, now  # noqa: E402


def _d(s: str | None) -> date:
    return date.fromisoformat(s) if s else now().date()


def main() -> None:
    ap = argparse.ArgumentParser(prog="tradelab")
    ap.add_argument("cmd")
    ap.add_argument("--date")
    ap.add_argument("--days", type=int, default=300)
    ap.add_argument("--old", help="cloud-day: private file with the old open swing trades")
    ap.add_argument("--sessions", help="cloud-day: day trades of these dates only, comma separated")
    ap.add_argument("--short", default="", help="paper-now, cloud-day: the day trades written down before the open, comma separated")
    ap.add_argument("--long", default="", help="paper-now: today's swing buys, comma separated (bought at the close; SYMBOL:RUPEES for another amount than 50,000)")
    ap.add_argument("--sell", default="", help="paper-now: momentum stocks sold at the open today as SYMBOL:SHARES:YESTERDAY'S CLOSE")
    ap.add_argument("--hold", default="", help="paper-now: momentum stocks already held as SYMBOL:SHARES:YESTERDAY'S CLOSE, comma separated")
    ap.add_argument("--hold-old", default="", help="paper-now: older swing trades still open, in the same form")
    ap.add_argument("--sell-old", default="", help="paper-now: older swing trades sold at the opening price, in the same form")
    ap.add_argument("--up", default="", help="paper-now, cloud-day: the UP calls, comma separated")
    ap.add_argument("--down", default="", help="paper-now, cloud-day: the DOWN calls, comma separated")
    ap.add_argument("--file", help="site-note: the texts of one day")
    ap.add_argument("--until", help="live: stop at this time, for example 12:20")
    ap.add_argument("--all", action="store_true", help="online: build every page again")
    ap.add_argument("--again", action="store_true", help="online: book the last evening once more, after a rule was changed before the next open")
    ap.add_argument("--skip", default="", help="site-morning: stocks that are suspended today, comma separated")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--role", choices=["laptop", "phone"], help="failover runner role")
    ap.add_argument("--force", action="store_true", help="eod: run again even if today's eod is already done")
    ap.add_argument("--fo-days", type=int, default=5)
    ap.add_argument("--lan", action="store_true", help="serve on your Wi-Fi for the phone (token protected)")
    a = ap.parse_args()
    names = lambda x: [s.strip().upper() for s in x.split(",") if s.strip()]  # noqa: E731

    if a.cmd == "init":
        with session():
            pass
        print("database ready")
    elif a.cmd == "backfill":
        engine.backfill(a.days, a.fo_days)
        if a.days <= 10:                        # the daily 18:30 job, not the first big download
            from . import minutes
            with session() as con:
                print("minute prices saved:", minutes.catch_up(con))
    elif a.cmd == "backfill-extras":
        engine.backfill_extras(a.days)
    elif a.cmd == "failover":
        from . import failover
        print(failover.run(a.role, _d(a.date)))
    elif a.cmd == "state-key":
        from . import failover
        print(failover.make_key())
        print(f"(saved in {failover.key_file()}; type the same key on the phone during setup. Keep it secret.)")
    elif a.cmd == "paper-now":
        from . import live_day
        hold, old, sell, sell_old = ([(s, int(q), float(p)) for s, q, p in (x.split(":") for x in names(y))] for y in (a.hold, a.hold_old, a.sell, a.sell_old))
        print(json.dumps(live_day.run(names(a.short), names(a.long), _d(a.date) if a.date else None, hold, names(a.up), names(a.down), old, sell, sell_old),
                         indent=1, default=str))
    elif a.cmd == "cloud-day":
        from . import cloud_day
        cloud_day.main(a.old, a.sessions, {"short": names(a.short), "up": names(a.up), "down": names(a.down)})
    elif a.cmd == "cloud-picks":
        from . import cloud_day
        cloud_day.main_picks(_d(a.date) if a.date else None)
    elif a.cmd == "online":
        from . import online
        online.main(a.file, a.all, a.again)
    elif a.cmd == "live":
        from . import live_feed
        live_feed.main(a.until)
    elif a.cmd == "online-link":
        from . import online
        print(online.link())
    elif a.cmd == "online-show":
        from . import online
        for k, v in online.show(a.date).items():
            print(json.dumps({k: v}, ensure_ascii=False, default=str))
    elif a.cmd.startswith("site-"):
        from . import website
        website.main(a.cmd[5:], _d(a.date) if a.date else None, a.file, names(a.skip))
    elif a.cmd in ("cloud-seed", "cloud-run"):
        from . import cloud
        res = cloud.seed() if a.cmd == "cloud-seed" else cloud.run(_d(a.date) if a.date else None)
        print(json.dumps(res, indent=1, default=str))
    elif a.cmd == "where-money":
        from . import autopsy
        autopsy.main(a.date)
    elif a.cmd == "sync-in":
        from . import failover
        print(f"imported {failover.sync_in(_d(a.date))} rows" if failover.enabled() else "failover not configured")
        # the phone runs sync-in at 22:00 from its crontab: send the day's reviews to the phone too
        if os.environ.get("TRADELAB_RUNNER") == "phone" and now().hour >= 19 and is_trading_day(now().date()):
            from . import review
            with session() as con:
                for line in review.send(con, now().date()):
                    print(line)
    elif a.cmd == "day-replay":
        from . import day_replay
        r = day_replay.run(_d(a.date) or now().date())
        if r.get("error"):
            print(r["error"])
        else:
            print(f"{r['day']}: replay {r['replay']['trades']} trades, net {r['replay']['net']:+,.0f} "
                  f"| actual {r['actual']['trades']} trades, net {r['actual']['net']:+,.0f}")
    elif a.cmd == "review":
        from . import review
        with session() as con:
            for line in review.send(con, _d(a.date) or now().date(), weekly=True):
                print(line)
    elif a.cmd == "sync-out":
        from . import failover
        print("pushed" if failover.sync_out(_d(a.date)) else "nothing pushed (failover not configured?)")
    elif a.cmd == "pattern-book":
        from . import pattern_book as pb
        with session() as con:
            res = pb.build(con)
            con.commit()
        print(pb.write_report(res))
        print(f"verdict: {'PASS' if res['passes'] else 'not proven'}")
    elif a.cmd == "backtest-intraday":
        from . import backtest_intraday as bt
        with session() as con:
            res = bt.run(con, progress=lambda k, n, s: print(f"  {k + 1}/{n} {s}", flush=True))
            con.commit()
        print(bt.write_report(res) if "error" not in res else res["error"])
    elif a.cmd == "brain":                       # tomorrow's day-trade picks (normally made by the evening job)
        from . import day_brain
        from .market import next_trading_day
        d = _d(a.date) or now().date()
        with session() as con:
            print(json.dumps(day_brain.pick(con, d if a.date or (is_trading_day(d) and now().hour < 15)
                                            else next_trading_day(d)), indent=1))
    elif a.cmd == "brain-train":
        from . import research_brain
        with session() as con:
            print(json.dumps(research_brain.train(con, _d(a.date) if a.date else None)["runs"], indent=1))
    elif a.cmd == "news":
        from . import brief, news
        from .market import next_trading_day
        d = _d(a.date)
        d = d if is_trading_day(d) else next_trading_day(d)
        with session() as con:
            rows = news.scan(con, d)
            print(news.write_report(con, d))
            brief.write(con, d)
        for r in rows[:15]:
            print(f"{r['symbol']:<12} {r['score']:+.0f}  {r['mentions']} mentions  "
                  f"{(r['headlines'][0]['title'][:80] if r['headlines'] else (r['filings'][0]['subject'] if r['filings'] else ''))}")
        engine.brain_prepare(d)
    elif a.cmd == "brief":
        from . import brief
        with session() as con:
            f = brief.write(con, now().date())
        print(open(f).read())
    elif a.cmd == "simulate":
        from . import simulator
        simulator.main()
    elif a.cmd == "sectors":
        from .sectors import sector_of
        from .data import store
        with session() as con:
            syms = sorted(store.fo_underlyings(con))
            for i, sym in enumerate(syms):
                print(sym, sector_of(con, sym), flush=True)
                if i % 20 == 0:
                    con.commit()
    elif a.cmd == "momentum":
        from . import momentum
        with session() as con:
            res = momentum.research(con)
            momentum.save_research(con, res)
            print(json.dumps({k: v for k, v in res.items() if k != "equity_curve"}, indent=1, default=str))
    elif a.cmd == "edge":
        from . import research_edge
        with session() as con:
            res = research_edge.research(con)
            research_edge.save(con, res)
            print(json.dumps({k: v for k, v in res.items() if k != "rules"}, indent=1, default=str))
            for k, r in res.get("rules", {}).items():
                print(f"{k:18} {r['cagr_pct']:>7}%/yr  worst {r['max_dd_pct']:>7}%  beat Nifty {r['beat_nifty_years']}"
                      f"  DSR {r['dsr']}  {r['verdict']}")
    elif a.cmd == "factors":
        from . import factors
        with session() as con:
            res = factors.research(con)
            factors.save_research(con, res)
            print(json.dumps(res, indent=1, default=str))
    elif a.cmd == "pairs":
        from . import pairs
        with session() as con:
            print(json.dumps(pairs.scan(con), indent=1, default=str)[:6000])
    elif a.cmd == "holidays":
        print("refreshed" if engine.refresh_holidays() else "could not reach NSE; fallback list in use")
    elif a.cmd == "eod":
        from . import failover
        from .db import kv_get
        d = _d(a.date) or engine.now().date()
        if failover.enabled():
            failover.sync_in(d)                 # the other device may have traded, or already run today's eod
        with session() as con:
            done = kv_get(con, f"eod_done:{d.isoformat()}")
        if done and not a.force:
            print(f"eod for {d} already done by {done}; skipped (use --force to run again)")
        else:
            engine.eod(d)
            if failover.enabled():
                failover.sync_out(d, "eod")
    elif a.cmd == "live":
        engine.live()
    elif a.cmd == "archive":
        engine.archive(_d(a.date))
    elif a.cmd == "replay":
        engine.replay(_d(a.date))
    elif a.cmd == "report":
        print(engine.report(_d(a.date)))
    elif a.cmd == "status":
        from .risk import account_state
        with session() as con:
            acct = account_state(con, now().date().isoformat())
            print(json.dumps({"market": market_status(), "capital": round(acct.capital, 2),
                              "cash_free": round(acct.cash_free, 2), "open_risk": round(acct.open_risk, 2),
                              "open_symbols": sorted(acct.open_symbols)}, indent=1))
    elif a.cmd == "model-test":
        from . import model
        with session() as con:
            res = model.walk_forward(model.build_features(con))
        print(model.write_walkforward_report(res) if "error" not in res else res["error"])
    elif a.cmd == "model-train":
        from . import model
        with session() as con:
            print(model.train_latest(con))
    elif a.cmd == "calls":
        with session() as con:
            engine.model_daily(con, _d(a.date))
            rows = con.execute("SELECT session_date, side, rank, symbol, prob, ref_close FROM daily_calls "
                               "WHERE ref_date=? ORDER BY side DESC, rank", (_d(a.date).isoformat(),)).fetchall()
            for r in rows:
                print(dict(r))
    elif a.cmd == "serve":
        import secrets
        import socket
        try:
            import fastapi  # noqa: F401
            import uvicorn
        except ImportError:                      # the phone: nothing to install
            if a.lan:
                ap.error("--lan needs fastapi and uvicorn (the Wi-Fi token check)")
            from . import lite
            from .api import app
            lite.run(app, a.port)
            return
        from .config import path
        host = "127.0.0.1"
        if a.lan:
            tf = path("db").parent / "lan_token.txt"
            if not tf.exists():
                tf.write_text(secrets.token_urlsafe(24))
                tf.chmod(0o600)
            os.environ["TRADELAB_TOKEN"] = tf.read_text().strip()
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("10.255.255.255", 1))
                ip = s.getsockname()[0]
            except OSError:
                ip = "<your-mac-ip>"
            finally:
                s.close()
            host = "0.0.0.0"
            print(f"Phone (same Wi-Fi): http://{ip}:{a.port}/?t={os.environ['TRADELAB_TOKEN']}")
            print("Open it once; the token is then kept in a cookie. Add to Home Screen to install the app.")
        uvicorn.run("tradelab.api:app", host=host, port=a.port)
    else:
        ap.error(f"unknown command {a.cmd}")


if __name__ == "__main__":
    main()
