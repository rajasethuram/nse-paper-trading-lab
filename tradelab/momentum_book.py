"""Momentum paper book: the one rule that passed the 7-year test (tradelab/research_edge.py).

Rule (research_edge 'mom12', adopted 27 Dec 2026):
  - universe: the 200 most traded stocks (125-day average turnover), price >= Rs 20, a year of history
  - score: 12-month return skipping the last month, on split/bonus-adjusted prices
  - hold the top 20, equal money each
  - stop-loss: a stock that closes 25% below its price at the half's last decision is sold at the next open (7-year
    test: 25% changed nothing, 15% cost about 3 points a year, 8% cost about 12)
  - the book is two halves; each half re-decides every 21 sessions, the second half 10 sessions after the
    first, so no single rebalance day decides the result (timing luck)
  - decided at a session's close (evening job), filled in the NEXT session with delivery charges and slippage: sold at
    the open, bought at the close (until 29 Dec 2026 also at the open). Stocks tend to rise at night and slip during the
    day: 0.6 to 0.9 points a year better in both test periods (research/buy_at_the_close_2026-12-29.md)
  - names that stay in the top 20 are kept as they are (no extra trading)
Paper only. Evidence, not a promise: the 7-year test had drops of about 40% along the way.

Calm version (trial from 28 Dec 2026, research/momentum_calm_2026-12-28.md): the same rule, but the wildest third of the 200
stocks is left out first, and while Nifty closes below its 200-day average only the top 10 are held and the rest of the
money waits as cash (crash insurance: it costs about 2 points a year in quiet years). It has its own money and is stored as halves 10 and 11, so the two books never mix.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import date

import pandas as pd

from . import charges as ch
from .config import settings
from .db import kv_get, kv_set

SCHEMA = """
CREATE TABLE IF NOT EXISTS mom_positions (half INTEGER NOT NULL, symbol TEXT NOT NULL, qty INTEGER NOT NULL,
  avg_price REAL NOT NULL, opened TEXT, PRIMARY KEY(half, symbol));
CREATE TABLE IF NOT EXISTS mom_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, decided_on TEXT NOT NULL,
  half INTEGER NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, target_value REAL, qty INTEGER,
  status TEXT NOT NULL, fill_date TEXT, fill_price REAL, charges REAL, pnl REAL, note TEXT,
  UNIQUE(decided_on, half, symbol, side));
CREATE TABLE IF NOT EXISTS mom_nav (date TEXT NOT NULL, half INTEGER NOT NULL, cash REAL, invested REAL, nav REAL,
  PRIMARY KEY(date, half));
"""
PRODUCT = "equity_delivery"
BUY_AT_CLOSE = "2026-12-30"               # from this day on new stocks are bought at the close; earlier days keep their fills at the open
AT_LIMIT = 0.0475                         # a stock that moved this much in a day may stand at its price limit (5% or more)
EXPIRE_SESSIONS = 5
CALM = 10                                 # halves from 10 up belong to the calm version
BOOKS = {"main": "half < 10", "calm": "half >= 10"}


def cfg() -> dict:
    c = {"enabled": True, "capital": 2000000, "top": 20, "universe": 200, "halves": 2, "cycle": 21, "offset": 10, "stop_pct": 25,
         "calm_capital": 0, "calm_keep": 0.67}
    c.update(settings().get("momentum_book", {}))
    return c


def _ensure(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def _sessions(con: sqlite3.Connection, after: str, upto: str) -> int:
    return con.execute("SELECT COUNT(DISTINCT date) FROM daily_bars WHERE date>? AND date<=?",
                       (after, upto)).fetchone()[0]


def _halves() -> list[int]:
    c = cfg()
    return list(range(c["halves"])) + ([CALM + h for h in range(c["halves"])] if c.get("calm_capital") else [])


def _cash(con) -> dict:
    c = cfg()
    raw = json.loads(kv_get(con, "mom_cash") or "{}")
    return {h: float(raw.get(str(h), c["capital" if h < CALM else "calm_capital"] / c["halves"])) for h in _halves()}


def _set_cash(con, cash: dict) -> None:
    kv_set(con, "mom_cash", json.dumps({str(k): round(v, 2) for k, v in cash.items()}))


def _bar(con, symbol: str, d: str):
    """The day's bar; a stock moved to another series (BE trade-for-trade, BZ...) still has a price to sell at."""
    return con.execute("SELECT open, high, low, close, prev_close FROM daily_bars WHERE symbol=? AND date=? ORDER BY series!='EQ', series "
                       "LIMIT 1", (symbol, d)).fetchone()


