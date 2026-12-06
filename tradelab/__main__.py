"""Command line: python -m tradelab <command>

  init                     create the database
  backfill [--days 300]    load past Bhavcopy sessions (needed once; 210+ days for SMA200)
  holidays                 refresh NSE trading holidays
  eod [--date YYYY-MM-DD]  after-close job: load data, manage swing trades, scan for next session, report
  live                     market-hours intraday loop (run from 09:10; exits after the close)
  archive [--date]         save 1-minute bars for the watchlist
  replay --date            rerun intraday logic on archived bars
  report [--date]          write and print the daily report
  status                   market status, account and open positions
  serve [--port 8765]      dashboard at http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
from datetime import date

from . import engine
from .db import session
from .market import market_status, now


def _d(s: str | None) -> date:
    return date.fromisoformat(s) if s else now().date()


def main() -> None:
    ap = argparse.ArgumentParser(prog="tradelab")
    ap.add_argument("cmd")
    ap.add_argument("--date")
    ap.add_argument("--days", type=int, default=300)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()

    if a.cmd == "init":
        with session():
            pass
        print("database ready")
    elif a.cmd == "backfill":
        engine.backfill(a.days)
    elif a.cmd == "holidays":
        print("refreshed" if engine.refresh_holidays() else "could not reach NSE; fallback list in use")
    elif a.cmd == "eod":
        engine.eod(_d(a.date))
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
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("tradelab.api:app", host="127.0.0.1", port=a.port)
    else:
        ap.error(f"unknown command {a.cmd}")


if __name__ == "__main__":
    main()
