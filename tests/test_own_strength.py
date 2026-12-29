"""The own-strength rule of the main swing book: the score, the brakes, and the live book that follows them."""
import numpy as np
import pandas as pd
import pytest

from tradelab import momentum_book as mb
from tradelab import own_strength as o
from tradelab.data.corp_actions import factor


def _market(con, n_days=330, n_sym=40, seed=3):
    """40 stocks that follow the market more or less; the high numbers also rise on their own."""
    rng = np.random.default_rng(seed)
    days = [d.date() for d in pd.bdate_range("2025-01-01", periods=n_days)]
    m, beta, own = rng.normal(0.0004, 0.008, n_days), rng.uniform(.5, 1.8, n_sym), np.linspace(-.0005, .0015, n_sym)
    move = own + np.outer(m, beta) + rng.normal(0, .006, (n_days, n_sym))
    close = 100 * np.cumprod(1 + move, 0)
    rows = []
    for j in range(n_sym):
        for i, d in enumerate(days):
            before, c = close[i - 1, j] if i else 100.0, close[i, j]
            op = before * (1 + move[i, j] / 3)
            rows.append((f"S{j:02d}", d.isoformat(), "EQ", op, max(op, c) * 1.004, min(op, c) * .996, c, before, 1000, 1000 * (op + c) / 2 * (1 + j / 100), 10, f"INE{j:09d}"))
    con.executemany("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover, trades, isin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT INTO index_bars(name, date, close) VALUES ('Nifty 50', ?, 100)", [(d.isoformat(),) for d in days])
    return days


@pytest.fixture()
def own(monkeypatch):
    c = {"enabled": True, "capital": 1000000, "top": 5, "universe": 200, "halves": 2, "cycle": 21, "offset": 10, "stop_pct": 25, "rule": "own", "rule_from": "",
         "swing_target": 25, "weak_share": .5, "check": 5, "step": .2, "band": .25}
    monkeypatch.setattr(mb, "cfg", lambda: c)
    monkeypatch.setattr(mb, "fill_history", lambda con, d, **k: 0)
    monkeypatch.setattr(mb, "BUY_AT_CLOSE", "")
    return c


def _funds(con, own, days, jump=None):
    """A gold fund (its first trade of the day is a stray price; from `jump` on it is worth 39% more) and an overnight fund."""
    own |= {"gold": "GOLD", "gold_part": .25, "gold_band": .05, "idle": "NIGHT", "funds_from": ""}
    for s, rise in (("GOLD", .0004), ("NIGHT", .0002)):
        px = [100 * (1 + rise) ** i * (1.39 if jump and s == "GOLD" and i >= jump else 1) for i in range(len(days) + 1)]
        con.executemany("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover, trades, isin) VALUES (?,?,'EQ',?,?,?,?,?,?,?,10,?)",
                        [(s, d.isoformat(), a * .93, b * 1.01, a * .93, b, a, 10000, 10000 * b, "INF" + s) for d, a, b in zip(days, px, px[1:])])


def _parts(con, half, d):
    """Shares of the half's money: (stocks, gold, overnight, cash)."""
    cash = mb._cash(con)[half]
    nav = mb._nav(con, half, d, cash)[1]
    worth = {r[0]: r[1] * mb._last_close(con, r[0], d) for r in con.execute("SELECT symbol, qty FROM mom_positions WHERE half=?", (half,)).fetchall()}
    gold, night = worth.pop("GOLD", 0), worth.pop("NIGHT", 0)
    return sum(worth.values()) / nav, gold / nav, night / nav, cash / nav


def _adds_up(con, d):
    for h, cash in mb._cash(con).items():
        saved = con.execute("SELECT nav, cash FROM mom_nav WHERE date=? AND half=?", (d, h)).fetchone()
        assert cash > -1 and saved["nav"] == pytest.approx(mb._nav(con, h, d, cash)[1], abs=1) and saved["cash"] == pytest.approx(cash, abs=1)


