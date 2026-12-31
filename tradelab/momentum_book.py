"""Momentum paper book: the swing trades of the lab.

Main book since 30 Dec 2026, `rule = "own"` (tradelab/own_strength.py, research/swing_own_strength_2026-12-30.md):
  - universe: the 200 most traded stocks (125-day average turnover), price >= Rs 20, a year of history
  - score: how much a stock rose in a year on its own, beyond its usual share of the market's move, compared with how much that part swings
  - hold the top 20, equal money each; a stock that stays is only traded when it is more than a quarter away from its equal part
  - brakes: the money in stocks is 25% / yearly swing of these 20 (at most all of it) and half of that while Nifty closes below its 200-day
    average; looked at every 5 sessions, changed by 20 points or more. In 20 years the worst fall was 45% instead of 77%
  - a quarter of the money is always in a gold fund (put back to a quarter with a new list when it is 5 points or more away), and money that
    is not in stocks waits in an overnight fund (research/swing_gold_and_idle_money_2026-12-30.md): worst fall 31% instead of 44%, half-years
    in profit 79% instead of 69%, for about the same gain. Both funds are bought and sold at the close
Before that day, and still in the calm trial, `rule = "plain"` (research_edge 'mom12', adopted 27 Dec 2026):
  - score: 12-month return skipping the last month, on split/bonus-adjusted prices; names that stay in the top 20 are kept as they are
Both rules:
  - stop-loss: a stock that closes 25% below its price of the day the half's last list was bought is sold at the next open (7-year
    test: 25% changed nothing, 15% cost about 3 points a year, 8% cost about 12)
  - the book is two halves; each half re-decides every 21 sessions, the second half 10 sessions after the
    first, so no single rebalance day decides the result (timing luck)
  - decided at a session's close (evening job), filled in the NEXT session with delivery charges and slippage: sold at
    the open, bought at the close (until 29 Dec 2026 also at the open). Stocks tend to rise at night and slip during the
    day: 0.6 to 0.9 points a year better in both test periods (research/buy_at_the_close_2026-12-29.md)
Paper only. Evidence, not a promise.

Calm version (trial from 28 Dec 2026, research/momentum_calm_2026-12-28.md): the plain rule, but the wildest third of the 200
stocks is left out first, and while Nifty closes below its 200-day average only the top 10 are held and the rest of the
money waits as cash (crash insurance: it costs about 2 points a year in quiet years). It has its own money and is stored as halves 10 and 11, so the two books never mix.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import date, timedelta

import pandas as pd

from . import charges as ch, own_strength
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
PRODUCT, FUND = "equity_delivery", "fund_delivery"
BUY_AT_CLOSE = "2026-12-30"               # from this day on new stocks are bought at the close; earlier days keep their fills at the open
AT_LIMIT = 0.0475                         # a stock that moved this much in a day may stand at its price limit (5% or more)
EXPIRE_SESSIONS = 5
LEFT = 0.005                              # half a percent of a half's money stays cash, for charges and prices that move
CRASH = 0.85                              # the average price of a real crash day is at least 15% below the close before
GAP = 0.75                                # NSE's price bands end at 20%: whatever opens lower than this is a demerger, a rights issue or a split
UNLISTED = "opened more than 25% lower: demerger, rights issue or a split missing in the list"
CALM = 10                                 # halves from 10 up belong to the calm version
BOOKS = {"main": "half < 10", "calm": "half >= 10"}


def cfg() -> dict:
    c = {"enabled": True, "capital": 2000000, "top": 20, "universe": 200, "halves": 2, "cycle": 21, "offset": 10, "stop_pct": 25,
         "calm_capital": 0, "calm_keep": 0.67, "rule": "own", "rule_from": "2026-12-30", "swing_target": 25, "weak_share": 0.5, "check": 5,
         "step": 0.2, "band": 0.25, "gold": "GOLDBEES", "gold_part": 0.25, "gold_band": 0.05, "idle": "LIQUIDCASE", "funds_from": "2026-12-30",
         "at_work": [], "own_stop_pct": 25}
    c.update(settings().get("momentum_book", {}))
    return c


def own_rule(half: int, d: str) -> bool:
    """The main book follows the own-strength rule from rule_from on (earlier days stay as they were); the calm trial keeps the plain rule."""
    c = cfg()
    return half < CALM and c.get("rule") == "own" and d >= c.get("rule_from", "")


def funds() -> tuple[str, ...]:
    """The gold fund and the overnight fund: money of the book, but no stocks of the list."""
    c = cfg()
    return tuple(x for x in (c.get("gold"), c.get("idle")) if x)


def product(symbol: str) -> str:
    """What the exchange charges for: funds that hold no shares pay no securities transaction tax."""
    return FUND if symbol in funds() else PRODUCT


def at_work(half: int, d: str) -> float:
    """The part of a half's money that takes risk (stocks and gold). The rest waits in the overnight fund until the rule has earned more.
    Settings: a list of [from this evening, part]; before the first one all of it works."""
    parts = [p for since, p in cfg().get("at_work", []) if since <= d] if own_rule(half, d) else []
    return parts[-1] if parts else 1.0


def size_on(before: list[str]) -> float:
    """The part of the main book that takes risk on a day, from the sessions before it: a new size is decided in one evening, traded the next
    day and counts from the day after."""
    return at_work(0, before[-2]) if len(before) > 1 else 1.0


def in_stocks(half: int, d: str) -> float:
    """The part of a half's money that may be in stocks when no brake is on."""
    return at_work(half, d) - in_gold(half, d)


