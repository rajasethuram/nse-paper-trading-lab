"""The Everything page: totals add up, losses carry their reason, and a missed job is reported as missed."""
from datetime import datetime

from tradelab import postmortem, story
from tradelab.db import kv_set, log
from tradelab.market import IST


def _t(con, sym, style, pnl, day, status="closed", charges=10):
    return con.execute(
        "INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop, target,"
        " risk_per_unit, session_date, exit_time, exit_price, net_pnl, charges, status) VALUES"
        " (?, 'm1', ?, 'equity_delivery', 'LONG', 10, ?, 100, 95, 110, 5, ?, ?, 95, ?, ?, ?)",
        (sym, style, day + "T10:00:00", day, None if status == "open" else day + "T15:00:00",
         None if status == "open" else pnl, charges, status)).lastrowid


def test_empty_device(con):
    s = story.build(con)
    assert s["total"]["trades"] == 0 and s["trades"] == [] and s["lessons"] == [] and s["books"][0]["now"] == 2000000


def test_totals_reasons_and_books(con):
    con.execute(postmortem.SCHEMA)
    _t(con, "OLD", "intraday", -500, "2026-12-08")
    bad = _t(con, "NEW", "intraday", -100, "2026-12-16")
    _t(con, "WIN", "swing", 300, "2026-12-16")
    _t(con, "HELD", "swing", 0, "2026-12-14", status="open")
    con.execute("INSERT INTO daily_bars(symbol, date, series, close) VALUES ('HELD', '2026-12-24', 'EQ', 90)")
    con.execute("INSERT INTO postmortems(kind, ref_id, outcome, cause) VALUES ('trade', ?, 'loss', 'gap')", (bad,))
    s = story.build(con)
    b = {x["name"]: x for x in s["books"]}
    assert s["total"]["net"] == -300 and s["total"]["trades"] == 3 and s["total"]["charges"] == 30
    assert b["Day trades (new)"]["now"] == 99900 and b["Day trades (old ₹10 lakh book)"]["now"] == 999500
    assert b["Old swing trades"]["now"] == 2000000 + 300 - 100           # open HELD is down Rs 10 x 10 shares
    assert sum(d["net"] for d in s["days"]) == sum(m["net"] for m in s["methods"]) == -300
    assert [r["trades"] for r in s["loss_reasons"]] == [1] and "jumped" in s["loss_reasons"][0]["name"]
    assert s["best"][0]["symbol"] == "WIN" and s["worst"][0]["symbol"] == "OLD"


def test_health_says_missed_when_a_job_did_not_run(con, monkeypatch):
    monkeypatch.setattr(story, "now", lambda: datetime(2026, 12, 29, 10, 0, tzinfo=IST))      # Tuesday 10:00
    ok = lambda: {h["job"]: h["ok"] for h in story.health(con)}  # noqa: E731
    assert ok() == {"Website": True, "Morning news": False, "Live day trading": False,
                    "Official NSE prices": False, "Evening job": False}
    kv_set(con, "news_stats_2026-12-29", "{}")
    kv_set(con, "eod_done:2026-12-28", "phone")
    con.execute("INSERT INTO daily_bars(symbol, date, series, close) VALUES ('X', '2026-12-28', 'EQ', 1)")
    log(con, "info", "live", "live loop started for 5 symbols")
    con.execute("UPDATE log SET ts='2026-12-29T09:14:00'")
    assert all(ok().values())
    kv_set(con, "news_stats_2026-12-29", "{}")
    con.execute("UPDATE log SET ts='2026-12-28T09:14:00'")            # yesterday's run does not count for today
    assert ok()["Live day trading"] is False


def test_quiz_answers_exist():
    assert all(0 <= q["answer"] < len(q["options"]) for q in story.QUIZ)


def test_status_command_runs(con, monkeypatch, capsys):
    """The phone's 03:00 update line ends with this command."""
    import contextlib
    from tradelab import __main__ as cli, failover
    monkeypatch.setattr(cli, "session", lambda: contextlib.nullcontext(con))
    monkeypatch.setattr(failover, "phone_upkeep", lambda port: None)
    monkeypatch.setattr("sys.argv", ["tradelab", "status"])
    cli.main()
    assert '"market"' in capsys.readouterr().out


def test_commands_do_not_shadow_shared_imports():
    """An `import os` inside one command makes `os` unknown in every other command (it broke sync-in and status)."""
    from tradelab import __main__ as cli
    assert not set(cli.main.__code__.co_varnames) & set(vars(cli))
