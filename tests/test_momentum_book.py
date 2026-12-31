"""Momentum paper book: picks, next-open fills, the two halves, splits, series changes, and the research rule."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tradelab import momentum_book as mb
from tradelab import research_edge as re_


def _market(con, n_sym=30, n_days=300):
    """Stock S{i} rises i * 0.02% a day: the higher i, the stronger its momentum."""
    days = pd.bdate_range("2025-01-01", periods=n_days)
    rows = []
    for i in range(n_sym):
        px = 100.0
        for d in days:
            prev, px = px, px * (1 + i * 0.0002)
            rows.append((f"S{i:02d}", d.date().isoformat(), "EQ", px * 0.999, px * 1.01, px * 0.99, px, prev,
                         1000, 1e8 + i, 10, f"INE{i:09d}"))
    con.executemany("INSERT INTO daily_bars(symbol, date, series, open, high, low, close, prev_close, volume, turnover,"
                    " trades, isin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT INTO index_bars(name, date, close) VALUES ('Nifty 50', ?, 100)",
                    [(d.date().isoformat(),) for d in days])
    return [d.date() for d in days]


@pytest.fixture()
def small(monkeypatch):
    c = {"enabled": True, "capital": 1000000, "top": 5, "universe": 30, "halves": 2, "cycle": 21, "offset": 10}
    monkeypatch.setattr(mb, "cfg", lambda: c)
    monkeypatch.setattr(mb, "fill_history", lambda con, d, **k: 0)
    return c


def test_picks_are_the_strongest_names(con, small):
    days = _market(con)
    got = [p["symbol"] for p in mb.picks(con, days[-1].isoformat())]
    assert got == ["S29", "S28", "S27", "S26", "S25"]


def test_decide_then_fill_at_next_open_and_halves_take_turns(con, small):
    days = _market(con)
    start = 270
    r = mb.run(con, days[start])
    assert [x["half"] for x in r["decisions"]] == [0] and len(r["decisions"][0]["buy"]) == 5
    assert con.execute("SELECT COUNT(*) FROM mom_positions").fetchone()[0] == 0      # nothing bought at decision
    r = mb.run(con, days[start + 1])
    assert r["fills"]["bought"] == 5
    o = con.execute("SELECT fill_price, qty, charges FROM mom_orders WHERE symbol='S29'").fetchone()
    open_px = con.execute("SELECT open FROM daily_bars WHERE symbol='S29' AND date=?",
                          (days[start + 1].isoformat(),)).fetchone()[0]
    assert o["fill_price"] > open_px                                  # slippage against us
    assert o["qty"] * o["fill_price"] == pytest.approx(500000 / 5, rel=0.01)
    cash = mb._cash(con)
    assert cash[0] < 2000 and cash[1] == 500000                       # half 1 untouched so far
    for k in range(start + 2, start + 10):
        r = mb.run(con, days[k])
        assert not r["decisions"]
    r = mb.run(con, days[start + 10])                                 # 10 sessions after half 0's first decision
    assert [x["half"] for x in r["decisions"]] == [1]
    nav = con.execute("SELECT SUM(nav) FROM mom_nav WHERE date=?", (days[start + 10].isoformat(),)).fetchone()[0]
    held = con.execute("SELECT SUM(p.qty * b.close) FROM mom_positions p JOIN daily_bars b ON b.symbol=p.symbol "
                       "AND b.date=?", (days[start + 10].isoformat(),)).fetchone()[0]
    assert nav == pytest.approx(sum(mb._cash(con).values()) + held, abs=1)
    assert 1000000 < nav < 1060000                                    # the five names went up ~0.5% a day


def test_split_keeps_the_money_the_same(con, small):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    q0 = con.execute("SELECT qty, avg_price FROM mom_positions WHERE symbol='S29'").fetchone()
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor, subject) VALUES ('S29', ?, 0.5, 'split')",
                (days[272].isoformat(),))
    mb.run(con, days[272])
    q1 = con.execute("SELECT qty, avg_price FROM mom_positions WHERE symbol='S29'").fetchone()
    assert q1["qty"] == 2 * q0["qty"] and q1["avg_price"] == pytest.approx(q0["avg_price"] / 2)


def test_sell_fills_after_the_stock_moves_to_another_series(con, small):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status) VALUES (?, 0, 'S29', 'SELL', 'pending')",
                (days[272].isoformat(),))
    con.execute("UPDATE daily_bars SET series='BE' WHERE symbol='S29' AND date=?", (days[273].isoformat(),))
    r = mb.run(con, days[273])
    assert r["fills"]["sold"] == 1
    assert con.execute("SELECT COUNT(*) FROM mom_positions WHERE symbol='S29'").fetchone()[0] == 0


def test_not_enough_history_waits(con, small):
    days = _market(con, n_days=200)
    r = mb.run(con, days[-1])
    assert "not enough price history" in r["warning"]
    assert con.execute("SELECT COUNT(*) FROM mom_orders").fetchone()[0] == 0


def test_research_rule_beats_flat_market_and_counts_all_rules():
    """research_edge.study on synthetic prices: momentum must favour the trending names; DSR uses all 8 rules."""
    rng = np.random.default_rng(1)
    dates = [d.date().isoformat() for d in pd.bdate_range("2019-01-01", periods=900)]
    syms = [f"S{i}" for i in range(40)]
    drift = np.linspace(-0.0004, 0.0008, 40)
    ret = pd.DataFrame(rng.normal(drift, 0.004, (900, 40)), index=dates, columns=syms)
    cls = 100 * (1 + ret).cumprod()
    opn = cls.shift(1).fillna(100)
    turn = pd.DataFrame(1e8, index=dates, columns=syms)
    nifty = pd.Series(100 * (1 + rng.normal(0.0002, 0.01, 900)).cumprod(), index=dates)
    res = re_.study(ret, opn, cls, turn, nifty)
    assert res["rules_tried"] == 8
    picked = [syms.index(s) for s in res["rules"]["mom12"]["latest_picks"]]
    assert np.mean(drift[picked]) > np.mean(drift) + 0.0002                # it favours the up-trending names
    assert {"pbo", "nifty", "rules"} <= set(res)


def test_stop_loss_queues_a_sale_once(con):
    from tradelab.db import kv_set
    mb._ensure(con)
    kv_set(con, "mom_last_decision", '{"0": "2026-01-01"}')
    for s, close in (("DOWN", 74), ("FINE", 80), ("SPLIT", 40)):
        con.execute("INSERT INTO mom_positions VALUES (0, ?, 10, 100, '2026-01-02')", (s,))
        for d, o, c in (("2026-01-02", 100, 100), ("2026-01-05", close, close)):
            con.execute("INSERT INTO daily_bars(symbol, date, series, open, close) VALUES (?,?,'EQ',?,?)", (s, d, o, c))
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES ('SPLIT', '2026-01-05', 0.5)")
    assert mb._stops(con, 0, "2026-01-05") == ["DOWN"]
    assert mb._stops(con, 0, "2026-01-05") == []
    assert con.execute("SELECT note FROM mom_orders").fetchone()[0].startswith("stop-loss")


def test_calm_book_leaves_out_wild_stocks_and_keeps_its_own_money(con, small):
    small.update(calm_capital=500000, calm_keep=0.67)
    days = _market(con)
    for k, d in enumerate(days):                                     # the five strongest names now also jump up and down 3% a day
        con.execute("UPDATE daily_bars SET close=prev_close*? WHERE symbol>='S25' AND date=?", (1.045 if k % 2 else 0.975, d.isoformat()))
    ds = days[270].isoformat()
    main, calm = ({p["symbol"] for p in mb.picks(con, ds, calm=c)} for c in (False, True))
    assert main == {f"S{i}" for i in range(25, 30)} and not (calm & main) and len(calm) == 5
    assert [x["half"] for x in mb.run(con, days[270])["decisions"]] == [0, 10]
    mb.run(con, days[271])
    a, b = mb.view(con), mb.view(con, "calm")
    assert {p["symbol"] for p in a["positions"]} == main and {p["symbol"] for p in b["positions"]} == calm
    assert (a["capital"], b["capital"]) == (1000000, 500000) and {p["half"] for p in b["positions"]} == {0}
    assert b["nav"][-1]["nav"] == pytest.approx(500000, rel=0.01) and "in the year to last month" in b["orders"][0]["note"]
    for k in range(272, 281):
        r = mb.run(con, days[k])
    assert [x["half"] for x in r["decisions"]] == [1, 11] and set(mb.view(con, "calm")["last_decision"]) == {"0", "1"}


def test_calm_book_holds_half_as_many_when_nifty_is_weak(con, small):
    small.update(capital=1000000, calm_capital=1000000, top=6)
    days = _market(con)
    con.execute("UPDATE index_bars SET close=90 WHERE date=?", (days[270].isoformat(),))
    r = mb.run(con, days[270])
    assert r["weak_market"] and {x["half"]: len(x["buy"]) for x in r["decisions"]} == {0: 6, 10: 3}


def test_a_split_is_applied_once_whatever_goes_wrong(con, small):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    q0, p0 = con.execute("SELECT qty, avg_price FROM mom_positions WHERE symbol='S29'").fetchone()
    ex = days[272].isoformat()
    con.execute("UPDATE daily_bars SET open=open/2, close=close/2 WHERE symbol='S29' AND date>=?", (ex,))
    mb.run(con, days[272])                                            # NSE has not listed the split yet
    v = con.execute("SELECT nav FROM mom_nav WHERE date=? AND half=0", (ex,)).fetchone()[0]
    assert v == pytest.approx(500000, rel=0.02) and not con.execute("SELECT 1 FROM mom_orders WHERE note LIKE 'stop%'").fetchone()
    con.execute("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor) VALUES ('S29', ?, 0.5)", (ex,))
    for d in (days[274], days[274], days[275]):                       # one evening missed, one run twice
        mb.run(con, d)
    q1, p1 = con.execute("SELECT qty, avg_price FROM mom_positions WHERE symbol='S29'").fetchone()
    assert abs(q1 - 2 * q0) <= 1 and p1 == pytest.approx(p0 / 2)


def test_sale_on_the_split_day_gets_the_full_money(con, small):
    days = _market(con)
    mb.run(con, days[270])
    mb.run(con, days[271])
    ex = days[273].isoformat()
    cash, q = mb._cash(con)[0], con.execute("SELECT qty FROM mom_positions WHERE symbol='S29'").fetchone()[0]
    con.execute("UPDATE daily_bars SET open=open/2, close=close/2, prev_close=prev_close/2 WHERE symbol='S29' AND date>=?", (ex,))
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES ('S29', ?, 0.5)", (ex,))
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status) VALUES (?, 0, 'S29', 'SELL', 'pending')", (days[272].isoformat(),))
    mb.run(con, days[273])
    px = con.execute("SELECT open FROM daily_bars WHERE symbol='S29' AND date=?", (ex,)).fetchone()[0]
    assert mb._cash(con)[0] - cash == pytest.approx(2 * q * px, rel=0.01)


def test_one_wrong_price_is_ignored_but_a_real_collapse_is_believed(con):
    mb._ensure(con)
    for i, c in enumerate((100, 101, 10, 102, 40, 41, 42)):
        con.execute("INSERT INTO daily_bars(symbol, date, series, open, close) VALUES ('X', ?, 'EQ', ?, ?)", (f"2026-01-0{i + 1}", c, c))
    assert [mb._last_close(con, "X", f"2026-01-0{i}") for i in range(1, 8)] == [100, 101, 101, 102, 102, 102, 42]
    assert mb._price(con, "X", "2026-01-03", "close") is None and mb._price(con, "X", "2026-01-02") == 101


def test_the_strategies_page_opens_before_any_prices_are_there(con):
    from tradelab import momentum
    assert momentum.current_picks(con) == []


def test_new_stocks_are_bought_at_the_close_and_sold_at_the_open(con, small, monkeypatch):
    days = _market(con)
    monkeypatch.setattr(mb, "BUY_AT_CLOSE", days[271].isoformat())
    mb.run(con, days[270])
    assert mb.run(con, days[271])["fills"]["bought"] == 5
    bar = con.execute("SELECT open, close FROM daily_bars WHERE symbol='S29' AND date=?", (days[271].isoformat(),)).fetchone()
    o = con.execute("SELECT fill_price FROM mom_orders WHERE symbol='S29'").fetchone()[0]
    assert o == pytest.approx(bar["close"] * (1 + mb.ch.slippage_pct(mb.PRODUCT) / 100), abs=.01) and o > bar["open"] * 1.001
    con.execute("INSERT INTO mom_orders(decided_on, half, symbol, side, status) VALUES (?, 0, 'S29', 'SELL', 'pending')", (days[271].isoformat(),))
    mb.run(con, days[272])
    bar = con.execute("SELECT open FROM daily_bars WHERE symbol='S29' AND date=?", (days[272].isoformat(),)).fetchone()
    assert con.execute("SELECT fill_price FROM mom_orders WHERE symbol='S29' AND side='SELL'").fetchone()[0] < bar["open"]


def test_a_stock_at_its_price_limit_waits(con, small, monkeypatch):
    days = _market(con)
    monkeypatch.setattr(mb, "BUY_AT_CLOSE", "2025-01-01")
    d, before = days[271].isoformat(), con.execute("SELECT close FROM daily_bars WHERE symbol='S29' AND date=?", (days[270].isoformat(),)).fetchone()[0]
    up, down = before * 1.05, before * .95
    con.execute("UPDATE daily_bars SET open=?, high=?, low=?, close=? WHERE symbol='S29' AND date=?", (before, up, before, up, d))
    assert mb._fill_price(con, "S29", d, "BUY") is None and mb._fill_price(con, "S29", d, "SELL") == before       # no sellers left at the close
    con.execute("UPDATE daily_bars SET open=?, high=?, low=?, close=? WHERE symbol='S29' AND date=?", (down, down, down, down, d))
    assert mb._fill_price(con, "S29", d, "SELL") is None and mb._fill_price(con, "S29", d, "BUY") == down         # no buyers all day
    monkeypatch.setattr(mb, "BUY_AT_CLOSE", "2027-01-01")
    assert mb._fill_price(con, "S29", d, "SELL") == down                                                          # days before the rule keep their fills


def test_a_stock_that_falls_by_a_third_after_the_open_is_still_sold_at_the_open(con, small, monkeypatch):
    days = _market(con)
    monkeypatch.setattr(mb, "BUY_AT_CLOSE", "2025-01-01")
    d, before = days[271].isoformat(), con.execute("SELECT close FROM daily_bars WHERE symbol='S29' AND date=?", (days[270].isoformat(),)).fetchone()[0]
    con.execute("UPDATE daily_bars SET open=?, high=?, low=?, close=? WHERE symbol='S29' AND date=?", (before, before, before * .67, before * .67, d))
    assert mb._fill_price(con, "S29", d, "SELL") == before                                                         # 31 December 2026: the order waited
    con.execute("UPDATE daily_bars SET open=?, high=? WHERE symbol='S29' AND date=?", (before * 3, before * 3, d))
    assert mb._fill_price(con, "S29", d, "SELL") is None                                                           # a wrong price fits neither close
    con.execute("UPDATE daily_bars SET open=?, high=?, close=?, low=? WHERE symbol='S29' AND date=?", (before, before, before / 2, before / 2, d))
    con.execute("INSERT INTO corp_actions(symbol, ex_date, factor) VALUES ('S29', ?, .5)", (d,))
    assert mb._fill_price(con, "S29", d, "SELL") is None                                                           # the old price on the day of a split


def test_buying_time_research_finds_a_known_effect():
    from tradelab import research_buy_time as bt
    rng = np.random.default_rng(3)
    dates = [d.date().isoformat() for d in pd.bdate_range("2021-01-01", periods=600)]
    syms, better = [f"S{i}" for i in range(40)], {}
    turn = pd.DataFrame(1e8, index=dates, columns=syms)
    for name, slip in (("slips by day", .004), ("no pattern", 0.0)):
        night, day = rng.normal(slip, .006, (600, 40)), rng.normal(-slip, .006, (600, 40))
        ret = pd.DataFrame((1 + night) * (1 + day) - 1, index=dates, columns=syms)
        cls = 100 * (1 + ret).cumprod()
        res = bt.compare(ret, turn, cls / (1 + day), cls, top=5, starts=range(0, 21, 3))
        better[name] = res["ways"]["open/close"]["points_better"]
        assert (res["new_stocks_open_to_close_pct"]["mean"] < -.3) == (slip > 0)
        assert res["ways"]["open"]["points_better"] == 0
    assert better["slips by day"] > 1 and abs(better["no pattern"]) < better["slips by day"] / 2


def test_only_a_part_of_the_book_takes_risk(con, small, monkeypatch):
    days = _market(con)
    small |= {"rule": "own", "rule_from": "2025-01-01", "gold": "", "idle": "S01", "funds_from": "2025-01-01", "gold_part": 0, "gold_band": .05, "swing_target": 25, "weak_share": .5,
              "check": 5, "step": .2, "band": .25, "at_work": [[days[271].isoformat(), .2]]}
    monkeypatch.setattr(mb, "brake", lambda *a: {"share": 1.0, "swing_pct": 10.0, "weak": False})
    monkeypatch.setattr(mb, "_year_of_splits", lambda *a: None)
    mb.run(con, days[270])
    full = {r[0]: r[1] for r in con.execute("SELECT symbol, target_value FROM mom_orders WHERE half=0 AND side='BUY' AND note LIKE 'rank%'")}
    assert len(full) == 5 and all(v == pytest.approx(100000) for v in full.values())
    assert (mb.at_work(0, days[270].isoformat()), mb.at_work(0, days[271].isoformat()), mb.at_work(mb.CALM, days[271].isoformat())) == (1.0, .2, 1.0)
    old = mb.kv_get(con, "mom_decided")
    small["at_work"] = [[days[270].isoformat(), .2]]                                      # a new size for an evening already decided: decided again
    for t in ("mom_orders", "mom_positions", "mom_nav"):
        con.execute(f"DELETE FROM {t}")
    con.execute("DELETE FROM kv WHERE k LIKE 'mom_%'")
    mb.kv_set(con, "mom_decided", old)
    mb.run(con, days[270])
    part = {r[0]: r[1] for r in con.execute("SELECT symbol, target_value FROM mom_orders WHERE half=0 AND side='BUY' AND note LIKE 'rank%'")}
    assert len(part) == 5 and all(v == pytest.approx(20000) for v in part.values())
    con.execute("UPDATE daily_bars SET close=close*300, open=open*300 WHERE symbol='S29'")
    assert "S29" not in [p["symbol"] for p in mb.picks(con, days[270].isoformat(), own=True, dearest=20000)]


def test_the_result_counts_on_the_money_at_work(con, small, monkeypatch):
    mb._ensure(con)
    small |= {"rule": "own", "rule_from": "2026-01-01", "at_work": [["2026-01-02", .2]]}
    for d, nav in (("2026-01-01", 1_000_000), ("2026-01-02", 1_000_000), ("2026-01-05", 990_000), ("2026-01-06", 994_160)):
        con.execute("INSERT INTO mom_nav VALUES (?,0,0,?,?)", (d, nav, nav))
    mb.kv_set(con, "mom_interest", '{"2026-01-06": 200}')
    got = [round(v, 4) for _, v in mb.working(con)]
    assert got == [1, 1, .99, .99 * 1.02]            # the day of the change still counts on the whole book, then 3,960 on 198,000; the interest is left out


def test_the_main_book_has_its_own_stop(con, small, monkeypatch):
    mb._ensure(con)
    small |= {"stop_pct": 25, "own_stop_pct": 20, "rule": "own", "rule_from": "2026-01-01"}
    mb.kv_set(con, "mom_last_decision", '{"0": "2026-01-01", "10": "2026-01-01"}')
    for h in (0, mb.CALM):
        con.execute("INSERT INTO mom_positions VALUES (?, 'DOWN', 10, 100, '2026-01-02')", (h,))
    for d, c in (("2026-01-02", 100), ("2026-01-05", 78)):
        con.execute("INSERT INTO daily_bars(symbol, date, series, open, close) VALUES ('DOWN',?,'EQ',?,?)", (d, c, c))
    assert mb._stops(con, 0, "2026-01-05") == ["DOWN"] and mb._stops(con, mb.CALM, "2026-01-05") == []