def in_gold(half: int, d: str) -> float:
    """The part of a half's money that belongs into the gold fund."""
    c = cfg()
    return c["gold_part"] * at_work(half, d) if c.get("gold") and own_rule(half, d) and d >= c.get("funds_from", "") else 0.0


def _stocks(con: sqlite3.Connection, half: int) -> list:
    """What a half holds, without the two funds."""
    return [r for r in con.execute("SELECT symbol, qty, avg_price, opened FROM mom_positions WHERE half=?", (half,)).fetchall() if r["symbol"] not in funds()]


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


def crashed(b, before: float) -> bool:
    """A fall that really happened during the day (Satyam 2009, Yes Bank 2020): it opened near the old price, and the shares changed hands
    at an average far below it. A split opens at the new price; a misprinted close does not touch the average."""
    return bool(b["open"] and b["volume"] and b["turnover"] and b["open"] > 0.8 * before and b["turnover"] / b["volume"] < CRASH * before
                and b["close"] < before)


def _last_close(con, symbol: str, d: str):
    """The last close we can trust: a sudden unexplained jump is ignored until CONFIRM sessions have confirmed it. A real crash counts at once."""
    bars = con.execute("SELECT date, open, close, turnover, volume FROM daily_bars WHERE symbol=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 8",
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
        odd = odd + 1 if abs(b["close"] / good - 1) > JUMP and not crashed(b, good) else 0
        if odd == 0 or odd >= CONFIRM:
            good, odd = b["close"], 0
    return good


def _price(con, symbol: str, d: str, kind: str = "open"):
    """The day's opening (or closing) price, or None when it cannot be right (then the order waits)."""
    b = _bar(con, symbol, d)
    if not b or not b[kind]:
        return None
    near = [_last_close(con, symbol, d)]
    if kind == "open" and not con.execute("SELECT 1 FROM corp_actions WHERE symbol=? AND ex_date=?", (symbol, d)).fetchone():
        near.append(_last_close(con, symbol, (date.fromisoformat(d) - timedelta(days=1)).isoformat()))        # a stock may fall by a third after a normal open
    return b[kind] if any(k and abs(b[kind] / k - 1) <= JUMP for k in near) else None


def _fill_price(con, symbol: str, d: str, side: str):
    """What an order gets on d: sold at the open, bought at the close. None: it waits, because the price cannot be right or nobody
    takes the other side (at the upper limit at the close there are no sellers, at the lower limit all day no buyers)."""
    if d < BUY_AT_CLOSE:
        return _price(con, symbol, d)
    if symbol in funds():                             # their first trade of the day is often a stray price
        return _price(con, symbol, d, "close")
    b = _bar(con, symbol, d)
    if b and b["close"] and b["high"] and b["low"] and b["prev_close"]:
        move = b["close"] / b["prev_close"] - 1
        if (move >= AT_LIMIT and b["close"] >= b["high"]) if side == "BUY" else (move <= -AT_LIMIT and b["high"] <= b["low"]):
            return None
    return _price(con, symbol, d, "close" if side == "BUY" else "open")


def picks(con: sqlite3.Connection, d: str, top: int | None = None, universe: int | None = None,
          calm: bool = False, own: bool = False, dearest: float | None = None) -> list[dict]:
    """Today's top names, using only data up to d's close. calm: leave out the wildest third first. own: the own-strength rule.
    dearest: no stock of which a single share costs more than this (it would not fit into its part of the money)."""
    from .momentum import _panel, _wide, join_names, new_names
    from .research_edge import scores
    c = cfg()
    top, universe = top or c["top"], universe or c["universe"]
    start = con.execute("SELECT date FROM (SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC "
                        "LIMIT 300) ORDER BY date LIMIT 1", (d,)).fetchone()
    df = _panel(con, start[0] if start else None)
    df = join_names(df[df["date"] <= d], new_names(con, d, start[0] if start else "0"))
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
    if own:
        x = ret[liq].iloc[k - own_strength.YEAR + 1:k + 1].fillna(0).to_numpy()
        value, alone = own_strength.score(x)
        t = pd.DataFrame({"score": value, "own": alone * 25000, "year": (growth.iloc[k][liq] / growth.iloc[k - 252][liq] - 1).to_numpy() * 100}, index=liq)
        t = t.dropna().sort_values("score", ascending=False, kind="stable")
        t["rank"] = range(1, len(t) + 1)
        t = (t if dearest is None else t[cls.iloc[k][t.index] <= dearest]).head(top)
        return [{"rank": int(r["rank"]), "symbol": s, "own_pct": round(float(r["own"]), 1), "year_pct": round(float(r["year"]), 1), "close": float(cls.iloc[k][s])}
                for s, r in t.iterrows()]
    sc = scores("mom12", k, growth, ret, liq).dropna().nlargest(top)
    return [{"rank": i + 1, "symbol": s, "mom_12_1_pct": round(float(v) * 100, 1), "close": float(cls.iloc[k][s])}
            for i, (s, v) in enumerate(sc.items())]


def weak_market(con, d: str, days: int = 200) -> bool:
    """Nifty closed below its own `days`-session average (unknown history counts as normal)."""
    c = [x[0] for x in con.execute("SELECT close FROM index_bars WHERE name='Nifty 50' AND date<=? AND close>0 ORDER BY date DESC LIMIT ?", (d, days))]
    return len(c) == days and c[0] < sum(c) / days


def brake(con, d: str, symbols: list[str]) -> dict:
    """How much of the money may be in these stocks at d's close: less when they swing wildly together, half of that in a weak market."""
    from .momentum import _panel, join_names, new_names
    c = cfg()
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC LIMIT ?", (d, own_strength.SWING_DAYS))][::-1]
    new = new_names(con, d, days[0])
    df = _panel(con, days[0], [*symbols, *new])
    df = join_names(df[df["date"] <= d], new)
    df = df[df["symbol"].isin(symbols)]
    x = df.pivot(index="date", columns="symbol", values="ret").reindex(index=days, columns=symbols).fillna(0).to_numpy()
    swing, weak = own_strength.swing(x), weak_market(con, d)
    return {"share": round(own_strength.share(swing, weak, c["swing_target"] / 100, c["weak_share"]), 3), "swing_pct": round(swing * 100, 1), "weak": weak}


def _state(con) -> dict:
    """Own-strength halves: the share of money in stocks, the list it belongs to and when it was last looked at."""
    return json.loads(kv_get(con, "mom_share") or "{}")


def _because(b: dict) -> str:
    return (f"these stocks swing {b['swing_pct']:.0f}% a year" if b["share"] < 1 and b["swing_pct"] > cfg()["swing_target"] else "calm stocks") \
        + (", Nifty is below its 200-day average" if b["weak"] else "")


def _nav(con, half: int, d: str, cash: float) -> tuple[float, float]:
    inv = 0.0
    for p in con.execute("SELECT symbol, qty, avg_price FROM mom_positions WHERE half=?", (half,)).fetchall():
        inv += p["qty"] * (_last_close(con, p["symbol"], d) or p["avg_price"])
    return inv, cash + inv


def _renamed(con, d: str) -> list[str]:
    """A company got a new symbol: the shares are the same (same ISIN), so the book, its orders, the kept lists and the price history follow."""
    done, state, kept = [], _state(con), json.loads(kv_get(con, "mom_decided") or "{}")
    for (old,) in con.execute("SELECT symbol FROM mom_positions UNION SELECT symbol FROM mom_orders WHERE status='pending'").fetchall():
        if _bar(con, old, d):
            continue
        i = con.execute("SELECT isin FROM daily_bars WHERE symbol=? AND isin<>'' ORDER BY date DESC LIMIT 1", (old,)).fetchone()
        new = con.execute("SELECT symbol FROM daily_bars WHERE isin=? AND date=? AND symbol<>? LIMIT 1", (i[0], d, old)).fetchone() if i else None
        if not new:
            continue
        for t in ("daily_bars", "delivery", "fo_facts", "corp_actions", "mom_positions", "mom_orders"):
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                con.execute(f"UPDATE OR IGNORE {t} SET symbol=? WHERE symbol=?", (new[0], old))
        for x in state.values():
            x["names"] = [new[0] if n == old else n for n in x["names"]]
        for p in (p for x in kept.values() for p in x.get("top", []) if p["symbol"] == old):
            p["symbol"] = new[0]
        done.append(f"{old} is now {new[0]}")
    if done:
        kv_set(con, "mom_share", json.dumps(state))
        kv_set(con, "mom_decided", json.dumps(kept))
    return done


def _unlisted(con, d: str) -> list[str]:
    """Held stocks that opened far below the close before, without a split in NSE's list. The holder did not lose this: he got shares of the
    new company or the right to buy cheap ones. The book counts it like a split and that day as zero, no gain and no loss. A stock that did
    not trade the session before is another matter: after a long halt the lower price is a real loss (_last_close takes it after 3 sessions)."""
    before = con.execute("SELECT MAX(date) FROM daily_bars WHERE date<?", (d,)).fetchone()[0]
    done = []
    for (s,) in con.execute("SELECT DISTINCT symbol FROM mom_positions WHERE opened<?", (d,)).fetchall():
        b, prev = _bar(con, s, d), _bar(con, s, before) if before else None
        known = min(_last_close(con, s, before), prev["close"]) if prev and prev["close"] else None        # both: the price we trust and the one printed
        listed = con.execute("SELECT factor FROM corp_actions WHERE symbol=? AND ex_date=?", (s, d)).fetchone()
        due = (known or 0) * (listed["factor"] if listed and listed["factor"] else 1)              # the price to expect after what NSE has listed
        if b and known and b["open"] and b["open"] < GAP * due and b["close"] < CRASH * due:
            con.execute("INSERT OR REPLACE INTO corp_actions(symbol, ex_date, factor, subject) VALUES (?,?,?,?)", (s, d, round(b["close"] / known, 6), UNLISTED))
            done.append(s)
    return done


def _corp_actions(con, d: str) -> list[str]:
    """Split / bonus: more shares at a lower price, same money. Each one exactly once, also when the evening job runs
    twice, missed the ex-date, or NSE listed the split late."""
    seen = json.loads(kv_get(con, "mom_splits") or "{}")                          # the factor already used for each half, stock and day
    done, seen = [], seen if isinstance(seen, dict) else dict.fromkeys(seen)
    for r in con.execute("SELECT p.half, p.symbol, p.qty, p.avg_price, c.factor, c.ex_date FROM mom_positions p JOIN corp_actions c "
                         "ON c.symbol=p.symbol AND c.ex_date>p.opened AND c.ex_date<=? ORDER BY c.ex_date", (d,)).fetchall():
        key = f"{r['half']}:{r['symbol']}:{r['ex_date']}"
        if not r["factor"] or not 0 < r["factor"] < 1 or (key in seen and abs((seen[key] or r["factor"]) / r["factor"] - 1) < 1e-4):
            continue
        f = r["factor"] / (seen.get(key) or 1)                                      # NSE's exact figure came after our own estimate: only the difference
        p = con.execute("SELECT qty, avg_price FROM mom_positions WHERE half=? AND symbol=?", (r["half"], r["symbol"])).fetchone()
        con.execute("UPDATE mom_positions SET qty=?, avg_price=? WHERE half=? AND symbol=?",
                    (int(round(p["qty"] / f)), p["avg_price"] * f, r["half"], r["symbol"]))
        con.execute("UPDATE mom_orders SET qty=CAST(ROUND(qty/?) AS INTEGER) WHERE half=? AND symbol=? AND side='SELL' AND status='pending' AND qty IS NOT NULL "
                    "AND decided_on<?", (f, r["half"], r["symbol"], r["ex_date"]))
        seen[key] = r["factor"]
        done.append(r["symbol"])
    if done:
        kv_set(con, "mom_splits", json.dumps(seen))
    return done


def _fill(con, d: str, cash: dict) -> dict:
    """Fill the orders decided before d: sells at the open, then buys at the close with the money available."""
    idle = cfg().get("idle")                                  # the overnight fund gets what is left after everything else is bought
    out = {"sold": 0, "bought": 0, "waiting": 0, "expired": 0}
    pend = con.execute("SELECT * FROM mom_orders WHERE status='pending' AND decided_on<? ORDER BY side DESC, id",
                       (d,)).fetchall()                       # SELL before BUY
    buys_left = {}                                            # money still wanted by each half: short cash is shared in proportion
    for o in pend:
        if o["side"] == "BUY":
            buys_left[o["half"]] = buys_left.get(o["half"], 0) + (0 if o["symbol"] == idle else o["target_value"])
    for o in sorted(pend, key=lambda o: o["side"] == "BUY" and o["symbol"] == idle):
        price, kind = _fill_price(con, o["symbol"], d, o["side"]), product(o["symbol"])
        slip = ch.slippage_pct(kind) / 100
        if not price:
            if o["side"] == "BUY" and _sessions(con, o["decided_on"], d) >= EXPIRE_SESSIONS:   # sells never give up
                con.execute("UPDATE mom_orders SET status='expired', note='no price for 5 sessions' WHERE id=?", (o["id"],))
                out["expired"] += 1
            else:
                out["waiting"] += 1
            if o["side"] == "BUY" and o["symbol"] != idle:
                buys_left[o["half"]] -= o["target_value"]
            continue
        h = o["half"]
        if o["side"] == "SELL":
            pos = con.execute("SELECT qty, avg_price FROM mom_positions WHERE half=? AND symbol=?",
                              (h, o["symbol"])).fetchone()
            if not pos:
                con.execute("UPDATE mom_orders SET status='cancelled', note='not held' WHERE id=?", (o["id"],))
                continue
            px = price * (1 - slip) if kind == PRODUCT else round(price * (1 - slip), 2)        # thousands of units: a fund's price has only two decimals
            n = min(o["qty"], pos["qty"]) if o["qty"] else pos["qty"]            # a number of shares is written only when a part is sold
            c = ch.fill_charges(kind, "SELL", px, n).total
            cash[h] += n * px - c
            pnl = n * (px - pos["avg_price"]) - c
            if n == pos["qty"]:
                con.execute("DELETE FROM mom_positions WHERE half=? AND symbol=?", (h, o["symbol"]))
            else:
                con.execute("UPDATE mom_positions SET qty=qty-? WHERE half=? AND symbol=?", (n, h, o["symbol"]))
            con.execute("UPDATE mom_orders SET status='filled', fill_date=?, fill_price=?, qty=?, charges=?, pnl=? "
                        "WHERE id=?", (d, round(px, 2), n, c, round(pnl, 2), o["id"]))
            out["sold"] += 1
        else:
            px = price * (1 + slip) if kind == PRODUCT else round(price * (1 + slip), 2)
            value = min(o["target_value"], cash[h] * o["target_value"] / max(buys_left[h], o["target_value"]))
            qty = math.floor(value / (px * 1.0015))
            buys_left[h] -= 0 if o["symbol"] == idle else o["target_value"]
            if qty <= 0:
                con.execute("UPDATE mom_orders SET status='skipped', note='not enough cash' WHERE id=?", (o["id"],))
                continue
            c = ch.fill_charges(kind, "BUY", px, qty).total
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
        if own_rule(half, d) and last[str(half)] < c.get("rule_from", ""):       # the list still comes from the old rule: decide anew at once
            return True
        return _sessions(con, last[str(half)], d) >= c["cycle"]
    if half % CALM == 0:
        return True
    first = last.get(str(half - half % CALM))   # later halves start `offset` sessions after the book's first half
    return bool(first) and _sessions(con, first, d) >= c["offset"] * (half % CALM)


def _decide(con, half: int, d: str, cash: float, top: list[dict], b: dict | None = None) -> dict:
    c, own = cfg(), own_rule(half, d)
    con.execute("UPDATE mom_orders SET status='cancelled', note='replaced by the new list' WHERE half=? AND status='pending' AND decided_on<?", (half, d))
    held = {r["symbol"]: r["qty"] for r in _stocks(con, half)}
    room = in_gold(half, d) and held and not con.execute("SELECT 1 FROM mom_positions WHERE half=? AND symbol=?", (half, c["gold"])).fetchone()
    want = [p["symbol"] for p in top]
    why = {p["symbol"]: f"rank {p['rank']}: " + (f"rose {p['own_pct']:+.0f}% in a year on its own, beyond the market's move" if "own_pct" in p else
                                                f"{p['mom_12_1_pct']:+.0f}% in the year to last month") for p in top}
    _, nav = _nav(con, half, d, cash)
    b = (b or brake(con, d, want)) if own else {"share": 1.0}
    each = round(nav * in_stocks(half, d) * b["share"] / c["top"], 2)
    smaller = half < CALM and at_work(half, d) < 1 and held and not con.execute("SELECT 1 FROM mom_orders WHERE half=? AND decided_on<? AND decided_on>=?",
                                                                               (half, d, c["at_work"][-1][0])).fetchone()
    sells, buys = sorted(set(held) - set(want)), [s for s in want if s not in held]
    for s in sells:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, status, note) "
                    "VALUES (?,?,?,'SELL','pending','no longer in the list')", (d, half, s))
    for s in buys:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) "
                    "VALUES (?,?,?,'BUY',?,'pending',?)", (d, half, s, each, why[s]))
    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    last[str(half)] = d
    kv_set(con, "mom_last_decision", json.dumps(last))
    out = {"half": half, "sell": sells, "buy": buys, "keep": sorted(set(held) & set(want))}
    if own:
        out["sized"] = [s for s in want if s in held and _resize(con, half, d, s, held[s], each, c["band"], "a smaller position: less money at risk" if smaller else "makes room for the gold fund" if room else "back to an equal part")]
        state = _state(con)
        state[str(half)] = b | {"looked": d, "names": want}
        kv_set(con, "mom_share", json.dumps(state))
        out["share"] = b["share"]
    return out