JUMP = 0.4                                # a bigger one-day move with no known split is treated as a wrong price at first
CONFIRM = 3                               # ... until it has stayed there for this many sessions


def _last_close(con, symbol: str, d: str):
    """The last close we can trust: a sudden unexplained jump is ignored until CONFIRM sessions have confirmed it."""
    bars = con.execute("SELECT date, close FROM daily_bars WHERE symbol=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 8",
                       (symbol, d)).fetchall()[::-1]
    if not bars:
        return None
    split = {r["ex_date"]: r["factor"] for r in con.execute(
        "SELECT ex_date, factor FROM corp_actions WHERE symbol=? AND ex_date>? AND ex_date<=?", (symbol, bars[0]["date"], d))}
    good, odd = bars[0]["close"], 0
    for b in bars[1:]:
        f = split.get(b["date"])
        if f and 0 < f < 1:
            good *= f
        odd = odd + 1 if abs(b["close"] / good - 1) > JUMP else 0
        if odd == 0 or odd >= CONFIRM:
            good, odd = b["close"], 0
    return good


def _price(con, symbol: str, d: str, kind: str = "open"):
    """The day's opening (or closing) price, or None when it cannot be right (then the order waits)."""
    b = _bar(con, symbol, d)
    if not b or not b[kind]:
        return None
    known = _last_close(con, symbol, d)
    return b[kind] if known and abs(b[kind] / known - 1) <= JUMP else None


def _fill_price(con, symbol: str, d: str, side: str):
    """What an order gets on d: sold at the open, bought at the close. None: it waits, because the price cannot be right or nobody
    takes the other side (at the upper limit at the close there are no sellers, at the lower limit all day no buyers)."""
    if d < BUY_AT_CLOSE:
        return _price(con, symbol, d)
    b = _bar(con, symbol, d)
    if b and b["close"] and b["high"] and b["low"] and b["prev_close"]:
        move = b["close"] / b["prev_close"] - 1
        if (move >= AT_LIMIT and b["close"] >= b["high"]) if side == "BUY" else (move <= -AT_LIMIT and b["high"] <= b["low"]):
            return None
    return _price(con, symbol, d, "close" if side == "BUY" else "open")


def picks(con: sqlite3.Connection, d: str, top: int | None = None, universe: int | None = None,
          calm: bool = False) -> list[dict]:
    """Today's top momentum names, using only data up to d's close. calm: leave out the wildest third first."""
    from .momentum import _panel, _wide
    from .research_edge import scores
    c = cfg()
    top, universe = top or c["top"], universe or c["universe"]
    start = con.execute("SELECT date FROM (SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC "
                        "LIMIT 300) ORDER BY date LIMIT 1", (d,)).fetchone()
    df = _panel(con, start[0] if start else None)
    df = df[df["date"] <= d]
    ret, turn, _, cls = _wide(df)
    if len(ret) < 260:
        return []
    growth = (1 + ret).cumprod()
    k = len(ret) - 1
    hist = growth.iloc[k - 252].notna() & growth.iloc[k].notna()
    liq = turn.iloc[k - 125:k + 1].mean()[hist & (cls.iloc[k] >= 20)].nlargest(universe).index
    if calm:
        wild = ret[liq].iloc[k - 124:k + 1].std()
        liq = wild[wild <= wild.quantile(c.get("calm_keep", 0.67))].index
    sc = scores("mom12", k, growth, ret, liq).dropna().nlargest(top)
    return [{"rank": i + 1, "symbol": s, "mom_12_1_pct": round(float(v) * 100, 1), "close": float(cls.iloc[k][s])}
            for i, (s, v) in enumerate(sc.items())]


