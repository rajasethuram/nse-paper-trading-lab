"""The "Everything" page: one place that answers what we built, what we trade, where we made and lost money,
what we learned, what comes next, and whether the machine is running.

Every number is read from this device's own records. The fixed text (built, plan, quiz) lives at the bottom.
"""
from __future__ import annotations

import json
import sqlite3

from . import minutes, momentum_book, scoreboard
from .config import settings
from .db import kv_get
from .journal import CAUSE_WORDS
from .market import is_trading_day, now, previous_trading_day


def _money(rows: list[dict]) -> dict:
    p = [r["net_pnl"] or 0 for r in rows]
    win, loss = [x for x in p if x > 0], [x for x in p if x <= 0]
    aw, al = (sum(win) / len(win) if win else 0), (-sum(loss) / len(loss) if loss else 0)
    return {"trades": len(p), "won": len(win), "net": round(sum(p), 2),
            "charges": round(sum(r["charges"] or 0 for r in rows), 2),
            "win_pct": round(len(win) / len(p) * 100, 1) if p else None, "avg_win": round(aw), "avg_loss": round(al),
            "need_win_pct": round(al / (aw + al) * 100, 1) if win and loss else None}


def _rs(x: float) -> str:
    return f"{'−' if x < 0 else ''}₹{abs(x):,.0f}"


def _by(rows: list[dict], key) -> list[dict]:
    g: dict = {}
    for r in rows:
        g.setdefault(key(r), []).append(r)
    return [{"name": k, **_money(v)} for k, v in g.items()]


def trades(con: sqlite3.Connection) -> list[dict]:
    """Every paper trade ever made (day, swing, momentum), newest first; open ones valued at the last close."""
    out = []
    causes = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='postmortems'").fetchone():
        causes = {r[0]: r[1] for r in con.execute("SELECT ref_id, cause FROM postmortems WHERE kind='trade'")}
    for t in con.execute("SELECT * FROM trades ORDER BY entry_time DESC, id DESC").fetchall():
        t, is_open = dict(t), t["status"] == "open"
        day = t["style"] == "intraday"
        last = momentum_book._last_close(con, t["symbol"], "9999") if is_open and not day else None
        side = -1 if t["direction"] == "SHORT" else 1
        why = CAUSE_WORDS.get(causes.get(t["id"]), "") if (t["net_pnl"] or 0) <= 0 else ""
        out.append({"book": "day" if day else "swing", "symbol": t["symbol"], "setup": t["setup"],
                    "direction": t["direction"], "qty": t["qty"], "entry_time": t["entry_time"][:16],
                    "entry_price": t["entry_price"], "exit_time": (t["exit_time"] or "")[:16] or None,
                    "exit_price": t["exit_price"], "exit_reason": t["exit_reason"], "charges": t["charges"],
                    "net_pnl": t["net_pnl"], "open": is_open, "why": why,
                    "paper_pnl": round(side * (last - t["entry_price"]) * t["qty"], 2) if last else None})
    for o in con.execute("SELECT * FROM mom_orders WHERE status='filled' AND side='SELL' ORDER BY id DESC").fetchall():
        if o["symbol"] in momentum_book.funds():                                    # money that was parked, not a trade
            continue
        calm = o["half"] >= momentum_book.CALM
        out.append({"book": "calm" if calm else "momentum", "symbol": o["symbol"], "setup": "momentum_calm" if calm else "momentum", "direction": "LONG", "qty": o["qty"],
                    "entry_time": "", "entry_price": None, "exit_time": o["fill_date"], "exit_price": o["fill_price"],
                    "exit_reason": o["note"], "charges": o["charges"], "net_pnl": o["pnl"], "open": False,
                    "why": "", "paper_pnl": None})
    return out