def _resize(con, half: int, d: str, symbol: str, qty: int, goal: float, band: float, note: str) -> bool:
    """Queue the part that is too much (sold at the open) or missing (bought at the close), unless the stock is near enough to its goal."""
    price = _last_close(con, symbol, d)
    value = qty * price if price else 0
    if not value or goal <= 0 or abs(value / goal - 1) <= band:
        return False
    if value > goal:
        n = math.floor(qty * (1 - goal / value))
        if n < 1:
            return False
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, qty, status, note) VALUES (?,?,?,'SELL',?,'pending',?)",
                    (d, half, symbol, n, note))
    else:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) VALUES (?,?,?,'BUY',?,'pending',?)",
                    (d, half, symbol, round(goal - value, 2), note))
    return True


def _look(con, half: int, d: str, cash: float, decided: dict | None = None) -> dict | None:
    """Between two decisions: is the share of money in stocks still right? Changed only when it moves by `step` or more, all stocks alike."""
    c, state = cfg(), _state(con)
    s = state.get(str(half))
    if not s or not own_rule(half, d) or _sessions(con, s["looked"], d) < c["check"]:
        return None
    was = (decided or {}).get(f"{d}:{half}")
    b = was["brake"] if was and "brake" in was else brake(con, d, s["names"])
    if decided is not None:
        decided[f"{d}:{half}"] = {"brake": b}
    s["looked"] = d
    if abs(b["share"] - s["share"]) < c["step"]:
        kv_set(con, "mom_share", json.dumps(state))
        return None
    busy = {r[0] for r in con.execute("SELECT symbol FROM mom_orders WHERE half=? AND status='pending'", (half,))}
    held = [r for r in _stocks(con, half) if r["symbol"] not in busy]
    value = {r["symbol"]: r["qty"] * (_last_close(con, r["symbol"], d) or 0) for r in held}
    _, nav = _nav(con, half, d, cash)
    now_in = sum(value.values())
    factor = nav * in_stocks(half, d) * b["share"] * len(held) / c["top"] / now_in if now_in else 1
    note = f"money in stocks {s['share'] * 100:.0f}% -> {b['share'] * 100:.0f}%: {_because(b)}"
    sized = [r["symbol"] for r in held if _resize(con, half, d, r["symbol"], r["qty"], value[r["symbol"]] * factor, 0, note)]
    state[str(half)] = s | b
    kv_set(con, "mom_share", json.dumps(state))
    return {"half": half, "share": b["share"], "why": note, "sized": sized}