def weak_market(con, d: str, days: int = 200) -> bool:
    """Nifty closed below its own `days`-session average (unknown history counts as normal)."""
    c = [x[0] for x in con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date<=? AND close>0 ORDER BY date DESC LIMIT ?", (d, days))]
    return len(c) == days and c[0] < sum(c) / days


def _nav(con, half: int, d: str, cash: float) -> tuple[float, float]:
    inv = 0.0
    for p in con.execute("SELECT symbol, qty, avg_price FROM mom_positions WHERE half=?", (half,)).fetchall():
        inv += p["qty"] * (_last_close(con, p["symbol"], d) or p["avg_price"])
    return inv, cash + inv


def _corp_actions(con, d: str) -> list[str]:
    """Split / bonus: more shares at a lower price, same money. Each one exactly once, also when the evening job runs
    twice, missed the ex-date, or NSE listed the split late."""
    done, seen = [], set(json.loads(kv_get(con, "mom_splits") or "[]"))
    for r in con.execute("SELECT p.half, p.symbol, p.qty, p.avg_price, c.factor, c.ex_date FROM mom_positions p JOIN corp_actions c "
                         "ON c.symbol=p.symbol AND c.ex_date>p.opened AND c.ex_date<=? ORDER BY c.ex_date", (d,)).fetchall():
        key = f"{r['half']}:{r['symbol']}:{r['ex_date']}"
        if key in seen or not r["factor"] or not 0 < r["factor"] < 1:
            continue
        p = con.execute("SELECT qty, avg_price FROM mom_positions WHERE half=? AND symbol=?", (r["half"], r["symbol"])).fetchone()
        con.execute("UPDATE mom_positions SET qty=?, avg_price=? WHERE half=? AND symbol=?",
                    (int(round(p["qty"] / r["factor"])), p["avg_price"] * r["factor"], r["half"], r["symbol"]))
        seen.add(key)
        done.append(r["symbol"])
    if done:
        kv_set(con, "mom_splits", json.dumps(sorted(seen)))
    return done


def _fill(con, d: str, cash: dict) -> dict:
    """Fill the orders decided before d: sells at the open, then buys at the close with the money available."""
    slip = ch.slippage_pct(PRODUCT) / 100
    out = {"sold": 0, "bought": 0, "waiting": 0, "expired": 0}
    pend = con.execute("SELECT * FROM mom_orders WHERE status='pending' AND decided_on<? ORDER BY side DESC, id",
                       (d,)).fetchall()                       # SELL before BUY
    buys_left = {}
    for o in pend:
        if o["side"] == "BUY":
            buys_left[o["half"]] = buys_left.get(o["half"], 0) + 1
    for o in pend:
        price = _fill_price(con, o["symbol"], d, o["side"])
        if not price:
            if o["side"] == "BUY" and _sessions(con, o["decided_on"], d) >= EXPIRE_SESSIONS:   # sells never give up
                con.execute("UPDATE mom_orders SET status='expired', note='no price for 5 sessions' WHERE id=?", (o["id"],))
                out["expired"] += 1
            else:
                out["waiting"] += 1
            if o["side"] == "BUY":
                buys_left[o["half"]] -= 1
            continue
        h = o["half"]
        if o["side"] == "SELL":
            pos = con.execute("SELECT qty, avg_price FROM mom_positions WHERE half=? AND symbol=?",
                              (h, o["symbol"])).fetchone()
            if not pos:
                con.execute("UPDATE mom_orders SET status='cancelled', note='not held' WHERE id=?", (o["id"],))
                continue
            px = price * (1 - slip)
            c = ch.fill_charges(PRODUCT, "SELL", px, pos["qty"]).total
            cash[h] += pos["qty"] * px - c
            pnl = pos["qty"] * (px - pos["avg_price"]) - c
            con.execute("DELETE FROM mom_positions WHERE half=? AND symbol=?", (h, o["symbol"]))
            con.execute("UPDATE mom_orders SET status='filled', fill_date=?, fill_price=?, qty=?, charges=?, pnl=? "
                        "WHERE id=?", (d, round(px, 2), pos["qty"], c, round(pnl, 2), o["id"]))
            out["sold"] += 1
        else:
            px = price * (1 + slip)
            n = max(buys_left.get(h, 1), 1)
            value = min(o["target_value"], cash[h] / n)
            qty = math.floor(value / (px * 1.0015))
            buys_left[h] = n - 1
            if qty <= 0:
                con.execute("UPDATE mom_orders SET status='skipped', note='not enough cash' WHERE id=?", (o["id"],))
                continue
            c = ch.fill_charges(PRODUCT, "BUY", px, qty).total
            cash[h] -= qty * px + c
            con.execute("INSERT INTO mom_positions(half, symbol, qty, avg_price, opened) VALUES (?,?,?,?,?) "
                        "ON CONFLICT(half, symbol) DO UPDATE SET avg_price=(avg_price*qty+excluded.avg_price*excluded.qty)"
                        "/(qty+excluded.qty), qty=qty+excluded.qty",
                        (h, o["symbol"], qty, (qty * px + c) / qty, d))
            con.execute("UPDATE mom_orders SET status='filled', fill_date=?, fill_price=?, qty=?, charges=? WHERE id=?",
                        (d, round(px, 2), qty, c, o["id"]))
            out["bought"] += 1
    return out


def _due(con, half: int, d: str) -> bool:
    c = cfg()
    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    if str(half) in last:
        return _sessions(con, last[str(half)], d) >= c["cycle"]
    if half % CALM == 0:
        return True
    first = last.get(str(half - half % CALM))   # later halves start `offset` sessions after the book's first half
    return bool(first) and _sessions(con, first, d) >= c["offset"] * (half % CALM)


def _decide(con, half: int, d: str, cash: float, top: list[dict]) -> dict:
    c = cfg()
    held = {r["symbol"] for r in con.execute("SELECT symbol FROM mom_positions WHERE half=?", (half,))}
    want = [p["symbol"] for p in top]
    why = {p["symbol"]: f"rank {p['rank']}: {p['mom_12_1_pct']:+.0f}% in the year to last month" for p in top}
    _, nav = _nav(con, half, d, cash)
    sells, buys = sorted(held - set(want)), [s for s in want if s not in held]
    for s in sells:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, status, note) "
                    "VALUES (?,?,?,'SELL','pending','no longer in the list')", (d, half, s))
    for s in buys:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) "
                    "VALUES (?,?,?,'BUY',?,'pending',?)", (d, half, s, round(nav / c["top"], 2), why[s]))
    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    last[str(half)] = d
    kv_set(con, "mom_last_decision", json.dumps(last))
    return {"half": half, "sell": sells, "buy": buys, "keep": sorted(held & set(want))}


