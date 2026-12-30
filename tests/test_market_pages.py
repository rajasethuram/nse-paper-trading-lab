"""The market side of the website: NSE's answers become pages, a gap or a missing file breaks nothing. All figures are invented."""
import calendar
import json
import shutil
import subprocess
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tradelab import live_day, market_pages as m, website as w
from tradelab.data import big_players

NOW = datetime(2026, 12, 30, 9, 28)


@pytest.fixture()
def nse(monkeypatch, tmp_path):
    """NSE's website with a few invented answers. Tests change them."""
    row = lambda s, px, pct, series="EQ": {"symbol": s, "series": series, "lastPrice": px, "pchange": pct, "totalTradedValuecsv": 25e7}  # noqa: E731
    count = {"Advances": 600, "Declines": 1, "Unchange": 2}
    said = lambda s, at, subject, text: {"symbol": s, "an_dt": at, "desc": subject, "attchmntText": text, "attchmntFile": "https://x/y.pdf"}  # noqa: E731
    web = {"allIndices": {"timestamp": "30-Dec-2026 09:28", "data": [{"index": "NIFTY 50", "last": 25454.0, "percentChange": .7, "advances": "40", "declines": "10"}, {"index": "INDIA VIX", "last": 12.6, "percentChange": -3.0},
                                                                    {"index": "NIFTY IT", "last": 1.0, "percentChange": -.2}, {"index": "NIFTY MEDIA", "last": 1.0, "percentChange": 1.5}, {"index": "NIFTY 500", "last": 1.0, "percentChange": 1.0}]},
           "live-analysis-advance": {"advance": {"count": count, "data": [row(f"S{i}", 100.0 + i, 1.234) for i in range(600)] + [row("BOND", 1.0, 1.0, "GB")]}},
           "live-analysis-decline": {"decline": {"count": count, "data": [row("DOWNER", 50.0, -4.0)]}},
           "corporate-announcements": [said("AAA", "30-Dec-2026 09:07:00", "Bagging/Receiving of orders/contracts", "AAA Limited has informed the Exchange regarding ' Received an order of Rs. 900 crore from Indian Railways '"),
                                       said("AAA", "29-Dec-2026 15:00:00", "Press Release", "told before the close"), said("BBB", "29-Dec-2026 18:00:00", "Trading Window", "closure"),
                                       said("CCC", "29-Dec-2026 19:00:00", "Action(s) taken or orders passed", "Action(s) taken or orders passed")]}

    class Web:
        def get(self, url, api=False, headers=None):
            name = url.split("/api/")[1].split("?")[0]
            if web[name] is None:
                raise RuntimeError("403")
            return type("R", (), {"json": lambda self, x=web[name]: x})()
    monkeypatch.setattr(m, "shared", lambda: Web())
    monkeypatch.setattr(m, "previous_trading_day", lambda d: d - timedelta(days=1))
    monkeypatch.setattr(m, "file", lambda name: tmp_path / f"{name}.json")
    return web


def test_the_market_at_this_moment(nse):
    x = m.live(NOW)
    assert x == json.loads(m.file("market").read_text()) and x["open"] and x["at"] == "2026-12-30T09:28" and x["count"] == [600, 1, 2]
    assert x["index"] == [["Nifty 50", 25454.0, .7, 40, 10], ["Fear index", 12.6, -3.0, 0, 0]] and [k[0] for k in x["kinds"]] == ["Media", "Software"]
    assert x["s"]["S0"] == [100.0, 1.23, 25.0] and x["s"]["DOWNER"][1] == -4.0 and "BOND" not in x["s"]
    assert [(n[0], n[2], n[4]) for n in x["news"]] == [("AAA", "Received an order of Rs. 900 crore from Indian Railways", 3), ("CCC", "An authority took action or passed an order", 2)]
    assert m.brief(x) == {"at": "2026-12-30T09:28", "open": True, "nifty": 25454.0, "pct": .7, "up": 600, "down": 1}
    assert not m.live(datetime(2026, 12, 30, 15, 43))["open"] and not m.live(datetime(2026, 12, 31, 6, 11))["open"]             # yesterday's picture is not today's market