def _stops(con, half: int, d: str) -> list[str]:
    """Queue a sale at the next open for holdings that closed the stop's per cent below the start of this cycle."""
    c, out = cfg(), []
    c = c | {"stop_pct": c.get("own_stop_pct", 25)} if own_rule(half, d) else c
    last = json.loads(kv_get(con, "mom_last_decision") or "{}").get(str(half))
    if not c.get("stop_pct") or not last or last == d:
        return out
    for p in _stocks(con, half):
        b = con.execute("SELECT date, open FROM daily_bars WHERE symbol=? AND date>? AND date<=? ORDER BY date, "
                        "series!='EQ' LIMIT 1", (p["symbol"], last, d)).fetchone()
        close = _last_close(con, p["symbol"], d)
        if not b or not b["open"] or not close or not _bar(con, p["symbol"], d):
            continue
        ref = _price(con, p["symbol"], b["date"], "close" if b["date"] >= BUY_AT_CLOSE else "open") or _last_close(con, p["symbol"], b["date"])
        for f in con.execute("SELECT factor FROM corp_actions WHERE symbol=? AND ex_date>? AND ex_date<=?",
                             (p["symbol"], b["date"], d)).fetchall():
            if f["factor"] and 0 < f["factor"] < 1:
                ref *= f["factor"]
        waiting = con.execute("SELECT id, qty FROM mom_orders WHERE half=? AND symbol=? AND side='SELL' AND status='pending' ORDER BY qty IS NOT NULL",
                              (half, p["symbol"])).fetchone()
        if close < ref * (1 - c["stop_pct"] / 100) and waiting and waiting["qty"]:        # only a part was to be sold: now all of it
            con.execute("UPDATE mom_orders SET qty=NULL, note=? WHERE id=?", (f"stop-loss: fell {c['stop_pct']:g}%", waiting["id"]))
            out.append(p["symbol"])
        elif close < ref * (1 - c["stop_pct"] / 100) and not waiting:
            con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, status, note) "
                        "VALUES (?,?,?,'SELL','pending',?)", (d, half, p["symbol"], f"stop-loss: fell {c['stop_pct']:g}%"))
            out.append(p["symbol"])
    return out