def health(con: sqlite3.Connection) -> list[dict]:
    """Did each job do its work the last time it should have? ok = True / False / None (not due yet)."""
    t = now()
    today = t.date()

    def due(hhmm: str):
        """The latest trading day whose run time has passed."""
        d = today if is_trading_day(today) and t.strftime("%H:%M") >= hhmm else previous_trading_day(today)
        return d.isoformat()

    def last(sql: str, *p) -> str | None:
        r = con.execute(sql, p).fetchone()
        return r[0] if r and r[0] else None

    rows = [{"job": "Website", "when": "always", "last": t.strftime("%Y-%m-%d %H:%M"), "ok": True,
             "note": "you are looking at it"}]
    x = last("SELECT MAX(substr(k,12)) FROM kv WHERE k LIKE 'news_stats_%'")
    rows.append({"job": "Morning news", "when": "7:00 am", "last": x, "ok": bool(x and x[:10] >= due("07:20")),
                 "note": "reads headlines before the market opens"})
    x = last("SELECT MAX(ts) FROM log WHERE kind='live' AND message LIKE 'live loop started%'")
    rows.append({"job": "Live day trading", "when": "9:15 am to 3:30 pm", "last": (x or "")[:16].replace("T", " ") or None,
                 "ok": bool(x and x[:10] >= due("09:30")), "note": "checks prices every minute"})
    x = last("SELECT MAX(date) FROM daily_bars")
    rows.append({"job": "Official NSE prices", "when": "6:30 pm", "last": x, "ok": bool(x and x >= due("19:30")),
                 "note": "the day's official closing file"})
    x = last("SELECT MAX(substr(k,10)) FROM kv WHERE k LIKE 'eod_done:%'")
    rows.append({"job": "Evening job", "when": "7:00 pm Mac, 7:20 pm phone", "last": x,
                 "ok": bool(x and x >= due("20:00")), "note": "swing, momentum, learning, diary"})
    return rows


def lessons(day: list[dict], swing: list[dict], all_closed: list[dict]) -> list[dict]:
    """What the owner's own trades teach; each one appears only when the records support it."""
    out = []
    for name, rows in (("Day trades", day), ("Swing trades", swing)):
        m = _money(rows)
        if m["need_win_pct"] is not None:
            good = m["win_pct"] > m["need_win_pct"]
            out.append({"title": f"{name}: how often do we need to win?",
                        "text": f"An average win made ₹{m['avg_win']:,} and an average loss cost ₹{m['avg_loss']:,}. "
                                f"With those sizes we need to win {m['need_win_pct']}% of the time just to break even. "
                                f"We won {m['win_pct']}% of {m['trades']}. "
                                + ("That is enough to make money." if good else "That is why this book lost money.")})
    m = _money(all_closed)
    if m["trades"]:
        before = m["net"] + m["charges"]
        out.append({"title": "Charges are a real opponent",
                    "text": f"Before charges the result was {_rs(before)}. Brokerage, taxes and fees took "
                            f"{_rs(m['charges'])}, leaving {_rs(m['net'])}. Fewer, better trades pay less of this."})
    if 0 < m["trades"] < 100:
        out.append({"title": "Too few trades to be sure",
                    "text": f"{m['trades']} closed trades can still be luck, good or bad. A method is judged after 30 of "
                            "its own trades, and a rule is changed only when enough trades agree."})
    return out