def test_prices_come_without_the_news_too_but_never_half(nse):
    nse["corporate-announcements"] = None
    x = m.live(NOW)
    assert x["news"] == [] and "403" in x["missing"] and x["s"]
    nse["live-analysis-advance"]["advance"]["data"] = []
    with pytest.raises(RuntimeError, match="not complete"):
        m.live(NOW)


@pytest.mark.parametrize("text,subject,want", [
    ("X Limited has informed the Exchange about Cessation of proposed joint venture with HKC", "General Updates", "Cessation of proposed joint venture with HKC"),
    ('X Limited has informed the Exchange regarding a press release dated December 29, 2026, titled "A new plant in Pune starts work".', "Press Release", "A new plant in Pune starts work"),
    ("X Limited has informed the Exchange about Credit Rating", "Credit Rating", "Its credit rating was looked at again"), ("General Updates", "General Updates", ""), ("", "Outcome of Board Meeting", "")])
def test_a_message_becomes_one_plain_line(text, subject, want):
    assert m.said(text, subject) == want


def test_a_long_message_is_cut_at_a_word():
    t = m.said("word " * 80, "Press Release")
    assert len(t) <= 153 and t.endswith("word …")


@pytest.fixture()
def year(con, nse, monkeypatch):
    """260 sessions: a normal stock, one that had no trade on two days, a dear one, a tiny one and one that is gone."""
    days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(260)]
    bar = "INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover) VALUES (?,?,'EQ',?,?,?,?,?,?,?)"
    for s, start, step, money, skip, upto in (("PLAIN", 100, .5, 5e7, (), 260), ("GAPS", 200, -.25, 5e7, (100, 257), 260), ("DEAR", 5000, 10, 9e9, (), 260), ("TINY", 10, 0, 1e5, (), 260), ("GONE", 10, 0, 9e9, (), 200)):
        before = None
        for i, d in enumerate(days[:upto]):
            if i not in skip:
                c = start + step * i
                con.execute(bar, (s, d, c - 1, c + 2, c - 3, c, before or c, 12345 + i, money))
                before = c
    con.execute("INSERT INTO delivery(symbol, date, deliv_pct) VALUES ('PLAIN', ?, 41.6)", (days[-1],))
    con.commit()
    monkeypatch.setattr(m, "_lists", lambda: ({"PLAIN": "Plain Works"}, {"PLAIN": "Machines", "DEAR": "Cars"}))
    monkeypatch.setattr(m, "_worth", lambda day: {"PLAIN": 1234, "DEAR": 56})
    return con, days


def test_every_stock_gets_its_figures_and_a_chart_without_shifted_days(year):
    con, days = year
    names = m.stocks(con)
    x = json.loads(m.file("stocks").read_text())
    assert names == ["stocks", *(f"c-{i:02d}" for i in range(32))] and set(x["s"]) == {"PLAIN", "GAPS", "DEAR", "TINY"} and x["day"] == days[-1]
    f = x["s"]["PLAIN"]
    assert f == ["Plain Works", x["kinds"].index("Machines"), 5.0, 229.5, 229.0, 227.0, 219.0, 198.0, 105.0, 231.5, 99.5, 217.25, 179.75, 42, .2, 1234]
    assert x["s"]["GAPS"][15] is None and x["firms"] == {}
    assert x["s"]["GAPS"][1] == -1 and x["s"]["TINY"][2] == 0
    files = {n: json.loads(m.file(n).read_text()) for n in names[1:]}
    assert {s for v in files.values() for s in v["s"]} == {"PLAIN", "GAPS", "DEAR"}                                           # nobody trades the tiny one: no chart
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not here")
    html = w.PAGE.read_text()
    code = html[html.index("function candles("):html.index("const average =")]
    for s in ("PLAIN", "GAPS", "DEAR"):
        v = files[f"c-{m.bucket(s):02d}"]
        out = subprocess.run([node, "-e", f"{code};console.log(JSON.stringify(candles({json.dumps(v['days'])}, {json.dumps(v['s'][s])})))"], capture_output=True, text=True, timeout=30)
        got = [(r["time"], round(r["open"], 2), round(r["high"], 2), round(r["low"], 2), round(r["close"], 2)) for r in json.loads(out.stdout)]
        assert got == [tuple(r) for r in con.execute("SELECT date, open, high, low, close FROM daily_bars WHERE symbol=? AND date>=? ORDER BY date", (s, days[-250]))], s