def test_score_prefers_a_stock_that_rises_on_its_own():
    rng = np.random.default_rng(1)
    m = rng.normal(0, .01, 252)
    m += .0015 - m.mean()                                                           # a good year for the market
    wild, steady = 2 * m + rng.normal(0, .003, 252), .5 * m + .0010 + rng.normal(0, .003, 252)
    x = np.c_[wild, steady, np.tile(m[:, None], 20) + rng.normal(0, .003, (252, 20))]
    s, alone = o.score(x)
    assert (1 + wild).prod() > (1 + steady).prod() and s[1] > s[0]                 # the wild one rose more, but only with the market
    assert alone[1] > .0005 > abs(alone[0]) and s[1] == max(s)


def test_share_is_cut_by_wild_stocks_and_by_a_weak_market():
    assert o.share(.20, False) == 1 and o.share(.50, False) == .5 and o.share(.20, True) == .5 and o.share(.50, True) == .25
    assert o.swing(np.full((60, 20), .001)) == pytest.approx(0, abs=1e-12)


def test_live_list_is_the_tested_list(con, own):
    days = _market(con)
    t = o.tables(con)
    for k in (270, 300, 329):
        got = [p["symbol"] for p in mb.picks(con, days[k].isoformat(), own=True)]
        assert got == [t.names[j] for j in t.own(k, 5)]


def test_the_new_rule_starts_on_its_day_and_leaves_the_past_alone(con, own):
    days = _market(con)
    own["rule_from"] = days[272].isoformat()
    assert "in the year to last month" in str([mb.run(con, days[270]), con.execute("SELECT note FROM mom_orders").fetchone()[0]])
    r = mb.run(con, days[271])
    assert not r["decisions"] and r["fills"]["bought"] == 5
    r = mb.run(con, days[272])                                                      # the second evening: the first half decides anew
    assert [x["half"] for x in r["decisions"]] == [0] and r["decisions"][0]["share"] == 1
    notes = [x[0] for x in con.execute("SELECT note FROM mom_orders WHERE decided_on=? AND side='BUY'", (days[272].isoformat(),))]
    assert all("on its own" in n or n == "back to an equal part" for n in notes)
    assert not mb.run(con, days[273])["decisions"] and {x["symbol"] for x in mb.view(con)["positions"]} == set(mb._state(con)["0"]["names"])
    for k in range(274, 283):
        r = mb.run(con, days[k])
    assert [x["half"] for x in r["decisions"]] == [1] and mb.view(con)["brake"]["0"]["share"] == 1