def build(con: sqlite3.Connection) -> dict:
    momentum_book._ensure(con)
    every = trades(con)
    closed = [t for t in every if not t["open"]]
    a = settings()["account"]
    since = str(a.get("intraday_since") or "")
    day = [t for t in closed if t["book"] == "day"]
    swing = [t for t in closed if t["book"] == "swing"]
    new_day = [t for t in day if t["entry_time"][:10] >= since]
    old_day = [t for t in day if t["entry_time"][:10] < since]
    mom = momentum_book.view(con)
    mom_now = mom["nav"][-1]["nav"] if mom["nav"] else mom["capital"]
    calm = momentum_book.view(con, "calm")
    open_swing = [t for t in every if t["open"] and t["book"] == "swing"]
    books = [
        {"name": "Swing book", "start": mom["capital"], "booked": mom["realised"], "now": round(mom_now, 2),
         "open": sum(not p["fund"] for p in mom["positions"]), **{k: v for k, v in _money([t for t in closed if t["book"] == "momentum"]).items()
                                           if k in ("trades", "won")}, "note": "20 of the 200 most traded stocks; the rule passed 20 years of prices"},
        {"name": "Old swing trades", "start": a["swing_capital"], "booked": _money(swing)["net"],
         "now": round(a["swing_capital"] + _money(swing)["net"] + sum(t["paper_pnl"] or 0 for t in open_swing), 2),
         "open": len(open_swing), "trades": len(swing), "won": _money(swing)["won"], "note": "switched off: these rules only broke even in tests"},
        {"name": "Day trades (new)", "start": a["intraday_capital"], "booked": _money(new_day)["net"],
         "now": round(a["intraday_capital"] + _money(new_day)["net"], 2),
         "open": sum(1 for t in every if t["open"] and t["book"] == "day"), "trades": len(new_day),
         "won": _money(new_day)["won"], "note": f"fresh start on {since}" if since else ""}]
    if calm["capital"]:
        books.insert(1, {"name": "Swing, calm trial", "start": calm["capital"], "booked": calm["realised"],
                         "now": round(calm["nav"][-1]["nav"] if calm["nav"] else calm["capital"], 2), "open": len(calm["positions"]),
                         **{k: v for k, v in _money([t for t in closed if t["book"] == "calm"]).items() if k in ("trades", "won")},
                         "note": "the older rule without the wildest stocks, half cash when Nifty is weak"})
    if old_day:
        m = _money(old_day)
        books.append({"name": "Day trades (old ₹10 lakh book)", "start": 1000000, "booked": m["net"],
                      "now": round(1000000 + m["net"], 2), "open": 0, "trades": m["trades"], "won": m["won"],
                      "note": f"closed history before {since}"})
    days = sorted(_by(closed, lambda t: (t["exit_time"] or "")[:10]), key=lambda x: x["name"])
    methods = sorted(_by([t for t in closed if t["book"] not in ("momentum", "calm")], lambda t: t["setup"]), key=lambda x: x["net"])
    lost = [t for t in closed if (t["net_pnl"] or 0) <= 0 and t["why"]]
    reasons = sorted(_by(lost, lambda t: t["why"]), key=lambda x: x["net"])
    ranked = sorted(closed, key=lambda t: t["net_pnl"] or 0)
    guesses = [dict(r) for r in con.execute(
        "SELECT session_date day, COUNT(*) calls, SUM(hit) hits FROM daily_calls WHERE hit IS NOT NULL "
        "GROUP BY session_date ORDER BY session_date DESC LIMIT 20")]
    status = json.loads(kv_get(con, "setup_status") or "{}")
    book = json.loads(kv_get(con, "mistake_book") or "{}")
    return {"as_of": now().isoformat(timespec="minutes"), "books": books, "total": _money(closed),
            "days": days, "methods": methods, "loss_reasons": reasons,
            "best": [t for t in ranked[::-1][:5] if (t["net_pnl"] or 0) > 0],
            "worst": [t for t in ranked[:5] if (t["net_pnl"] or 0) < 0], "trades": every, "guesses": guesses,
            "diary": json.loads(kv_get(con, "journal") or "null"), "blocked_patterns": len(book.get("mistakes", [])),
            "switched_off": sorted(set(settings().get("swing", {}).get("disabled_setups", []))
                                   | {k for k, v in status.items() if v == "disabled"}),
            "health": health(con), "test": scoreboard.build(con, every), "goal": goal(con, new_day), "day_test": DAY_TEST, "lessons": lessons(day, swing, closed),
            "built": BUILT, "found_wrong": FOUND_WRONG, "learned": LEARNED, "breaks": break_tests(), "minutes": minutes.status(), "plan": PLAN, "quiz": QUIZ}


def break_tests() -> dict | None:
    """The saved result of `python -m tradelab simulate` (past years through the real code, with things going wrong)."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "research" / "break_tests.json"
    return json.loads(f.read_text()) if f.exists() else None


def goal(con: sqlite3.Connection, new_day: list[dict]) -> dict:
    """The owner's daily goal for the Rs 1 lakh day-trade book: how often it was really reached, after charges."""
    d = sorted(_by(new_day, lambda t: (t["exit_time"] or "")[:10]), key=lambda x: x["name"])
    net = [x["net"] for x in d]
    g = float(settings().get("intraday", {}).get("daily_goal", 100))
    done = [r[0] or 0 for r in con.execute("SELECT net_pnl FROM trades WHERE setup='intra_brain_short' AND status='closed'")]
    slip = [(x["ours"] / x["09:16"] - 1) * 100 for r in con.execute("SELECT v FROM kv WHERE k LIKE 'brain_fills:%'")
            for x in json.loads(r[0]) if x.get("09:16")]          # + = one minute later we would have sold lower
    return {"goal": g, "days": len(net), "avg_day": round(sum(net) / len(net)) if net else None,
            "reached": sum(x >= g for x in net), "reached_500": sum(x >= 500 for x in net),
            "last_day": {"date": d[-1]["name"], "net": d[-1]["net"]} if d else None,
            "trial": {"trades": len(done), "net": round(sum(done), 2),
                      "fill_worse_pct": round(sum(slip) / len(slip), 3) if slip else None}}