def test_the_page_looks_for_a_stock_in_the_right_file():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not here")
    html = w.PAGE.read_text()
    at = html.index('const f = "c-" + ') + len("const f = ")
    rule = html[at:html.index(", hash", at)]
    for s in ("TCS", "M&M", "BAJAJ-AUTO", "3MINDIA"):
        out = subprocess.run([node, "-e", f"const s = {json.dumps(s)}; console.log({rule})"], capture_output=True, text=True, timeout=30)
        assert out.stdout.strip() == f"c-{m.bucket(s):02d}", out.stderr


def test_what_big_traders_do(con, nse, monkeypatch):
    big_players.ensure(con)
    for part in ("deals", "participant_oi", "fii_dii"):
        monkeypatch.setattr(big_players, part, lambda *a: 1 / 0)                                                             # NSE is late: what we have stays
    assert m.bets(con) == ["bets"] and json.loads(m.file("bets").read_text())["deals"] == []
    for part in ("deals", "participant_oi", "fii_dii"):
        monkeypatch.setattr(big_players, part, lambda *a: 0)
    con.executemany("INSERT INTO big_deals(date, symbol, client, side, qty, price, kind) VALUES ('2026-12-29',?,?,?,?,100,?)",
                    [("AAA", "BIG FUND", "BUY", 5_000_000, "bulk"), ("AAA", "ROUND TRIP", "BUY", 9_000_000, "bulk"), ("AAA", "ROUND TRIP", "SELL", 4_000_000, "bulk"), ("BBB", "SMALL MAN", "SELL", 100, "bulk")])
    con.execute("INSERT INTO daily_bars(symbol, date, series, close, prev_close) VALUES ('AAA', '2026-12-29', 'EQ', 102, 100)")
    con.executemany("INSERT INTO participant_oi(date, client, fut_idx_long, fut_idx_short) VALUES ('2026-12-29',?,?,?)", [("Client", 3, 1), ("FII", 1, 4), ("DII", 5, 5), ("Pro", 2, 2)])
    con.executemany("INSERT INTO fii_dii(date, category, buy, sell, net) VALUES ('2026-12-29',?,1,1,?)", [("FII/FPI", 4731.2), ("DII", -2094.4)])
    m.bets(con)
    x = json.loads(m.file("bets").read_text())
    assert x["deals"] == [["AAA", "Big Fund", 50, 100.0, "2026-12-29"]]                                                      # who bought and sold the same is no news
    assert [r[0] for r in x["who"]] == ["Foreign funds", "Indian funds", "Brokers' own money", "Private people"] and x["who"][0][1:3] == [1, 4]
    assert x["cash"] == [["Foreign funds", 4731, "2026-12-29"], ["Indian funds", -2094, "2026-12-29"]]


def test_the_picture_of_the_day_has_a_price_every_five_minutes(con):
    rows = [(555 + i, 100.0 + i, 0, 0, 100.5 + i) for i in range(12) if i != 5]
    assert live_day.path(rows, 566) == [100.0, 104.5, 109.5] and live_day.path([], 600) == []
    con.executemany("INSERT INTO intraday_bars(symbol, ts, open, high, low, close, volume) VALUES ('AAA',?,?,0,0,?,1)",
                    [(calendar.timegm((2026, 12, 29, 0, 0, 0)) + a * 60, o, c) for a, o, _, _, c in rows])
    data = {"days": {"2026-12-29": {"trades": [{"s": "AAA", "sold": 100.0, "at": "09:26"}, {"s": "NONE", "sold": 1.0, "at": "15:00"}, {"s": "IDLE", "sold": None}]}}}
    w.paths(con, data)
    assert [t.get("path") for t in data["days"]["2026-12-29"]["trades"]] == [[100.0, 104.5, 109.5], None, None]