def _stops(con, half: int, d: str) -> list[str]:
    """Queue a sale at the next open for holdings that closed stop_pct below the start of this cycle."""
    c, out = cfg(), []
    last = json.loads(kv_get(con, "mom_last_decision") or "{}").get(str(half))
    if not c.get("stop_pct") or not last or last == d:
        return out
    for p in con.execute("SELECT symbol, avg_price, opened FROM mom_positions WHERE half=?", (half,)).fetchall():
        b = con.execute("SELECT date, open FROM daily_bars WHERE symbol=? AND date>? AND date<=? ORDER BY date, "
                        "series!='EQ' LIMIT 1", (p["symbol"], last, d)).fetchone()
        close = _last_close(con, p["symbol"], d)
        if not b or not b["open"] or not close or not _bar(con, p["symbol"], d):
            continue
        ref = _price(con, p["symbol"], b["date"]) or _last_close(con, p["symbol"], b["date"])
        for f in con.execute("SELECT factor FROM corp_actions WHERE symbol=? AND ex_date>? AND ex_date<=?",
                             (p["symbol"], b["date"], d)).fetchall():
            if f["factor"] and 0 < f["factor"] < 1:
                ref *= f["factor"]
        waiting = con.execute("SELECT 1 FROM mom_orders WHERE half=? AND symbol=? AND side='SELL' AND status='pending'",
                              (half, p["symbol"])).fetchone()
        if close < ref * (1 - c["stop_pct"] / 100) and not waiting:
            con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, status, note) "
                        "VALUES (?,?,?,'SELL','pending',?)", (d, half, p["symbol"], f"stop-loss: fell {c['stop_pct']:g}%"))
            out.append(p["symbol"])
    return out


def fill_history(con: sqlite3.Connection, d: date, need: int = 262, max_days: int = 220) -> int:
    """Load older daily prices (cash market + indices only) until `need` sessions exist; at most max_days a night."""
    from datetime import timedelta
    from .data import bhavcopy, store
    from .market import is_trading_day
    have = set(store.daily_dates(con))
    if len([x for x in have if x <= d.isoformat()]) >= need:
        return 0
    x, loaded, tries = (date.fromisoformat(min(have)) if have else d), 0, 0
    while loaded < max_days and tries < max_days * 3:
        x -= timedelta(days=1)
        tries += 1
        if not is_trading_day(x) or x.isoformat() in have:
            continue
        try:
            store.save_daily(con, bhavcopy.load_cm(x))
        except Exception:  # noqa: BLE001  (holiday or not published)
            continue
        try:
            store.save_index(con, bhavcopy.load_index_close(x))
        except Exception:  # noqa: BLE001
            pass
        con.commit()
        loaded += 1
    return loaded