DAY_TEST = {                               # research/years_never_seen_2026-12-29.md and research/day_brain.json ("as traded")
    "text": "We tested 603 ideas on NSE prices, after all charges: 457 published formulas, 61 candle patterns and "
            "85 classic chart strategies. No candle pattern or chart strategy was good enough alone. But 452 formulas and 80 facts from futures, "
            "options, delivery and company news, judged together by two learners, made money in every year they had not seen. "
            "They pick 4 stocks to sell in the morning and buy back the same day, only stocks that a broker lets us sell short.",
    "years": [["2022", 554], ["2023", 398], ["2024", 597], ["2025", 319], ["2026", 338]],
    "after": "Average ₹ a day on ₹1 lakh, with a 3% stop-loss. 59% of trades won. Only about half of the days made ₹100 or more, "
             "the worst day was about −₹8,100 and the worst fall about ₹11,200. It needs the exact opening price: every 0.1% worse "
             "takes about ₹100 a day away. That is why it runs on paper first."}


BUILT = [
    ["6 Dec", "The lab starts", "Predict, paper trade at real prices, score after charges, learn. No real orders."],
    ["7 Dec", "First paper trades", "Day trades and swing trades, every one written down."],
    ["12 to 15 Dec", "Phone runner and beginner website", "The phone trades; the Mac takes over if it stops. Charts, replay, market map."],
    ["14 Dec", "AI news reading", "Claude reads full news articles at 8:15 am and scores the stocks."],
    ["24 Dec", "Proof tools", "Checks that tell a real result from a lucky one."],
    ["26 Dec", "No room for luck", "A day-trade method that failed its past-data test may only watch, not trade."],
    ["27 Dec", "Momentum book, diary, this page", "Seven years of NSE data tested; the one method that passed got its own ₹20 lakh paper book."],
    ["27 Dec", "6-month scoreboard, F&O test", "Pass or fail rules written before the first trade. 108 F&O methods tested on real option prices: none passed, so none trades."],
    ["28 Dec", "Calm momentum trial", "Same method without the wildest third of stocks, and half in cash while Nifty is weak. In tests it fell 23% instead of 39%. Runs beside the main book."],
    ["28 Dec", "Break-it simulator", "Past years replayed through the real code while phones die, prices are wrong and markets crash. Found and fixed six faults."],
    ["28 Dec", "Neural brain tested", "On the same data it made no more than our brain and fell twice as far, so our brain stays."],
    ["28 Dec", "Runs without phone or laptop", "The paper day is worked out in the cloud every evening from NSE's own prices, with the same rules."],
    ["28 Dec", "Our own system: two engines", "Half day-trade brain, half momentum swing. They tend to win at different times: in tests 65 to 88% of months ended in profit, depending on the opening prices we get."],
    ["28 Dec", "Mistake brain tested", "A second brain that learned from 29,520 of our own past calls made less than the first one, so it does not trade."],
    ["28 Dec", "Crowd trap: our own rule, on trial", "When the brain sells a stock that the crowd pushed up 8% in five days, it earned about twice as much per trade. Double money on those is recorded beside the normal trades."],
    ["28 Dec", "Get out at once, or turn the trade round?", "Tested minute by minute and on six years of prices: both made less than holding with a 3% stop."],
    ["28 Dec", "How to get the opening price", "Selling late loses almost half the profit, and waiting for a better price did not clearly help. The order has to go in before the open, between 9:00 and 9:05."],
    ["29 Dec", "The brain learns more than prices", "80 new facts from futures, options, delivery and one million company announcements. In the 5-year test ₹383 a day instead of ₹289, better in every year."],
    ["29 Dec", "Safety rule: at most 2 of 4", "Stocks without futures can lock at their price limit, and then a sold stock cannot be bought back. At most 2 of the 4 day trades may be such stocks. It cost nothing in the test."],
    ["29 Dec", "How many trades a day?", "From 2 to 40 tested. More trades mean weaker picks: with 40 a day only 51% of days won, with 4 it was 58%. Four stays."],
    ["29 Dec", "Strong and weak days", "When the brain is surer than usual, the day was better in the test: ₹513 a day against ₹335. The morning plan says which kind of day it is."],
    ["29 Dec", "Years the brain had never seen", "NSE's data of 2015 to 2019 loaded and the brain tested on it: every year in profit, 46 of 48 months. The brain now learns from these years too."],
    ["29 Dec", "A second learner", "Decision trees see combinations that single signals miss. In both test periods, 2016 to 2019 and 2022 to 2026, half and half beat the old brain by about ₹80 to ₹95 a day. In use from 30 December."],
    ["29 Dec", "Only trades a broker accepts", "Brokers refuse to sell stocks short that are on NSE's watch lists. They were 1 in 8 of our trades and our most profitable ones. We leave them out: paper must show only what real money could do."],
    ["29 Dec", "Day trades and swing together: 13 good days in 20", "Swing turned almost half of the losing day-trade days into profit days. Half and half, 66% of days ended in profit in the 2022 to 2026 test and 68% in 2016 to 2019."],
    ["29 Dec", "Stop for the day at +200 or +500 rupees?", "It gives 15 to 16 good days in 20 instead of 11 to 12, but less than half of the money. Beside swing it gives no extra good days. So we let the profit run."],
    ["29 Dec", "Trades after the open", "A brain that starts at 9:16 or later earned money in 2018 to 2020 but lost at every start time in December 2026. Not used."],
    ["29 Dec", "Why was a call wrong?", "Every evening each wrong call and each losing day trade gets its most likely reason: a tiny move, company news, the whole market, its industry or the stock alone."],
    ["29 Dec", "Buy at the close, sell at the open", "Strong stocks rise at night and slip a little during the day, in each of 10 test years. New swing stocks are now bought at the close: 0.6 to 0.9 points a year better in the test."],
    ["29 Dec", "Live day", "Each trading day: news and plan before the open, a check of the entries just after 9:15, and the result right after the close."],
    ["29 Dec", "What a minute costs", "Entering one minute late cost almost half the profit. A minute late at the stop or the exit cost little."],
    ["30 Dec", "Where every loss comes from", "Each evening every result is cut into its causes: the whole market, its industry, the stock itself, the stop-loss or exit time, a worse price than planned, and charges. The parts add up to the rupee."],
    ["30 Dec", "New swing rule: strength of its own", "We loaded prices back to 2006, with the crash of 2008. The old rule bought what rose most; now we buy what rose beyond the market. 20-year test after charges: 21.6% a year instead of 15.2%, worst fall 45% instead of 77%. The years up to 2016 were never looked at before the rule was fixed."],
    ["30 Dec", "Two brakes for swing", "Less money in stocks when they swing wildly, and half of it while Nifty is below its 200-day average. In the crash of 2008 the loss was 42% instead of 75%, in the Covid crash 14% instead of 30%."],
    ["30 Dec", "A quarter in gold", "In a crash all stocks fall together, gold does not. In the 20-year test the worst fall was 31% instead of 44%, and 79 of 100 half-years ended in profit instead of 69, for almost the same gain. It is an insurance: in good years it costs a little."],
    ["30 Dec", "Unused money earns interest", "Swing money that is not in stocks waits in an overnight fund, which pays about 5% a year. Better in 20 of 20 years."],
    ["30 Dec", "Everything old moved in", "The older chart calls with reason, price and result, the notes and the market of each day now stand in their day here. The old document and the old sheet are not needed any more."],
    ["30 Dec", "An address and a server of its own", "The website stands on a free host now, locked: only the private link opens the figures. A free server does all daily jobs as soon as it has its key. From an empty folder it worked out exactly the same results."],
    ["30 Dec", "The phone may rest", "Since 28 December everything runs online. The phone's old jobs end by themselves with its next nightly update, so it no longer gets warm."],
    ["30 Dec", "One website for everything", "Every trading day with its trades, reasons, losses and lessons on one private page that always keeps its address. No more sheets."],
    ["30 Dec", "The whole market on the website", "What goes up and down now, a map of the market, company news, what big traders bet on, a chart with plain words for every stock, what our companies sell and earn, all trades in one list, and the results of the test years."],
    ["30 Dec", "The program checks its own repairs", "Every evening it asks the real books: right size, right price, does the money add up, is every loss explained, are the old rules off."],
    ["30 Dec", "Swing trades of 1 to 3 weeks?", "31 versions tested on 20 years: dips, breakouts, the strongest of the week. All made less than stocks held for about two months, most of them much less. Charges eat short trades."],
    ["30 Dec", "Prices every minute", "While the market is open, a program takes NSE's newest prices every minute and the open page shows them by itself: day trades, swing stocks, map, charts and market. "
     "NSE's own list is about two minutes old, so the page is two to three minutes behind the market. Buying and selling rules do not depend on it."],
    ["30 Dec", "The old dark website is online", "The website of the laptop now stands on the free address, with all its pages: chart, market map, replay, stock lookup, futures and options, diary, the question box. "
     "It needs no laptop and no phone. The pages about days, losses, repairs, rules and words stand in its menu More. Our day trades are now called by their name everywhere: sold first, bought back later."],
    ["30 Dec", "A page for the day trades", "The old laptop website had one, the new one did not. Now every day trade day can be opened: each trade with its course, charges and stop-loss, "
     "what was left out for safety, and all days in one table."],
    ["30 Dec", "What we tried against the swing loss", "24 ideas in 95 versions, on up to 20 years: selling after a crash, stop orders, more stocks, only stocks that funds own, only one stock "
     "of the same owner, no stock that is new in futures and options, and many more. None passed the test marks that were written down before. A stop order inside the day cost 2 to 12 points a year: it sells at the lowest moment."],
    ["31 Dec", "A method of its own for each stock?", "27 methods with candles, volume, breakouts and dips, on 200 stocks and 1.2 million trades since 2006. Each year every stock got the method that had worked best on it. "
     "In the old years that looked great, in the next year it lost against the market every time. Not used."],
    ["30 Dec", "How tight may the swing stop-loss be?", "Tested with the whole setup on 20 years: 25, 20, 15, 12 and 10%. With 10% we would earn 1.1 to 1.8 points a year less. With 20% it is 0 to 0.5 points, and bad days "
     "are a little smaller. So it is 20%, and smaller positions do the rest."],
    ["30 Dec", "What did not help swing", "Insider trades, pledges, company results, other holding times, tighter stops, a limit per industry, a learning brain: all tested on about 10 years. None beat the rule, so none is used."],
    ["28 Dec", "Minute prices saved daily", "NSE deletes them after about 20 days. We now keep 200 stocks a day for later tests."],
    ["27 Dec", "Day-trade brain", "603 ideas tested. 452 formulas now score every stock together and pick 4 day trades each evening, with a 3% stop-loss."],
]
FOUND_WRONG = [                                # what, what was wrong, what we did, when
    ["A good morning ended in a loss", "The four day trades stood well in profit in the morning. We waited until 15:00 and gave it all back.", "Once the day stood at +₹1,500, all four are bought back when half of the best is gone. On 735 past days this cost ₹9 a day and made the worst month half as bad.", "from 1 Jan"],
    ["A swing sale was not booked", "A stock opened normally and then fell by a third. The program took its opening price for a mistake and left the sale waiting. The check did not see it.", "The opening price is now compared with the day before too. The check fails when a traded stock was not sold.", "31 Dec"],
    ["A stock without buyers was shown as sold", "It stood at its lower price limit all day, so nobody could sell it. The view during the day counted it as sold.", "The view now says that it is still held, like the official books.", "31 Dec"],
    ["The morning plan was lost once", "While the website was being written, a look at it put the older records back over the new ones.", "Looking no longer writes anything. A test does exactly this now.", "31 Dec"],
    ["Swing trades were far too big", "Our tests asked how much a rule earns in a year, not how many rupees one stock may cost. A swing rule without a live record got 20 times the money of the day trades, "
     "and it bought everything in one evening, just before the market fell.",
     "Only ₹4 lakh takes risk, about ₹7,500 a stock in each half, and a stock that closes 20% lower is sold the next morning. No stock is bought of which one share costs more than its part.", "30 Dec"],
    ["The wrong reason for a wrong call", "Dixon fell because it cancelled a joint venture, announced the evening before. Our list of reasons named a harmless meeting with analysts instead.",
     "The reason is now the weightiest message of the company, in its own words. Meetings, votes and questions from NSE no longer count as a reason.", "30 Dec"],
    ["The first swing list came from the old rule", "The 20 stocks of 28 December were chosen by the old rule, with all their money in stocks. Two of them had the same big investors "
     "and fell together like one stock.",
     "From the evening of 30 December the new rule chooses: strength of its own, two brakes, a quarter in gold. Such a day still hurts, but about a quarter less.", "30 Dec"],
    ["The new website did not have everything", "The local website had a market map, charts, company news, a stock search and a list of all trades. They were missing online.",
     "All of them are online now: Market, Stocks and All trades. The server fills them itself.", "30 Dec"],
    ["Every day a new sheet", "Results stood in a sheet with many tabs, in a document and on a local page. Nobody could see what happened over the last days.",
     "One website with every day in it. The daily jobs fill it themselves, nothing is copied by hand.", "30 Dec"],
    ["₹10 lakh of swing money earned nothing", "The second half of the new swing book waits until January for its first stocks, and the brakes leave money unused too.",
     "From 31 December such money is in an overnight fund and earns interest.", "30 Dec"],
    ["A day booked a second time changed its trades", "Found in a rehearsal: working out 28 December again replaced its four day trades by those of the new brain.",
     "A day that is booked keeps its trades. The real books were never touched.", "30 Dec"],
    ["The stop-loss sold at the worst moment", "A short touch of the stop price sold a swing stock at the low of the day. It closed higher.",
     "The swing stop-loss, 25% away, now counts only at the close.", "30 Dec"],
    ["Tiny stocks in the old swing trades", "Some were far down the list, below number 700 by trading. One of them lost a fifth in a day without any news.",
     "Swing buys only among the 200 most traded stocks.", "30 Dec"],
    ["Our test skipped real crashes", "One-day falls of more than 40%, like Satyam in 2009 or Yes Bank in 2020, counted as zero because they looked like splits.", "The day's average price now tells a real crash from a split, in the test and in the live book.", "30 Dec"],
    ["A demerger looked like a loss", "Tata Motors in 2025 and Vedanta in 2026 opened 40 to 63% lower, because holders got shares of a new company. Our swing book would have sold them with its stop-loss.", "Such a day now counts as zero. Rights issues, renamed companies and splits missing in NSE's list are recognised too.", "30 Dec"],
    ["A new name made a company invisible", "HEG is HEGAM since September 2026. It looked like a new company, so the swing book could not choose it for a year.", "Old and new names are joined now: half a point a year better in the 20-year test.", "30 Dec"],
    ["A bonus and a split on the same day", "Only one of the two was counted, as with Bosch in December 2026.", "Both count now. Checked on 30 past cases: right in all of them.", "30 Dec"],
    ["A test that knew the future", "Some new facts mixed the day's prices with prices corrected for later splits, so the test could know that a split was coming.", "Everything is now compared on the day's own scale, and a check deletes all later data and compares.", "29 Dec"],
    ["Four day trades stuck open from 15 Dec", "They held the whole ₹1 lakh, so no day trades from 16 to 24 Dec.", "Trades left open are now closed at their own day's prices.", "27 Dec"],
    ["The phone never restarted trading after a stop", "Its check always found itself and thought trading was running.", "The check now looks only for the real program.", "27 Dec"],
    ["The phone never ran the evening job", "Swing trades and learning needed the Mac to be awake.", "The phone runs it at 7:20 pm if the Mac has not.", "27 Dec"],
    ["Next-day UP and DOWN calls are a coin toss", "Tested on 368,000 past cases: 49% and 51% right, and both lose after costs.", "The chart rules chased stocks that had already jumped or fallen. The 452-formula brain now makes our own calls (52% UP, 53% DOWN in unseen years). They are for learning; only the day-trade brain sells.", "28 Dec"],
    ["Taking small profits early", "Selling at +3% wins 7 of 10 trades but loses money, because the few big winners pay for all the losers.", "Let winners run. Limit the loss with a stop and a small size.", "28 Dec"],
    ["Swing trades were twice the planned size", "₹2 lakh went into one stock instead of ₹1 lakh, so one bad stock hurt twice as much.", "The limit is now 5% of the swing book: ₹1 lakh.", "28 Dec"],
    ["The swing '4 rules' result was luck", "It was tested on every third day. On every day it only broke even.", "Tests now use every day, and every possible start day.", "14 Dec"],
]
LEARNED = [                               # general lessons only: this file is public, the owner's own numbers come from the device
    ["In a crash everything falls together", "Twenty good stocks do not protect each other when the whole market falls. In 2008 the book fell 44%, with a quarter in gold 30%.", "A quarter of the swing money is always in gold"],
    ["A rising market is not strength", "After a good year the biggest risers are mostly stocks that move more than the market. They fall hardest when it turns.", "Swing looks for the rise beyond the market"],
    ["Size matters most", "One oversized trade can lose more than many normal trades earn.", "At most ₹1 lakh in a stock, no borrowed money"],
    ["Charges beat small moves", "On small day-trade moves, charges can cost more than the move earns.", "A target must be 1% or more away"],
    ["Half the losses were wrong entries", "Many losing trades never moved our way at all.", "Quality score of 60 or more, and a check on Nifty's direction"],
    ["Stops were too tight", "Normal wobbles hit the stop, and then the price reached the target.", "Stops set at twice the usual 5-minute move"],
    ["Weak stocks on weak days", "Buying a stock weaker than Nifty on a falling day won only 19% of 171 past trades.", "The mistake book blocks it and relearns every evening"],
    ["A high win rate can still lose", "A predictor that won 59% made less money, because it skipped the big winners.", "Judge by profit divided by loss, not by win rate"],
    ["Mornings are a bad time to buy", "Strong stocks were cheaper at the close than at the open, on average in every test year.", "New swing stocks are bought at the close and sold at the open"],
    ["Swing earns at night", "Over 20 years our swing stocks rose 0.22% a night and fell 0.11% during the day. Selling every morning and buying back every evening costs 0.15%, "
     "more than it saves.", "We buy at the close, sell at the open and keep the shares in between"],
    ["The wild ones are also the winners", "Strong stocks that hardly any mutual fund owns crashed almost twice as often since 2018. But the biggest winners are among them too: without them the swing "
     "rule earned 3.3 points a year less.", "They stay, each with only a small part of the money"],
    ["Speed is not the problem", "Decisions take milliseconds. The losses came from charges and wrong entries.", "Better methods, not faster ones"],
    ["Systems fail quietly", "Jobs stopped and nobody noticed for days.", "This page shows every job and when it last ran"],
]
PLAN = [
    ["done", "Paper trading with real prices and full charges"],
    ["done", "Test methods on 7 to 20 years of prices and keep only what passes"],
    ["done", "Diary of mistakes and this page"],
    ["now", "6-month test, 28 December to 30 June: day trades and swing against rules fixed before the start"],
    ["now", "Day trades: paper trial of our brain (452 formulas, 80 other facts, two learners), 3% stop-loss. Check the real opening prices after 100 trades, the profit after 400"],
    ["now", "Swing book: the new rule decides from 30 December, with paper money"],
    ["done", "Something that holds when the swing book falls: a quarter in gold, unused money in an overnight fund"],
    ["now", "Save 1-minute prices of 200 stocks every day. After about 250 days, test a minute-by-minute brain"],
    ["done", "Limit how much sits in one industry: tested, it did not help"],
    ["later", "Before real money: a loss limit for the whole day (about ₹2,000 on ₹1 lakh), watched every minute. In the test it cost nothing and made the worst day smaller"],
    ["later", "Real money: only a method that passes the 6-month test, starting with about ₹25,000, and only you place orders"],
]
QUIZ = [
    {"q": "Method A won 8 of 10 trades. Method B made a little per trade over 300 trades. Which is stronger proof?",
     "options": ["A, it wins more often", "B, it has far more trades"], "answer": 1,
     "why": "Ten trades can easily be luck. Three hundred trades leave much less room for it."},
    {"q": "You try 200 methods and show me the best one. Can I trust its result?",
     "options": ["Yes, it was the best", "Not yet: the best of 200 can be luck"], "answer": 1,
     "why": "Try enough methods and one will look great by chance. That is why we count every method we tried."},
    {"q": "A backtest buys at today's closing price, using a signal worked out from that same close. What is wrong?",
     "options": ["Nothing", "You only know the signal after the close, so you could not have bought there"], "answer": 1,
     "why": "The first price you can really get is the next morning's open. Our tests buy there."},
    {"q": "We risk 1% of ₹20 lakh on a trade. The buy price is ₹100 and the stop-loss is ₹95. How many shares at most?",
     "options": ["200", "4,000", "20,000"], "answer": 1,
     "why": "1% of ₹20 lakh is ₹20,000. Each share can lose ₹5. 20,000 ÷ 5 = 4,000 shares. Other limits can make it smaller."},
    {"q": "Average win ₹200, average loss ₹100. How often must you win to break even, before charges?",
     "options": ["1 in 3 times", "Half the time", "2 in 3 times"], "answer": 0,
     "why": "One win of ₹200 pays for two losses of ₹100. Charges push the needed number a bit higher."},
    {"q": "Our swing rule made about 22% a year in a 20-year test. What else must you know before trusting it with money?",
     "options": ["Nothing, 22% is great", "How far it fell on the way: about 45%"], "answer": 1,
     "why": "A fall of 45% turns ₹1 lakh into about ₹55,000 for a while. Most people sell at that point."},
]