def _park(con, half: int, d: str, cash: float, new_list: bool) -> list[str]:
    """The last step of an evening: orders for the gold fund, and for the overnight fund, which holds what is not needed tomorrow.
    A fund without a price today is left alone: its money stays cash."""
    c, out = cfg(), []
    con.execute(f"UPDATE mom_orders SET status='cancelled', note='worked out again' WHERE half=? AND status='pending' AND decided_on<? "
                f"AND symbol IN ({','.join('?' * len(funds()))})", (half, d, *funds()))
    _, nav = _nav(con, half, d, cash)
    have = dict(con.execute("SELECT symbol, qty FROM mom_positions WHERE half=?", (half,)).fetchall())
    price = {s: _last_close(con, s, d) for s in funds() if _bar(con, s, d)}

    def order(symbol: str, money: float, note: str) -> None:
        """money > 0: buy for that much; < 0: sell that much (everything when almost nothing would be left)."""
        if money > 0:
            con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) VALUES (?,?,?,'BUY',?,'pending',?)",
                        (d, half, symbol, round(money, 2), note))
        else:
            n = min(math.ceil(-money / price[symbol]), have[symbol])
            n = None if (have[symbol] - n) * price[symbol] < LEFT * nav else n
            con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, qty, status, note) VALUES (?,?,?,'SELL',?,'pending',?)", (d, half, symbol, n, note))
        out.append(symbol)
    gold, idle, part = c.get("gold"), c.get("idle"), in_gold(half, d)
    if price.get(gold):
        value = have.get(gold, 0) * price[gold]
        if not value or new_list and abs(value / nav - part) >= c["gold_band"] * at_work(half, d):
            order(gold, part * nav - value, f"{part * 100:.0f}% of the money is kept in gold" + (", a quarter of what is at work" if at_work(half, d) < 1 else ""))
    if price.get(idle):
        buys, sells = 0.0, 0.0
        for o in con.execute("SELECT symbol, side, qty, target_value FROM mom_orders WHERE half=? AND status='pending'", (half,)).fetchall():
            if o["side"] == "BUY":
                buys += o["target_value"]
            else:
                sells += min(o["qty"] or 9e9, have.get(o["symbol"], 0)) * (_last_close(con, o["symbol"], d) or 0)
        free = cash + sells * .99 - buys - LEFT * nav                             # tomorrow's opening prices are not known yet: a little is kept back
        if free > 2 * LEFT * nav:
            order(idle, free, "money that is not needed now")
        elif free < 0 and have.get(idle):
            order(idle, free, "pays for the new stocks")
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
    interest = _interest(con, ds)
    renamed, unlisted = _renamed(con, ds), _unlisted(con, ds)
    splits = _corp_actions(con, ds)               # before the fills: today's open is already the after-split price
    out = {"date": ds, "fills": _fill(con, ds, cash), "splits": splits, "renamed": renamed, "unlisted": unlisted, "decisions": [],
           "history_loaded": fill_history(con, d)}
    out["no_price"] = [r[0] for r in con.execute("SELECT DISTINCT symbol FROM mom_positions ORDER BY symbol").fetchall() if not _bar(con, r[0], ds)]
    out["stops"] = [s for h in _halves() if not _due(con, h, ds) for s in _stops(con, h, ds)]
    decided = json.loads(kv_get(con, "mom_decided") or "{}")       # what was decided stays, also when prices or splits are repaired later
    looked = [_look(con, h, ds, cash[h], decided) for h in _halves() if not _due(con, h, ds)]
    out["brake"] = [x for x in looked if x]
    tops: dict = {}
    splits_known = False
    for h in _halves():
        if _due(con, h, ds):
            calm, was = h >= CALM, decided.get(f"{ds}:{h}")
            if was and "top" in was and was.get("work", 1.0) == at_work(h, ds):
                out["decisions"].append(_decide(con, h, ds, cash[h], was["top"], was.get("brake")))
                continue
            if not splits_known:
                _year_of_splits(con, d)
                splits_known = True
            if at_work(h, ds) < 1:
                tops.pop(calm, None)                             # the price of a share must fit into this half's own part
            if calm not in tops:
                fits = _nav(con, h, ds, cash[h])[1] * in_stocks(h, ds) / c["top"] if at_work(h, ds) < 1 else None
                tops[calm] = picks(con, ds, calm=calm, own=own_rule(h, ds), **({"dearest": fits} if fits else {}))
                if calm and weak_market(con, ds):
                    tops[calm] = tops[calm][:c["top"] // 2]
                    out["weak_market"] = True
            top = tops[calm]
            if not top:
                out["warning"] = "not enough price history yet (needs 260 sessions); more is loaded each evening"
                break
            b = brake(con, ds, [p["symbol"] for p in top]) if own_rule(h, ds) else None
            decided[f"{ds}:{h}"] = {"top": top} | ({"brake": b} if b else {}) | ({"work": at_work(h, ds)} if at_work(h, ds) < 1 else {})
            out["decisions"].append(_decide(con, h, ds, cash[h], top, b))
    kv_set(con, "mom_decided", json.dumps(decided))
    new_lists = {x["half"] for x in out["decisions"]}
    out["funds"] = sorted({s for h in _halves() if in_gold(h, ds) and "warning" not in out for s in _park(con, h, ds, cash[h], h in new_lists)})
    for h in _halves():
        inv, nav = _nav(con, h, ds, cash[h])
        con.execute("INSERT OR REPLACE INTO mom_nav(date, half, cash, invested, nav) VALUES (?,?,?,?,?)",
                    (ds, h, round(cash[h], 2), round(inv, 2), round(nav, 2)))
    _set_cash(con, cash)
    kv_set(con, "mom_interest", json.dumps(interest))
    return out


def _interest(con, d: str) -> dict[str, float]:
    """What the overnight fund of the main book earned each day: known before the day's orders are filled."""
    known, idle = json.loads(kv_get(con, "mom_interest") or "{}"), cfg().get("idle")
    before = con.execute("SELECT MAX(date) FROM daily_bars WHERE date<?", (d,)).fetchone()[0]
    qty = con.execute("SELECT SUM(qty) FROM mom_positions WHERE half<? AND symbol=?", (CALM, idle)).fetchone()[0]
    a, b = (_last_close(con, idle, x) if qty and x else None for x in (before, d))
    if d not in known:
        known[d] = round(qty * (b - a), 2) if a and b else 0.0
    return known


def working(con: sqlite3.Connection) -> list[tuple[str, float]]:
    """The main book as if only the money at work existed: 1.0 at the start, one value a day. This is what has to beat Nifty; the interest
    of the money that waits is left out."""
    c, out, value, seen = cfg(), [], 1.0, []
    known, was = json.loads(kv_get(con, "mom_interest") or "{}"), float(c["capital"])
    for d, nav in con.execute("SELECT date, SUM(nav) FROM mom_nav WHERE half<? GROUP BY date ORDER BY date", (CALM,)).fetchall():
        part = size_on(seen)
        value *= 1 + (nav - was - (known.get(d, 0.0) if part < 1 else 0.0)) / (was * part)
        out.append((d, value))
        was = nav
        seen.append(d)
    return out


def long_test() -> dict | None:
    """The saved 20-year test of the main rule (tradelab/own_strength.py) for the website."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "research" / "own_strength.json"
    return json.loads(f.read_text()) if f.exists() else None


def view(con: sqlite3.Connection, book: str = "main", upto: str = "9999") -> dict:
    """Everything the website shows for one book: main or calm. upto: the day it is valued at (an old day may be booked again later)."""
    c, mine = cfg(), BOOKS[book]
    capital = c["capital"] if book == "main" else c.get("calm_capital", 0)
    _ensure(con)
    nav = pd.read_sql_query("SELECT date, SUM(nav) nav, SUM(cash) cash, SUM(invested) invested FROM mom_nav "
                            f"WHERE {mine} GROUP BY date ORDER BY date", con)
    pos = [dict(r) for r in con.execute(
        f"SELECT half % 10 half, symbol, qty, avg_price, opened FROM mom_positions WHERE {mine} ORDER BY symbol")]
    for p in pos:
        p["close"] = _last_close(con, p["symbol"], upto)
        p["value"] = round(p["qty"] * (p["close"] or p["avg_price"]), 2)
        p["pnl"] = round(p["qty"] * ((p["close"] or p["avg_price"]) - p["avg_price"]), 2)
        p["fund"] = {c.get("gold"): "gold", c.get("idle"): "overnight"}.get(p["symbol"])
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
    state = {h: {k: x.get(k) for k in ("share", "swing_pct", "weak", "looked")} for h, x in _state(con).items()} if book == "main" else {}
    return {"next_in_sessions": nxt, "brake": state, "rule": "own" if book == "main" and c.get("rule") == "own" else "plain", "capital": capital, "top": c["top"], "halves": c["halves"], "cycle": c["cycle"],
            "at_work": at_work(0, latest or "") if book == "main" else 1.0, "interest": json.loads(kv_get(con, "mom_interest") or "{}") if book == "main" else {},
            "nav": nav.round(2).to_dict("records"), "positions": pos, "orders": orders,
            "realised": round(con.execute(f"SELECT COALESCE(SUM(pnl),0) FROM mom_orders WHERE status='filled' AND {mine}"
                                          ).fetchone()[0], 2),
            "nifty_same_period_pct": bench, "last_decision": last, "research": research}