def test_brake_sells_half_in_a_weak_market_and_buys_back_later(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    q0 = {r["symbol"]: (r["qty"], r["avg_price"]) for r in con.execute("SELECT symbol, qty, avg_price FROM mom_positions WHERE half=0")}
    con.execute("UPDATE index_bars SET close=90 WHERE date>=? AND date<?", (days[272].isoformat(), days[277].isoformat()))
    did = {}
    for k in range(272, 282):
        r = mb.run(con, days[k])
        _adds_up(con, days[k].isoformat())
        did[k] = (r["brake"], r["fills"]["sold"], r["fills"]["bought"])
    assert [k for k in did if did[k][0]] == [275, 280]                              # looked at every 5 sessions after the decision
    assert did[275][0][0]["share"] == .5 and "below its 200-day average" in did[275][0][0]["why"] and did[276][1] == 5
    sold = con.execute("SELECT symbol, qty, pnl, fill_price, charges FROM mom_orders WHERE side='SELL' AND status='filled'").fetchall()
    for x in sold:
        q, avg = q0[x["symbol"]]
        assert x["qty"] == pytest.approx(q / 2, rel=.12) and x["pnl"] == pytest.approx(x["qty"] * (x["fill_price"] - avg) - x["charges"], abs=2)
    assert did[280][0][0]["share"] == 1 and did[281][2] == 10                          # five of them are the second half's first stocks
    inv, nav = mb._nav(con, 0, days[281].isoformat(), mb._cash(con)[0])
    assert inv / nav > .95 and {r[0] for r in con.execute("SELECT symbol FROM mom_positions WHERE half=0")} == set(q0)


def test_a_company_that_changed_its_name_keeps_its_history(con, own):
    """HEG is HEGAM since September 2026. Without its old prices it would be missing from the list for a year."""
    days = _market(con)
    d = days[290].isoformat()
    want, brake = mb.picks(con, d, own=True), mb.brake(con, d, [f"S{j}" for j in range(30, 40)])
    plain = [p["symbol"] for p in mb.picks(con, d)]
    for name, first, last in (("A39", 0, 150), ("B39", 150, 260), ("OLD38", 0, 270)):                     # S39 had two older names, one of them inside the brake's 60 days
        con.execute("UPDATE daily_bars SET symbol=? WHERE symbol=? AND date>=? AND date<?", (name, "S39" if "39" in name else "S38", days[first].isoformat(), days[last].isoformat()))
    con.execute("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover, trades, isin) VALUES ('A39',?,'EQ',5,5,5,5,5,10,50,1,'INEOTHER')",
                (days[285].isoformat(),))                                                        # another company uses the free symbol later
    assert mb.picks(con, d, own=True) == want and [p["symbol"] for p in mb.picks(con, d)] == plain and "S39" in [p["symbol"] for p in want]
    assert mb.brake(con, d, [f"S{j}" for j in range(30, 40)]) == brake
    t = o.tables(con)
    assert {"B39", "OLD38"}.isdisjoint(t.names) and [t.names[j] for j in t.own(290, 5)] == [p["symbol"] for p in want]


def test_wild_stocks_get_less_money(con, own):
    days = _market(con)
    con.execute("UPDATE daily_bars SET close=prev_close*(1+(close/prev_close-1)*6) WHERE date>=?", (days[205].isoformat(),))
    b = mb.brake(con, days[270].isoformat(), [f"S{j}" for j in range(30, 40)])
    assert b["swing_pct"] > 40 and b["share"] < .65 and not b["weak"]


def test_stop_loss_sells_everything_although_only_a_part_was_to_be_sold(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    s = con.execute("SELECT symbol FROM mom_positions").fetchone()[0]
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, qty, status, note) VALUES (?,0,?,'SELL',3,'pending','part')", (days[272].isoformat(), s))
    con.execute("UPDATE daily_bars SET close=close*.7, low=low*.6 WHERE symbol=? AND date=?", (s, days[272].isoformat()))
    assert mb._stops(con, 0, days[272].isoformat()) == [s]
    x = con.execute("SELECT qty, note FROM mom_orders WHERE symbol=? AND side='SELL'", (s,)).fetchall()
    assert len(x) == 1 and x[0]["qty"] is None and x[0]["note"].startswith("stop-loss")


def test_a_demerger_is_no_loss_and_a_real_crash_counts_at_once(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    a, b = [r[0] for r in con.execute("SELECT symbol FROM mom_positions ORDER BY symbol")][:2]
    v0 = {s: con.execute("SELECT qty FROM mom_positions WHERE symbol=?", (s,)).fetchone()[0] * mb._last_close(con, s, days[271].isoformat()) for s in (a, b)}
    d = days[272].isoformat()
    con.execute("UPDATE daily_bars SET open=open*.4, high=high*.4, low=low*.4, close=close*.4, turnover=turnover*.4 WHERE symbol=? AND date>=?", (a, d))
    con.execute("UPDATE daily_bars SET close=prev_close*.45, low=prev_close*.4, open=prev_close*.95, turnover=volume*prev_close*.6 WHERE symbol=? AND date=?", (b, d))
    r = mb.run(con, days[272])
    v1 = {s: con.execute("SELECT qty FROM mom_positions WHERE symbol=?", (s,)).fetchone()[0] * mb._last_close(con, s, d) for s in (a, b)}
    assert r["unlisted"] == [a] and v1[a] == pytest.approx(v0[a], rel=.002)          # same money, more shares
    assert v1[b] == pytest.approx(v0[b] * .45, rel=.02) and r["stops"] == [b]
    q0 = con.execute("SELECT qty FROM mom_orders WHERE symbol=? AND side='BUY'", (a,)).fetchone()[0]
    con.execute("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor) VALUES (?,?,0.4)", (a, d))      # NSE lists it late: not counted twice, only made exact
    for k in (273, 274):
        mb.run(con, days[k])
        assert con.execute("SELECT qty FROM mom_positions WHERE symbol=?", (a,)).fetchone()[0] == pytest.approx(q0 / .4, abs=1)


def test_two_notices_on_one_day_count_both(con, monkeypatch):
    """Bosch, 23 Dec 2026: bonus 3:1 and a split from Rs 10 to Rs 2 on the same day."""
    from datetime import date

    from tradelab.data import corp_actions

    class Answer:
        status_code = 200

        def json(self):
            return [{"symbol": "BOSCHLTD", "exDate": "23-Dec-2026", "subject": s} for s in
                    ("Bonus 3:1", "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", "Bonus 3:1", "Interim Dividend - Rs 90 Per Share")]
    monkeypatch.setattr(corp_actions, "shared", lambda: type("H", (), {"get": lambda self, url, **k: Answer()})())
    assert corp_actions.fetch(con, date(2026, 12, 1), date(2026, 12, 31)) == 1
    assert con.execute("SELECT factor FROM corp_actions WHERE symbol='BOSCHLTD'").fetchone()[0] == pytest.approx(.05)


def test_an_incomplete_split_notice_is_no_loss(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    a, q = con.execute("SELECT symbol, qty FROM mom_positions ORDER BY symbol").fetchone()
    d = days[272].isoformat()
    con.execute("UPDATE daily_bars SET open=open*.05, high=high*.05, low=low*.05, close=close*.05 WHERE symbol=? AND date>=?", (a, d))
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor, subject) VALUES (?,?,0.25,'Bonus 3:1')", (a, d))
    r = mb.run(con, days[272])
    assert r["unlisted"] == [a] and not r["stops"] and con.execute("SELECT qty FROM mom_positions WHERE symbol=?", (a,)).fetchone()[0] == pytest.approx(q * 20, rel=.03)


def test_a_later_repair_of_prices_does_not_rewrite_the_past(con, own):
    """The cloud job plays all evenings again from the start: decisions already made are taken as they were."""
    from tradelab import cloud_day
    days = _market(con)
    for k in range(270, 277):
        mb.run(con, days[k])
    first, nav = {r[0] for r in con.execute("SELECT symbol FROM mom_positions")}, con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=?", (days[276].isoformat(),)).fetchone()[0]
    con.execute("DELETE FROM kv WHERE k='cloud_day_root'")
    con.execute("INSERT INTO kv(k, v) VALUES ('cloud_day_root', '1')")
    con.execute("UPDATE daily_bars SET close=prev_close*1.2 WHERE symbol='S05' AND date IN (SELECT DISTINCT date FROM daily_bars ORDER BY date LIMIT 60 OFFSET 100)")   # S05 now looks strongest
    assert mb.picks(con, days[270].isoformat(), own=True)[0]["symbol"] == "S05"
    cloud_day.start_clean(con)
    assert not con.execute("SELECT 1 FROM mom_positions").fetchone()
    for k in range(270, 277):
        mb.run(con, days[k])
    assert {r[0] for r in con.execute("SELECT symbol FROM mom_positions")} == first
    assert con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=?", (days[276].isoformat(),)).fetchone()[0] == pytest.approx(nav, abs=1)


def test_a_lower_price_after_a_long_halt_is_a_real_loss(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    a, q = con.execute("SELECT symbol, qty FROM mom_positions ORDER BY symbol").fetchone()
    con.execute("DELETE FROM daily_bars WHERE symbol=? AND date IN (?,?)", (a, days[272].isoformat(), days[273].isoformat()))
    con.execute("UPDATE daily_bars SET open=open*.4, high=high*.4, low=low*.4, close=close*.4, turnover=turnover*.4 WHERE symbol=? AND date>=?", (a, days[274].isoformat()))
    before, got = mb._last_close(con, a, days[271].isoformat()), []
    for k in range(272, 278):
        r = mb.run(con, days[k])
        got.append((mb._last_close(con, a, days[k].isoformat()) / before, r["unlisted"], r["stops"]))
    assert not any(u for _, u, _ in got) and [round(x) for x, _, _ in got] == [1, 1, 1, 1, 0, 0] and got[4][2] == [a]      # believed after 3 sessions, then stopped


def test_a_company_with_a_new_symbol_stays_in_the_book(con, own):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    s, q = con.execute("SELECT symbol, qty FROM mom_positions").fetchone()
    con.execute("UPDATE daily_bars SET symbol='NEWNAME' WHERE symbol=? AND date>=?", (s, days[272].isoformat()))
    r = mb.run(con, days[272])
    assert r["renamed"] == [f"{s} is now NEWNAME"] and not r["no_price"] and "NEWNAME" in mb._state(con)["0"]["names"]
    assert con.execute("SELECT qty FROM mom_positions WHERE symbol='NEWNAME'").fetchone()[0] == q
    assert "NEWNAME" in [p["symbol"] for p in mb.picks(con, days[272].isoformat(), own=True)]                  # its year of prices came along
    con.execute("DELETE FROM daily_bars WHERE symbol='NEWNAME' AND date=?", (days[273].isoformat(),))
    assert mb.run(con, days[273])["no_price"] == ["NEWNAME"]


def test_the_nightly_rebuild_knows_the_new_symbol_too(con, own):
    """The cloud job plays all evenings again: the kept lists of the days before the change of name must find the stock's prices."""
    from tradelab import cloud_day
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    s = con.execute("SELECT symbol FROM mom_positions").fetchone()[0]
    con.execute("UPDATE daily_bars SET symbol='NEWNAME' WHERE symbol=? AND date>=?", (s, days[272].isoformat()))
    mb.run(con, days[272])
    book = lambda: ({r[0]: r[1] for r in con.execute("SELECT symbol, qty FROM mom_positions")}, con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=?", (days[272].isoformat(),)).fetchone()[0])
    first = book()
    con.execute("INSERT OR REPLACE INTO kv(k, v) VALUES ('cloud_day_root', '1')")
    cloud_day.start_clean(con)
    for k in range(270, 273):
        mb.run(con, days[k])
    assert "NEWNAME" in first[0] and book()[0] == first[0] and book()[1] == pytest.approx(first[1], abs=1)


def test_an_order_waits_for_a_company_that_changes_its_name(con, own):
    days = _market(con)
    s = mb.run(con, days[270])["decisions"][0]["buy"][0]
    con.execute("UPDATE daily_bars SET close=prev_close*1.1, high=prev_close*1.1 WHERE symbol=? AND date=?", (s, days[271].isoformat()))      # at the upper limit: nobody sells
    assert mb.run(con, days[271])["fills"]["waiting"] == 1
    con.execute("UPDATE daily_bars SET symbol='NEWNAME' WHERE symbol=? AND date>=?", (s, days[272].isoformat()))
    r = mb.run(con, days[272])
    assert r["renamed"] == [f"{s} is now NEWNAME"] and r["fills"]["bought"] == 1 and con.execute("SELECT 1 FROM mom_positions WHERE symbol='NEWNAME'").fetchone()


def test_a_new_list_replaces_orders_that_still_wait(con, own):
    """Otherwise a part sale that could not be done and the same part in the new list would both be sold."""
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    s, q = con.execute("SELECT symbol, qty FROM mom_positions").fetchone()
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, qty, status, note) VALUES (?,0,?,'SELL',3,'pending','part')", (days[280].isoformat(), s))
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) VALUES (?,1,?,'BUY',5000,'pending','other half')", (days[280].isoformat(), s))
    top = [{"rank": 1, "symbol": s, "own_pct": 1.0}]
    mb._decide(con, 0, days[291].isoformat(), mb._cash(con)[0], top, {"share": 1.0, "swing_pct": 10.0, "weak": False})
    got = {r["half"]: r["status"] for r in con.execute("SELECT half, status FROM mom_orders WHERE decided_on=?", (days[280].isoformat(),))}
    assert got == {0: "cancelled", 1: "pending"}


def test_the_stop_counts_from_the_price_we_paid(con, own):
    """New stocks are bought at the close, so the 25% are counted from the close of that day, as in the 20-year test."""
    days = _market(con)
    mb.run(con, days[270])
    s = mb._state(con)["0"]["names"][0]
    con.execute("UPDATE daily_bars SET open=prev_close*.9, low=prev_close*.89 WHERE symbol=? AND date=?", (s, days[271].isoformat()))          # opened 10% lower, closed as usual
    mb.run(con, days[271])
    paid, d = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND date=?", (s, days[271].isoformat())).fetchone()[0], days[272].isoformat()
    for part, sold in ((.77, []), (.74, [s])):                                          # 74% of the closing price is still 82% of the opening price
        con.execute("UPDATE daily_bars SET open=?, high=?, low=?, close=? WHERE symbol=? AND date=?", (paid * .97, paid, paid * part * .99, paid * part, s, d))
        assert mb._stops(con, 0, d) == sold


def test_split_notices_in_all_of_nses_wordings():
    for text, f in (("Bonus 1:1", .5), ("Bonus- 1:2", 2 / 3), ("Intdiv-Rs 3persh/Bonus1:1", .5), (" Fv Splt Frm Rs 10 To Rs 2", .2), ("Bonus Issue 1 : 1", .5),
                    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share", .1), ("Bonus 1:1 And Face Value Split From Rs.10/- To Rs.5/-", .25),
                    ("Fv Spl-Rs10tors2/Bon-1:1", .1), ("Dividend - Rs 5 Per Share", None), ("Sch Of Agmt- Bonus Deb1:1", None), ("Bonus NCRPS 1:1", None), ("Rights 1:1 @ Premium Rs 90/-", None)):
        assert factor(text) == (pytest.approx(f) if f else None), text


def test_the_test_itself(con, own):
    """A half that never trades again earns what its stocks earn; the study compares both rules."""
    days = _market(con, n_days=400)
    t = o.tables(con)
    x = o.book(t, 0, True, top=5, cycle=1000, check=1000, stop=None, cost=0.0)
    names = t.own(o.FIRST, 5)
    want = (t.day[o.FIRST + 1, names] * 0 + t.growth[-1, names] / t.growth[o.FIRST + 1, names]).mean() - 1
    assert np.prod(1 + x) - 1 == pytest.approx(want, abs=1e-9) and len(days) == len(x)
    s = o.study(t, starts=(0, 5))
    (one,) = s.values()
    assert set(one) == {"old", "new", "beyond_the_old_rule"} and one["new"]["worst_fall_pct"] <= 0


def test_a_quarter_is_in_gold_and_no_money_lies_idle(con, own):
    days = _market(con)
    _funds(con, own, days)
    for k in range(270, 300):
        d, r = days[k].isoformat(), mb.run(con, days[k])
        _adds_up(con, d)
        assert not {"GOLD", "NIGHT"} & {s for x in r["decisions"] for s in (*x["buy"], *x["sell"], *x["keep"], *x["sized"])} and not r["stops"]
        first, second = _parts(con, 0, d), _parts(con, 1, d)
        if k == 270:
            assert first == second == (0, 0, 0, 1) and r["funds"] == ["GOLD", "NIGHT"]
        elif k <= 280:                                                                  # the second half still waits for its first list, its money does not
            assert first == pytest.approx((.75, .25, 0, 0), abs=.03) and second == pytest.approx((0, .25, .745, .005), abs=.01)
        else:                                                                           # the overnight fund paid for its stocks on the day they were bought
            assert first == pytest.approx((.75, .25, 0, 0), abs=.04) and second == pytest.approx((.75, .25, 0, 0), abs=.04)
    o1 = con.execute("SELECT fill_price, charges, qty FROM mom_orders WHERE symbol='GOLD' AND side='BUY' AND status='filled'").fetchone()
    assert o1["fill_price"] == round(100 * 1.0004 ** 272 * 1.0002, 2) and o1["charges"] / (o1["qty"] * o1["fill_price"]) < .0003       # at the close, no securities tax
    assert con.execute("SELECT COUNT(*) FROM mom_orders WHERE symbol IN ('GOLD', 'NIGHT') AND status='filled'").fetchone()[0] <= 6       # no trading back and forth


def test_gold_is_put_back_to_a_quarter_only_with_a_new_list(con, own):
    days = _market(con)
    _funds(con, own, days, jump=286)
    for k in range(270, 293):
        mb.run(con, days[k])
        if 286 <= k < 292:
            assert _parts(con, 0, days[k].isoformat())[1] > .29
    assert _parts(con, 0, days[292].isoformat())[1] == pytest.approx(.25, abs=.02)
    (sale,) = con.execute("SELECT * FROM mom_orders WHERE symbol='GOLD' AND side='SELL'").fetchall()
    assert sale["decided_on"] == days[291].isoformat() and sale["half"] == 0 and sale["pnl"] > 0


def test_the_brakes_move_money_into_the_overnight_fund(con, own):
    days = _market(con)
    _funds(con, own, days)
    con.execute("UPDATE index_bars SET close=90 WHERE date>=?", (days[272].isoformat(),))
    for k in range(270, 279):
        mb.run(con, days[k])
    assert _parts(con, 0, days[278].isoformat()) == pytest.approx((.375, .25, .37, .005), abs=.03)
    con.execute("DELETE FROM daily_bars WHERE symbol IN ('GOLD', 'NIGHT') AND date>=?", (days[279].isoformat(),))        # both funds stop trading: nothing breaks
    con.execute("UPDATE index_bars SET close=110 WHERE date>=?", (days[279].isoformat(),))
    for k in range(279, 300):
        mb.run(con, days[k])
        _adds_up(con, days[k].isoformat())
    assert not con.execute("SELECT 1 FROM mom_positions WHERE qty<=0").fetchone()


def test_a_split_of_the_gold_fund_is_no_loss(con, own):
    """19 Dec 2019: one unit became 100, NSE's list did not have it, and the first trade was 10% off."""
    days = _market(con)
    _funds(con, own, days)
    con.execute("UPDATE daily_bars SET open=open*.01, high=high*.01, low=low*.01, close=close*.01, prev_close=prev_close*.01, volume=volume*100 WHERE symbol='GOLD' AND date>=?", (days[285].isoformat(),))
    for k in range(270, 285):
        mb.run(con, days[k])
    before = _parts(con, 0, days[284].isoformat())
    assert mb.run(con, days[285])["unlisted"] == ["GOLD"] and _parts(con, 0, days[285].isoformat()) == pytest.approx(before, abs=.01)
    mb.run(con, days[286])
    assert _parts(con, 0, days[286].isoformat()) == pytest.approx(before, abs=.02)


def test_the_test_program_knows_gold_and_unused_money(con, own):
    _market(con, n_days=400)
    t = o.tables(con)
    names, g, n = t.own(o.FIRST, 5), np.full(400, .001), np.full(400, .0002)
    x = o.book(t, 0, True, top=5, cycle=1000, check=1000, stop=None, cost=0.0, gold=g, part=.25, idle=n)
    stocks, gold = (t.growth[-1, names] / t.growth[o.FIRST + 1, names]).mean(), 1.001 ** (400 - o.FIRST - 2)
    assert np.prod(1 + x) == pytest.approx(.75 * stocks + .25 * gold, abs=.002)
    t.weak = np.ones(400, bool)                                                           # only half of it may be in stocks: the rest waits in the overnight fund
    x = o.book(t, 0, True, top=5, cycle=1000, check=1000, stop=None, cost=0.0, gold=g, part=.25, idle=n)
    assert np.prod(1 + x) == pytest.approx(.375 * stocks + .25 * gold + .375 * 1.0002 ** (400 - o.FIRST - 2), abs=.002)


@pytest.mark.parametrize("funds", [False, True])
def test_the_loss_check_explains_every_rupee_of_every_day(con, own, funds):
    """Stocks bought twice, sold in parts, split, stopped: the rows of the day still add up to the change of the book's money."""
    from tradelab import autopsy
    days = _market(con)
    if funds:
        _funds(con, own, days)
    con.execute("UPDATE index_bars SET close=90 WHERE date>=? AND date<?", (days[272].isoformat(), days[286].isoformat()))
    s = "S38"
    con.execute("UPDATE daily_bars SET open=open*.5, high=high*.5, low=low*.5, close=close*.5 WHERE symbol=? AND date>=?", (s, days[279].isoformat()))
    con.execute("UPDATE daily_bars SET prev_close=prev_close*.5 WHERE symbol=? AND date>?", (s, days[279].isoformat()))
    seen, before = set(), None
    for k in range(270, 326):
        d = days[k].isoformat()
        r = mb.run(con, days[k])
        nav = con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=? AND half<10", (d,)).fetchone()[0]
        rows = autopsy.swing_trades(con, d, today=True)
        if before:                                                                             # prices are written down in whole paise: half a paisa a share
            traded = con.execute("SELECT COALESCE(SUM(qty), 0) FROM mom_orders WHERE fill_date=?", (d,)).fetchone()[0]
            assert sum(x["net"] for x in rows) == pytest.approx(nav - before, abs=3 + .005 * traded + (100 if r["unlisted"] else 0)), d       # and whole shares: half a share
        for x in rows:
            assert sum(x["parts"].values()) == pytest.approx(x["net"], abs=.02)
        seen |= {k for k in ("unlisted", "brake") if r[k]} | ({"sized"} if any(x.get("sized") for x in r["decisions"]) else set())
        before = nav
    parts = con.execute("SELECT COUNT(*) FROM mom_orders WHERE status='filled' AND note NOT LIKE 'rank%' AND note<>'no longer in the list'").fetchone()[0]
    assert {"unlisted", "brake"} <= seen and parts >= 10
    since = autopsy.swing_trades(con, d)                                                       # and since each purchase: held and sold together
    total = con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=? AND half<10", (d,)).fetchone()[0] - 1000000
    assert sum(x["net"] for x in since) == pytest.approx(total, rel=.01, abs=60)


def test_the_stop_is_checked_every_day_in_the_test_too(con, own):
    """A stock falls 30% on a day without any trading: the test sells it at the next open, like the live book."""
    days = _market(con, n_days=300)
    s = o.tables(con).names[o.tables(con).own(o.FIRST, 5)[0]]
    con.execute("UPDATE daily_bars SET close=close*.7, low=low*.6 WHERE symbol=? AND date=?", (s, days[265].isoformat()))
    con.execute("UPDATE daily_bars SET open=open*.7, high=high*.7, low=low*.7, close=close*.7, prev_close=prev_close*.7 WHERE symbol=? AND date>?", (s, days[265].isoformat()))
    t = o.tables(con)
    with_stop, without = (o.book(t, 0, True, top=5, cycle=1000, check=1000, stop=x) for x in (.25, None))
    k = o.FIRST + 6                                                                   # the session after the fall
    assert (with_stop[:k] == without[:k]).all() and with_stop[k] != without[k]