def _year_of_splits(con: sqlite3.Connection, d: date) -> None:
    """A 12-month return needs 12 months of splits; the evening job itself only refreshes the last 35 days."""
    from datetime import timedelta
    from .data import corp_actions
    if os.environ.get("TRADELAB_OFFLINE"):
        return
    try:
        corp_actions.fetch(con, d - timedelta(days=430), d)
    except Exception as exc:  # noqa: BLE001
        from .db import log
        log(con, "warning", "momentum", f"a year of splits could not be refreshed: {exc!r}")


def run(con: sqlite3.Connection, d: date) -> dict:
    """Evening step: fill yesterday's decisions at today's prices, splits, mark to market, decide if due."""
    c = cfg()
    if not c["enabled"]:
        return {"enabled": False}
    _ensure(con)
    ds = d.isoformat()
    cash = _cash(con)
    splits = _corp_actions(con, ds)               # before the fills: today's open is already the after-split price
    out = {"date": ds, "fills": _fill(con, ds, cash), "splits": splits, "decisions": [],
           "history_loaded": fill_history(con, d)}
    out["stops"] = [s for h in _halves() if not _due(con, h, ds) for s in _stops(con, h, ds)]
    tops: dict = {}
    for h in _halves():
        if _due(con, h, ds):
            calm = h >= CALM
            if not tops:
                _year_of_splits(con, d)
            if calm not in tops:
                tops[calm] = picks(con, ds, calm=calm)
                if calm and weak_market(con, ds):
                    tops[calm] = tops[calm][:c["top"] // 2]
                    out["weak_market"] = True
            top = tops[calm]
            if not top:
                out["warning"] = "not enough price history yet (needs 260 sessions); more is loaded each evening"
                break
            out["decisions"].append(_decide(con, h, ds, cash[h], top))
    for h in _halves():
        inv, nav = _nav(con, h, ds, cash[h])
        con.execute("INSERT OR REPLACE INTO mom_nav(date, half, cash, invested, nav) VALUES (?,?,?,?,?)",
                    (ds, h, round(cash[h], 2), round(inv, 2), round(nav, 2)))
    _set_cash(con, cash)
    return out


def view(con: sqlite3.Connection, book: str = "main") -> dict:
    """Everything the website shows for one book: main or calm."""
    c, mine = cfg(), BOOKS[book]
    capital = c["capital"] if book == "main" else c.get("calm_capital", 0)
    _ensure(con)
    nav = pd.read_sql_query("SELECT date, SUM(nav) nav, SUM(cash) cash, SUM(invested) invested FROM mom_nav "
                            f"WHERE {mine} GROUP BY date ORDER BY date", con)
    pos = [dict(r) for r in con.execute(
        f"SELECT half % 10 half, symbol, qty, avg_price, opened FROM mom_positions WHERE {mine} ORDER BY symbol")]
    for p in pos:
        p["close"] = _last_close(con, p["symbol"], "9999")
        p["value"] = round(p["qty"] * (p["close"] or p["avg_price"]), 2)
        p["pnl"] = round(p["qty"] * ((p["close"] or p["avg_price"]) - p["avg_price"]), 2)
    orders = [dict(r) for r in con.execute(f"SELECT * FROM mom_orders WHERE {mine} ORDER BY id DESC LIMIT 120")]
    for o in orders:
        o["half"] %= CALM
    bench = None
    if len(nav):
        n = con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date>=? ORDER BY date",
                        (nav["date"].iloc[0],)).fetchall()
        if len(n) > 1:
            bench = round((n[-1][0] / n[0][0] - 1) * 100, 2)
    research = json.loads(kv_get(con, "edge_research") or "null")
    if not research or "error" in research:          # a device with little history: the saved 7-year result
        from pathlib import Path
        f = Path(__file__).resolve().parent.parent / "research" / "edge_research.json"
        research = json.loads(f.read_text()) if f.exists() else research
    last = {str(int(h) % CALM): x for h, x in json.loads(kv_get(con, "mom_last_decision") or "{}").items()
            if (int(h) >= CALM) == (book == "calm")}
    latest = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    nxt = {h: (c["cycle"] - _sessions(con, last[h], latest)) if latest else None for h in last}
    return {"next_in_sessions": nxt, "capital": capital, "top": c["top"], "halves": c["halves"], "cycle": c["cycle"],
            "nav": nav.round(2).to_dict("records"), "positions": pos, "orders": orders,
            "realised": round(con.execute(f"SELECT COALESCE(SUM(pnl),0) FROM mom_orders WHERE status='filled' AND {mine}"
                                          ).fetchone()[0], 2),
            "nifty_same_period_pct": bench, "last_decision": last, "research": research}
