"""The daily journal: yesterday's mistakes, repeated mistakes, and the plan for the next session."""
import json
from datetime import date

from tradelab import journal, postmortem


def _trade(con, sym, pnl, cause_flags="[]", style="swing", day="2026-12-23"):
    cur = con.execute(
        "INSERT INTO trades(symbol, setup, style, product, direction, qty, entry_time, entry_price, stop, target,"
        " risk_per_unit, session_date, exit_time, exit_price, exit_reason, net_pnl, status, flags) VALUES"
        " (?, 'swing_x', ?, 'equity_delivery', 'LONG', 10, ?, 100, 95, 110, 5, ?, ?, 95, 'stop', ?, 'closed', ?)",
        (sym, style, f"{day}T09:15:00", day, f"{day}T15:30:00", pnl, cause_flags))
    return cur.lastrowid


def test_journal_lists_mistakes_repeats_and_plan(con):
    con.execute(postmortem.SCHEMA)
    for i in range(4):                                         # four past losses with the same cause
        tid = _trade(con, f"OLD{i}", -50, day=f"2026-12-1{i}")
        con.execute("INSERT INTO postmortems(kind, ref_id, setup, symbol, session_date, outcome, cause, tags)"
                    " VALUES ('trade', ?, 'swing_x', ?, ?, 'loss', 'stop_too_tight', '[]')",
                    (tid, f"OLD{i}", f"2026-12-1{i}"))
    tid = _trade(con, "ITC", -55)
    con.execute("INSERT INTO postmortems(kind, ref_id, setup, symbol, session_date, outcome, cause, tags)"
                " VALUES ('trade', ?, 'swing_x', 'ITC', '2026-12-23', 'loss', 'stop_too_tight', '[]')", (tid,))
    _trade(con, "PRESTIGE", -20, '["stale_close"]', style="intraday")
    con.execute("INSERT INTO postmortems(kind, ref_id, setup, symbol, session_date, outcome, cause, tags)"
                " VALUES ('missed', 99, 'swing_y', 'TCS', '2026-12-23', 'missed', 'would_have_won', '[]')")
    con.execute("INSERT INTO predictions(created_at, session_date, symbol, style, setup, direction, product,"
                " trigger_type, stop, target, valid_until, score, status) VALUES ('x','2026-12-23','INFY','swing',"
                "'swing_x','LONG','equity_delivery','open',90,120,'2026-12-24',1,'pending')")
    con.execute("INSERT INTO kv VALUES ('setup_status', ?)", (json.dumps({"swing_bad": "disabled"}),))

    j = journal.write(con, date(2026, 12, 23), date(2026, 12, 24))
    assert j["books"]["swing"] == {"trades": 1, "net": -55, "won": 0}
    assert j["books"]["intraday"]["trades"] == 1
    whys = {m["symbol"]: m["why"] for m in j["mistakes"]}
    assert "stop too close" in whys["ITC"] and "crash" in whys["PRESTIGE"]
    assert j["missed_winners"][0]["symbol"] == "TCS"
    assert j["repeat_mistakes"][0] == {"cause": "stop_too_tight", "times": 5, "of": 5,
                                       "why": journal.CAUSE_WORDS["stop_too_tight"]}
    plan = " ".join(j["plan"])
    assert "INFY" in plan and "swing_bad" in plan and "30 losses" in plan
    assert journal.get(con)["date"] == "2026-12-23" and journal.days(con) == ["2026-12-23"]
    assert "## Plan for 2026-12-24" in journal.to_markdown(j)


def test_empty_day_still_gives_a_plan(con):
    j = journal.build(con, date(2026, 12, 23))
    assert j["mistakes"] == [] and j["plan"] == ["no orders planned: keep collecting evidence"]