def test_the_companies_we_have_to_do_with_get_their_sales_and_profit(year, monkeypatch):
    con, days = year
    asked = []

    def quarterly(s):
        asked.append(s)
        if s == "DEAR":
            raise OSError("NSE does not answer")
        return [{"quarter": "2026-09-30", "revenue_cr": 2206.4, "profit_cr": -36.24}, {"quarter": "2026-06-30", "revenue_cr": None, "profit_cr": 362.1}, {"quarter": "2026-03-31", "revenue_cr": 5.0, "profit_cr": None}]
    monkeypatch.setattr(m.nse_results, "quarterly", quarterly)
    records = {"days": {"2026-12-30": {"trades": [{"s": "PLAIN", "net": 5}], "calls": [{"s": "DEAR"}, {"s": "UNKNOWN"}]}}, "now": {"held": [{"s": "PLAIN"}], "server": {"starts": [["x", "y"]]}}}
    m.stocks(con, records, {"firms": {"OLDONE": [["2026-09-30", 1, 2]]}})
    x = json.loads(m.file("stocks").read_text())["firms"]
    assert sorted(asked) == ["DEAR", "PLAIN"]                                                                                # a stock without a price at NSE is not asked
    assert x == {"OLDONE": [["2026-09-30", 1, 2]], "DEAR": [], "PLAIN": [["2026-09-30", 2206, -36.2], ["2026-06-30", None, 362]]}


def test_a_known_company_is_asked_again_once_a_week_when_its_next_quarter_can_be_there(monkeypatch):
    asked = []
    monkeypatch.setattr(m.nse_results, "quarterly", lambda s: asked.append(s) or [])
    old = {"AB": [["2026-09-30", 10, 1]]}                                                                                    # 65 + 66 = 131, so its day is a Tuesday
    week = lambda first: [m.firms(["AB"], old, first + timedelta(days=i)) for i in range(5)]  # noqa: E731
    assert week(date(2026, 12, 28)) == [old] * 5 and asked == []                                                             # the quarter is known
    assert week(date(2027, 1, 11)) == [old] * 5 and asked == ["AB"]                                                          # nothing new yet: the old figures stay


def test_what_a_bank_files_is_read_as_well(tmp_path, monkeypatch):
    from tradelab.data import nse_results as n
    line = lambda tag, v, when="OneD": f'<in-capmkt:{tag} contextRef="{when}" unitRef="INR">{v}</in-capmkt:{tag}>'  # noqa: E731
    texts = {"bank.xml": line("Income", 9e9, "FourD") + line("Income", 5e9) + line("ProfitLossForThePeriod", 1e9), "firm.xml": line("RevenueFromOperations", 7e9) + line("ProfitLossForPeriod", -2e9)}
    monkeypatch.setattr(n, "_cache", lambda name: tmp_path / name)
    monkeypatch.setattr(n, "archive", lambda url: url)
    monkeypatch.setattr(n, "shared", lambda: SimpleNamespace(get=lambda url: SimpleNamespace(text=texts[url.rsplit("/", 1)[-1]])))
    (tmp_path / "bank.xml.json").write_text('{"revenue": null, "profit": null}')                                             # an older version of the program did not know banks
    assert [(v["revenue"], v["profit"]) for v in (n._figures("https://x/bank.xml"), n._figures("https://x/firm.xml"))] == [(5e9, 1e9), (7e9, -2e9)]
    texts.clear()
    assert n._figures("https://x/bank.xml")["profit"] == 1e9                                                                 # a filing never changes: asked only once
