"""The facts beyond prices: known before the open, right numbers from NSE's files, and a safe answer when a file is missing."""
import io
import json
import zipfile
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tradelab import day_brain as b, day_facts as f
from tradelab.market import previous_trading_day

D = date(2026, 12, 28)
NAMES = [f"S{j:02d}" for j in range(36)]


@pytest.fixture()
def market(con, monkeypatch):
    """36 stocks, 110 sessions; S01 splits 2 for 1 near the end; the first 20 have futures and options."""
    monkeypatch.setattr(f, "ALIKE_DAYS", 50)
    monkeypatch.setattr(f, "industry", lambda: {s: "ABC"[j % 3] for j, s in enumerate(NAMES)})
    monkeypatch.setattr(f.bhavcopy, "load_limits", lambda d: pd.DataFrame([{"date": d.isoformat(), "symbol": f"Y{i}", "band": 5.0, "watch": ""} for i in range(120)]))
    con.executescript(f.SCHEMA)
    rng, d, days = np.random.default_rng(5), previous_trading_day(D), []
    for _ in range(110):
        days.append(d.isoformat())
        d = previous_trading_day(d)
    days.reverse()
    for j, s in enumerate(NAMES):
        c = 100.0 + j
        for i, x in enumerate(days):
            pc = c = c / 2 if j == 1 and i == 104 else c
            o = pc * (1 + rng.normal(0, .005))
            c = o * (1 + rng.normal(0, .015))
            vol = 1e6 * (1 + rng.random()) * (2 if j == 1 and i >= 104 else 1)
            con.execute("INSERT INTO daily_bars(symbol,date,series,open,high,low,close,prev_close,volume,turnover,trades,isin) VALUES (?,?,'EQ',?,?,?,?,?,?,?,?,'I1')",
                        (s, x, o, max(o, c) * 1.004, min(o, c) * .996, c, pc, vol, vol * (o + c) / 2, int(9000 * (1 + rng.random()))))
            con.execute("INSERT INTO delivery(symbol,date,deliv_qty,deliv_pct) VALUES (?,?,?,?)", (s, x, vol * .4, 30 + 20 * rng.random()))
            if j < 20:
                q = 1e5 * (1 + rng.random(9))
                con.execute(f"INSERT INTO fo_facts VALUES ({','.join('?' * (len(f.FO_COLS) + 2))})",
                            (x, s, c * (1.002 + rng.normal(0, .001)), c * 1.004, *q[:3], 5 + i % 20, *q[3:], .05 + .01 * rng.random(), .001, .02 * rng.random(), .01))
            if rng.random() < .3:
                f.save_news(con, [(s, f"{date.fromisoformat(x):%d-%b-%Y} {rng.integers(7, 23):02d}:10:00", rng.choice(["Press Release", "Financial Result Updates", "Trading Window"]), "")])
    return con, days


def test_nothing_from_the_future_is_used(market):
    con, days = market
    day = days[100]                                                  # four sessions before the split
    p, rank, _ = b.panel(con)
    full, fo, _ = f.table(con, p, rank)
    for t in ("daily_bars", "delivery", "fo_facts"):
        con.execute(f"DELETE FROM {t} WHERE date>=?", (day,))
    con.execute("DELETE FROM announcements WHERE at>?", (day + " 09:00:00",))
    p, rank2, _ = b.panel(con)
    then, fo2, _ = f.table(con, p, rank2, upcoming=day, last_only=True)
    assert list(rank2.columns) == list(rank.columns) and (fo2[-1] == fo[100]).all() and fo2[-1].sum() == 20
    for n in f.NAMES:
        np.testing.assert_allclose(then[n][-1], full[n][100], atol=1e-5, err_msg=n)
    used = [n for n in f.NAMES if np.abs(then[n][-1]).max() > 0]
    assert len(used) > 65 and {"alike 5d", "industry 1d", "put money share", "deliv%", "night press"} <= set(used)


def test_a_split_does_not_look_like_a_flood_of_shares(market):
    con, days = market
    p, rank, _ = b.panel(con)
    x, *_ = f.price_facts(con, p, rank)
    k = days[104]
    assert 0.5 < x["delivered vs 20d"].loc[k, "S01"] < 1.6 and abs(x["close vs delivered vwap 20"].loc[k, "S01"]) < .2


def test_news_belongs_to_the_day_that_could_use_it(con):
    con.executescript(f.SCHEMA)
    f.save_news(con, [("A", "24-Dec-2026 16:10:00", "Outcome of Board Meeting", ""), ("B", "24-Dec-2026 11:00:00", "Financial Result Updates", ""),
                      ("C", "27-Dec-2026 20:00:00", "Press Release", "the company has received an order worth Rs 90 crore"),
                      ("D", "28-Dec-2026 08:59:00", "Credit Rating", "rating downgraded"), ("E", "28-Dec-2026 09:30:00", "Press Release", ""),
                      ("F", "26-Dec-2026 10:00:00", "Trading Window", ""), ("", "x", "", ""), ("G", "bad", "Press Release", "")])
    cols = list("ABCDEF")
    z = f.news_facts(con, ["2026-12-23", "2026-12-24"], cols, "2026-12-28", np.ones((3, 6)), np.ones((3, 6), bool))
    on = {n: "".join(c for c, v in zip(cols, z[n][-1]) if v > 0) for n in f.NEWS}
    assert on["night results"] == "A" and on["day results"] == "B" and on["night orders"] == "C" and on["night rating"] == on["night bad words"] == "D"
    assert on["night press"] == "" and on["night count"] == "ACD" and all(abs(z[n][0]).max() == 0 for n in f.NEWS)


def _zip(df):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("fo.csv", df.to_csv(index=False))
    return out.getvalue()


def test_both_futures_file_formats_give_the_same_numbers():
    rows = [("FUTSTK", "29-Dec-2026", 0, "XX", 102, 5e7, 1000, 100), ("FUTSTK", "28-Jan-2027", 0, "XX", 103, 1e7, 500, -50)]
    rows += [("OPTSTK", "29-Dec-2026", k, cp, px, 1e6, 200, 20) for k, cp, px in ((95, "PE", 1), (95, "CE", 8), (102, "PE", 2), (102, "CE", 3), (110, "PE", 9), (110, "CE", .5))]
    old = pd.DataFrame(rows, columns=["INSTRUMENT", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP", "CLOSE", "VAL", "OPEN_INT", "CHG_IN_OI"])
    old = old.assign(SYMBOL="ABC", SETTLE_PR=old["CLOSE"], VAL_INLAKH=old["VAL"] / 1e5).drop(columns="VAL")
    new = pd.DataFrame({"FinInstrmTp": old["INSTRUMENT"].map({"FUTSTK": "STF", "OPTSTK": "STO"}), "TckrSymb": "ABC", "StrkPric": old["STRIKE_PR"], "OptnTp": old["OPTION_TYP"],
                        "XpryDt": pd.to_datetime(old["EXPIRY_DT"], format="%d-%b-%Y").dt.date, "ClsPric": old["CLOSE"], "SttlmPric": old["CLOSE"],
                        "TtlTrfVal": old["VAL_INLAKH"] * 1e5, "OpnIntrst": old["OPEN_INT"], "ChngInOpnIntrst": old["CHG_IN_OI"]})
    a, c = (f.fo_day(_zip(x), date(2026, 12, 24)).iloc[0].to_dict() for x in (old, new))
    assert a == c and a["s1"] == 102 and a["f2"] == 103 and a["foi"] == 1500 and a["fdoi"] == 50 and a["dte"] == 5 and a["coi"] == a["poi"] == 600
    assert a["straddle"] == pytest.approx(5 / 102) and a["pwing"] == pytest.approx(1 / 102) and a["cwing"] == pytest.approx(.5 / 102)


def test_missing_files_are_fetched_once_and_reported(market, monkeypatch):
    con, days = market
    con.execute("DELETE FROM fo_facts WHERE date IN (?,?)", (days[-1], days[-3]))
    monkeypatch.setattr(f, "fetch_news", lambda c, first, last: 0)
    asked = []

    def day(blob, d):
        asked.append(d.isoformat())
        if d.isoformat() == days[-1]:
            raise f.bhavcopy.NotPublished("not yet")
        return pd.DataFrame([{"date": d.isoformat(), "symbol": f"X{i}", **dict.fromkeys(f.FO_COLS, 1.0)} for i in range(120)])
    monkeypatch.setattr(f, "fo_blob", lambda d: b"")
    monkeypatch.setattr(f, "fo_day", day)
    monkeypatch.setattr(f, "MANY", 20)
    miss = f.prepare(con, days, D)
    assert sorted(asked) == [days[-3], days[-1]] and days[-1] in miss["futures and options"] and "delivery" not in miss
    asked.clear()
    assert "futures and options" in f.prepare(con, days, D) and asked == [days[-1]]


def test_the_brain_uses_the_new_facts_and_falls_back_to_prices(market, monkeypatch):
    con, days = market
    names = ["alpha101.alpha_012", "academic.high52w"]
    w = {"anchor": {"date": days[-2], "level": {}}, "columns": [], "weights": dict.fromkeys(names, .01), "next_day": dict.fromkeys(names, .01),
         "full": {**{n: [0, 0, 0, 0] for n in names}, "fact:deliv%": [-1, 0, 1, 0], "fact:put money share": [0, -9, 0, 0]}}
    monkeypatch.setattr(b, "weights", lambda: w)
    monkeypatch.setattr(b, "trees", dict)                                         # their own test: test_day_brain.py
    monkeypatch.setattr(b, "MIN_WINDOW", 100)
    monkeypatch.setattr(f, "MANY", 20)
    r = b.pick(con, D)
    low = [x[0] for x in con.execute("SELECT symbol FROM fo_facts WHERE date=? ORDER BY pval/(pval+cval) LIMIT 4", (days[-1],))]
    assert r["brain"].startswith("prices, futures") and set(low) <= {s for s, _ in r["picks"]} and r["facts"][low[0]][0][0] == "put money share"
    assert json.dumps(r) and len(r["calls"]["up"]) == b.CALLS
    assert "strength" not in r and r["refused"] == {}
    con.execute("DELETE FROM kv")
    con.execute("INSERT INTO limits VALUES (?,?,5,'')", (days[-1], low[0]))       # a broker would not take this order: the next best stock instead
    r = b.pick(con, D)
    assert low[0] not in {s for s, _ in r["picks"]} and r["refused"] == {low[0]: "price limit 5%"} and len(r["picks"]) == b.NAMES + b.SPARES
    con.execute("DELETE FROM kv")
    w["strength"] = {"middle": 1e-9, "strong_from": 1.0, "strong": {"won_pct": 61}, "weak": {"won_pct": 53}}
    assert b.pick(con, D)["strength"]["day"] == "strong"
    con.execute("DELETE FROM kv")
    con.execute("DELETE FROM fo_facts WHERE date=?", (days[-1],))
    r = b.pick(con, D)
    assert r["brain"] == "prices only" and "futures and options" in r["missing"] and "facts" not in r


def test_industry_list_is_readable():
    f.industry.cache_clear()
    x = f.industry()
    assert len(x) > 1000 and x["RELIANCE"] and x["SBIN"] == "Financial Services"


BANDS = """Symbol,Series,Security Name,Band,Remarks
TIGHT,EQ,A,5,-
TEN,EQ,B,10,-
FREE,EQ,C,20,-
FUT,EQ,D,No Band,-
FUT2,EQ,D,No Band,-
LOCKED,BE,E,5,-
SMALL,SM,F,20,-
WATCHED,EQ,G,20,-"""
WATCH = """ScripCode,Symbol,Nse Exclusive,Status,Series,GSM,Long_Term_Additional_Surveillance_Measure (Long Term ASM),Unsolicited_SMS,Short_Term_Additional_Surveillance_Measure (Short Term ASM),ESM
NA,TIGHT,N,A,EQ,100,100,100,100,100
NA,FREE,N,A,EQ,100,100,100,100,100
NA,FUT,N,A,EQ,100,100,100,1,100
NA,FUT2,N,A,EQ,100,100,100,2,100
NA,TEN,N,A,EQ,100,100,100,1,100
NA,WATCHED,N,A,EQ,0,1,100,100,100
NA,LOCKED,N,A,BE,100,4,100,100,100"""


def test_only_stocks_that_a_broker_lets_us_sell_short(con):
    con.executescript(f.SCHEMA)
    read = lambda t: pd.read_csv(io.StringIO(t), dtype=str)  # noqa: E731
    x = f.bhavcopy.parse_limits(read(BANDS), read(WATCH), date(2026, 12, 24))
    assert list(x["symbol"]) == ["FUT", "FUT2", "LOCKED", "TEN", "TIGHT", "WATCHED"] and x.set_index("symbol")["watch"]["WATCHED"] == "GSM 0, long-term ASM 1"
    f.store._upsert(con, "limits", ["date", "symbol", "band", "watch"], x)
    for s in ("FUT", "FUT2"):
        con.execute("INSERT INTO fo_facts(date, symbol, foi) VALUES ('2026-12-24', ?, 5)", (s,))
    want = {"FUT2": "on NSE's watch list (short-term ASM 2)", "LOCKED": "delivery only", "TEN": "on NSE's watch list (short-term ASM 1)",
            "TIGHT": "price limit 5%", "WATCHED": "on NSE's watch list (GSM 0, long-term ASM 1)"}
    assert b.refused(con, D) == want and b.refused(con, date(2026, 12, 24)) == {}          # known in the evening, so it counts from the next session on
    from tradelab.research_brain import banned
    m = banned(con, ["2026-12-23", "2026-12-24", "2026-12-28"], ["FREE", "TIGHT", "FUT", "FUT2"])
    assert m.tolist() == [[False] * 4, [False] * 4, [False, True, False, True]]
    old = f.bhavcopy.parse_limits(read(BANDS), None, date(2021, 1, 5))                     # no watch lists in the archive then
    assert list(old["symbol"]) == ["LOCKED", "TEN", "TIGHT"] and set(old["watch"]) == {""}


def test_a_page_that_is_not_the_file_is_asked_for_again(monkeypatch, tmp_path):
    bh, asked = f.bhavcopy, []

    def fetch(url, file):
        asked.append(url)
        file.write_bytes(b"<html>busy</html>")
        return file.read_bytes()
    monkeypatch.setattr(bh, "_fetch", fetch)
    monkeypatch.setattr(bh, "_cache", lambda kind, d, suffix: tmp_path / f"{kind}.{suffix}")
    with pytest.raises(bh.NotPublished):
        bh.load_limits(date(2026, 12, 24))
    with pytest.raises(bh.NotPublished):
        bh.load_delivery(date(2026, 12, 24))
    with pytest.raises(bh.NotPublished):
        bh.load_limits(date(2019, 12, 24))
    assert len(asked) == 2 and not list(tmp_path.iterdir())
