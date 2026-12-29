"""Where the money went: every trade's result split into rupees, so that each loss has a cause and not a story.

  market     what the same money would have done in the average of the 200 most traded stocks, over the same time
  industry   what its industry did beyond that (needs at least three other stocks)
  stock      what only this stock did (for the gold fund and the overnight fund of the swing book: everything they did)
  exit       sold or bought back at another price than that day's close: the stop-loss, the target or the fixed time
  slippage   a worse price than the reference price we planned with
  charges    brokerage, taxes and fees

The six parts always add up to the trade's net result. Two more figures stand beside the sum: `too_big` (the part of the result that comes from
buying more than the plan allows: a mistake, not bad luck) and, for day trades, `late_1_min` (what selling one minute after the open would have
cost). For the losers the outside facts are looked up as well: company news, insiders and pledges, business figures, size.

One loss proves nothing. A rule changes only when the change passes the old years (research/ideas_log.md).
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from . import charges, day_brain, momentum_book
from .day_facts import industry, kind_of

PARTS = ("market", "industry", "stock", "exit", "slippage", "charges")
SAYS = {"market": "the whole market moved against it", "industry": "its whole industry moved against it", "stock": "only this stock moved against it",
        "exit": "the price at which we got out (stop-loss, target or fixed time)", "slippage": "a worse price than planned", "charges": "charges: the move was too small"}
TOP = 200
ODD = .6                                 # a bigger move over the whole time is a split or a wrong price, not a market move
DAY, SWING = "equity_intraday", "equity_delivery"


class Moves:
    """Moves of all stocks between two moments, splits taken out. A moment is (day, 'open' or 'close')."""

    def __init__(self, con: sqlite3.Connection):
        self.con, self.px, self.big, self.group = con, {}, {}, industry()

    def prices(self, d: str) -> pd.DataFrame:
        if d not in self.px:
            f = momentum_book.funds()
            df = pd.read_sql_query("SELECT symbol, series, open, close FROM daily_bars WHERE date=? AND (isin IS NULL OR isin NOT LIKE 'INF%' "
                                   f"OR symbol IN ({','.join('?' * len(f))}))", self.con, params=[d, *f])
            df["other"] = df["series"] != "EQ"                                  # a stock moved to another series still has a price
            self.px[d] = df.sort_values("other").drop_duplicates("symbol").set_index("symbol")[["open", "close"]].astype(float)
        return self.px[d]

    def largest(self, d: str) -> list[str]:
        """The 200 most traded stocks before d, largest first: known when the trade was made."""
        if d not in self.big:
            first = self.con.execute("SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_bars WHERE date<? ORDER BY date DESC LIMIT 126)", (d,)).fetchone()[0]
            self.big[d] = [r[0] for r in self.con.execute(
                "SELECT symbol FROM daily_bars WHERE date>=? AND date<? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
                "GROUP BY symbol ORDER BY SUM(turnover) DESC", (first or d, d))]
        return self.big[d]

    def splits(self, a: str, b: str) -> pd.Series:
        rows = self.con.execute("SELECT symbol, factor FROM corp_actions WHERE ex_date>? AND ex_date<=? AND factor>0 AND factor<1", (a, b)).fetchall()
        return pd.Series([r[1] for r in rows], index=[r[0] for r in rows], dtype=float).groupby(level=0).prod()

    def between(self, a: tuple[str, str], b: tuple[str, str]) -> pd.Series:
        p, q = self.prices(a[0])[a[1]], self.prices(b[0])[b[1]]
        f = self.splits(a[0], b[0]).reindex(p.index).fillna(1.0)
        x = (q.reindex(p.index) / (p * f) - 1).replace([np.inf, -np.inf], np.nan)
        return x

    def others(self, symbol: str, a: tuple, b: tuple) -> tuple[float, float | None]:
        """(average of the 200 most traded, average of its industry or None), without the stock itself."""
        x = self.between(a, b).drop(symbol, errors="ignore")
        x = x[x.abs() < ODD]
        big = self.largest(a[0])
        market = x.reindex(big[:TOP]).dropna().mean()
        g = self.group.get(symbol)
        same = x.reindex([s for s in big[:500] if g and self.group.get(s) == g]).dropna()
        return (0.0 if pd.isna(market) else float(market)), (float(same.mean()) if len(same) >= 3 else None)


def split(symbol: str, sign: int, qty: float, start: float, end: float, close: float, paid: float, got: float, costs: float,
          market: float, ind: float | None) -> dict:
    """One trade. sign: 1 bought, -1 sold short. start, end: reference prices of entry and exit before slippage; close: that last day's close;
    paid, got: the booked entry and exit prices."""
    qty, start, end, close = float(qty), float(start), float(end), float(close)
    money, move, other = qty * start, close / start - 1, market if ind is None else ind
    p = {"market": sign * market * money, "industry": 0.0 if ind is None else sign * (ind - market) * money, "stock": sign * (move - other) * money,
         "exit": sign * (end - close) * qty, "slippage": -sign * ((paid - start) + (end - got)) * qty, "charges": -costs}
    net = round(float(sum(p.values())), 2)
    p = {k: round(float(v), 2) + 0.0 for k, v in p.items()}
    p["stock"] = round(p["stock"] + net - sum(p.values()), 2)                                         # rounding: the parts must add up to the paisa
    worst = min(p, key=p.get)
    return {"symbol": symbol, "net": net, "parts": p, "cause": worst if net < 0 else None, "why": SAYS[worst] if net < 0 else ""}


def day_trades(con: sqlite3.Connection, d: str, m: Moves | None = None, late: dict[str, float] | None = None) -> list[dict]:
    """The day brain's short sales of d. late: price one minute after the open, if known."""
    m, out, slip = m or Moves(con), [], charges.slippage_pct(DAY) / 100
    for t in con.execute("SELECT * FROM trades WHERE setup=? AND session_date=? AND status='closed' ORDER BY id", (day_brain.SETUP, d)).fetchall():
        p = m.prices(d)
        if t["symbol"] not in p.index:
            continue
        o, c = p.loc[t["symbol"], ["open", "close"]]
        raw = o if abs(t["entry_price"] / (o * (1 - slip)) - 1) < .002 else t["entry_price"] / (1 - slip)     # live fills may differ from the official open
        mk, ind = m.others(t["symbol"], (d, "open"), (d, "close"))
        x = split(t["symbol"], -1, t["qty"], raw, t["exit_price"] / (1 + slip), c, t["entry_price"], t["exit_price"], t["charges"] or 0.0, mk, ind)
        x |= {"kind": "day trade", "from": d, "to": d, "how": t["exit_reason"], "amount": round(t["qty"] * raw)}
        if late and late.get(t["symbol"]):
            x["late_1_min"] = round(float((late[t["symbol"]] - raw) * t["qty"]), 2)
        out.append(x)
    return out


def _lots(con: sqlite3.Connection, m: Moves, half: int, symbol: str, d: str, qty: float, sold: dict | None = None) -> list[dict]:
    """The purchases behind `qty` shares at the end of d (before the sale, for shares sold on d): a stock can be bought more often and sold in
    parts. A sale takes the same part of every purchase, as the average price of the book does."""
    lots, last = [], None
    for o in con.execute("SELECT * FROM mom_orders WHERE half=? AND symbol=? AND status='filled' AND fill_date<=? ORDER BY fill_date, side DESC, id", (half, symbol, d)):
        if sold and (o["fill_date"] > sold["fill_date"] or o["fill_date"] == sold["fill_date"] and o["id"] >= sold["id"] or o["fill_date"] == d and o["side"] == "BUY"):
            continue
        f = m.splits(last, o["fill_date"]).get(symbol, 1.0) if last else 1.0
        lots = [x | {"qty": x["qty"] / f, "avg_price": x["avg_price"] * f} for x in lots]
        last = o["fill_date"]
        if o["side"] == "BUY":
            lots.append({"half": half, "symbol": symbol, "qty": float(o["qty"]), "avg_price": (o["qty"] * o["fill_price"] + (o["charges"] or 0)) / o["qty"], "opened": last})
        else:
            left = 1 - o["qty"] / max(sum(x["qty"] for x in lots), o["qty"], 1)
            lots = [x | {"qty": x["qty"] * left} for x in lots] if left > .005 else []
    f = m.splits(last, d).get(symbol, 1.0) if last else 1.0
    have = sum(x["qty"] for x in lots) / f
    return [x | {"qty": x["qty"] / f * qty / have, "avg_price": x["avg_price"] * f, "sold": sold} for x in lots] if have else []


def swing_trades(con: sqlite3.Connection, d: str, book: str = "main", m: Moves | None = None, sold_since: str = "", today: bool = False) -> list[dict]:
    """The momentum book: what is held, valued at d's close, and what was sold since `sold_since`. A stock bought in two steps gives two rows.
    today: only what happened on d (from the close before), which adds up to the book's gain or loss of the day."""
    m, out, funds = m or Moves(con), [], momentum_book.funds()
    mine, held = momentum_book.BOOKS[book], []
    for r in con.execute(f"SELECT half, symbol, qty, avg_price, opened FROM mom_positions WHERE {mine}").fetchall():
        lots = _lots(con, m, r["half"], r["symbol"], d, r["qty"])
        held += lots if len(lots) > 1 else [dict(r) | {"sold": None}]
    for s in con.execute(f"SELECT * FROM mom_orders WHERE {mine} AND side='SELL' AND status='filled' AND fill_date<=? AND fill_date>?", (d, sold_since)).fetchall():
        held += _lots(con, m, s["half"], s["symbol"], s["fill_date"], s["qty"], dict(s))
    before = con.execute("SELECT MAX(date) FROM daily_bars WHERE date<?", (d,)).fetchone()[0]
    for h in held:
        s, sale, fund = h["symbol"], h["sold"], h["symbol"] in funds
        slip, others = charges.slippage_pct(momentum_book.product(s)) / 100, (lambda *a: (0.0, None)) if fund else m.others
        at, out_at = "close" if h["opened"] >= momentum_book.BUY_AT_CLOSE else "open", "close" if fund else "open"      # funds are sold at the close
        if today:
            if sale and sale["fill_date"] != d:
                continue
            if h["opened"] < d:                                                                      # held since an earlier day: no buying costs today
                p, q, end_at = m.prices(before), m.prices(d), out_at if sale else "close"
                if s not in p.index or s not in q.index:
                    continue
                start, end = p.loc[s, "close"] * m.splits(before, d).get(s, 1.0), q.loc[s, end_at]
                x = split(s, 1, h["qty"], start, end, end, start, sale["fill_price"] if sale else end, _part(h, sale),
                          *others(s, (before, "close"), (d, end_at)))
                out.append(x | {"kind": "swing", "from": before, "to": d if sale else None, "how": sale["note"] if sale else "held", "amount": round(h["qty"] * start)})
                continue
        a, b = (h["opened"], at), (sale["fill_date"], out_at) if sale else (d, "close")
        p, q = m.prices(a[0]), m.prices(b[0])
        if s not in p.index or s not in q.index or a[0] > b[0]:
            continue
        start = p.loc[s, at] * m.splits(a[0], b[0]).get(s, 1.0)
        end, bought = q.loc[s, b[1]], start * (1 + slip)
        buying = max(h["avg_price"] - bought, 0) * h["qty"]
        got = sale["fill_price"] if sale else end
        mk, ind = others(s, a, b)
        x = split(s, 1, h["qty"], start, end, end, bought, got, buying + _part(h, sale), mk, ind)
        out.append(x | {"kind": "swing", "from": a[0], "to": b[0] if sale else None, "how": sale["note"] if sale else "held", "amount": round(h["qty"] * start)})
    return out


def _part(h: dict, sale: dict | None) -> float:
    """This purchase's part of the selling charges."""
    return (sale["charges"] or 0) * h["qty"] / sale["qty"] if sale and sale["qty"] else 0.0


def older_trades(con: sqlite3.Connection, d: str, m: Moves | None = None, plan_money: float | None = None) -> list[dict]:
    """Swing trades of the older rules (table trades): bought at the open, sold by stop, target or time."""
    m, out, slip = m or Moves(con), [], charges.slippage_pct(SWING) / 100
    for t in con.execute("SELECT * FROM trades WHERE style='swing' AND session_date<=? ORDER BY id", (d,)).fetchall():
        end_day = (t["exit_time"] or "")[:10] if t["status"] == "closed" else d
        s, p, q = t["symbol"], m.prices(t["session_date"]), m.prices(end_day)
        if s not in p.index or s not in q.index:
            continue
        f = m.splits(t["session_date"], end_day).get(s, 1.0)
        start, paid = t["entry_price"] / (1 + slip) * f, t["entry_price"] * f
        gap = "gap" in (t["exit_reason"] or "")                                                      # got out at the open
        close = q.loc[s, "open" if gap else "close"]
        got = t["exit_price"] if t["status"] == "closed" else close
        end = close if t["status"] != "closed" else got if t["exit_reason"] == "target" else got / (1 - slip)
        mk, ind = m.others(s, (t["session_date"], "open"), (end_day, "open" if gap else "close"))
        x = split(s, 1, t["qty"] / f, start, end, close, paid, got, (t["charges"] or 0.0) if t["status"] == "closed" else 0.0, mk, ind)
        x |= {"kind": "older swing", "from": t["session_date"], "to": end_day if t["status"] == "closed" else None, "how": t["exit_reason"] or "held",
              "amount": round(t["qty"] * t["entry_price"])}
        if plan_money and x["amount"] > plan_money * 1.05:
            x["too_big"] = round(x["net"] * (1 - plan_money / x["amount"]), 2)
        out.append(x)
    return out


def plan_money() -> float:
    """The most one older swing trade may cost."""
    from .config import settings
    a = settings()["account"]
    return a["swing_capital"] * a["max_position_pct"] / 100


def total(rows: list[dict]) -> dict:
    """The parts of many trades added up, and how the wins compare with the losses."""
    won, lost = [x["net"] for x in rows if x["net"] > 0], [x["net"] for x in rows if x["net"] <= 0]
    out = {"trades": len(rows), "won": len(won), "net": round(sum(won) + sum(lost), 2), "parts": {k: round(sum(x["parts"][k] for x in rows), 2) for k in PARTS}}
    if won and lost and sum(lost):
        out["average_win"], out["average_loss"] = round(sum(won) / len(won), 2), round(sum(lost) / len(lost), 2)
        out["risk_reward"] = round(-out["average_win"] / out["average_loss"], 2)
    for k in ("too_big", "late_1_min"):
        if any(k in x for x in rows):
            out[k] = round(sum(x.get(k, 0) for x in rows), 2)
    return out


# ------------------------------------------------------------------ outside facts about a loser

PIT = "https://www.nseindia.com/api/{feed}?index=equities&symbol={s}&from_date={a:%d-%m-%Y}&to_date={b:%d-%m-%Y}"
NEW_FEED = date(2026, 5, 3)              # until then NSE's old list, from then on one small file for each disclosure


def _disclosures(symbol: str, since: date, until: date) -> list[tuple]:
    """(person, how, bought or sold, rupees) of every insider disclosure."""
    from .data.nse_http import archive, shared
    ref, out = {"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"}, []

    def rows(feed: str) -> list[dict]:
        j = shared().get(PIT.format(feed=feed, s=symbol.replace("&", "%26"), a=since, b=until), api=True, headers=ref).json()
        return (j.get("data") if isinstance(j, dict) else j) or []
    if since < NEW_FEED:
        out = [(x.get("personCategory"), x.get("acqMode"), x.get("tdpTransactionType"), x.get("secVal")) for x in rows("corporates-pit")]
    for x in (rows("corporates-pit-gg") if until >= NEW_FEED else [])[:40]:
        groups: dict = {}
        for tag, group, v in re.findall(r'<(?:[A-Za-z\-]+:)?([A-Za-z0-9]+)\b[^>]*contextRef="([^"]*)"[^>]*>([^<]{1,200})<', shared().get(archive(x["xmlFileName"]), headers=ref).text):
            groups.setdefault(group, {})[tag] = v
        out += [(g["CategoryOfPerson"], g.get("ModeOfAcquisitionOrDisposal"), g.get("SecuritiesAcquiredOrDisposedTransactionType"), g.get("SecuritiesAcquiredOrDisposedValueOfSecurity"))
                for g in groups.values() if g.get("CategoryOfPerson")]
    return out


def insiders(symbol: str, since: date, until: date) -> dict:
    """What the company's own people did with their shares, in rupees: {"directors bought": 2500000, "owners pledged": ...}."""
    out: dict = {}
    for person, how, side, value in _disclosures(symbol, since, until):
        person, how, side = (person or "").lower(), (how or "").lower(), (side or "").lower()
        who = "owners" if person.startswith("promoter") else "directors" if re.search("director|key managerial|relative", person) else None
        what = "lost to lenders" if "invo" in how and "pledge" in how else "pledged" if how == "pledge creation" else \
            ("sold" if "sale" in how or side.startswith("sel") else "bought") if re.search("market|block|bulk", how) and "off market" not in how else None
        try:
            v = float(value or 0)
        except ValueError:
            continue
        if who and what:
            out[f"{who} {what}"] = out.get(f"{who} {what}", 0) + v
    return {k: round(v) for k, v in out.items() if v >= 1e5}


def news(con: sqlite3.Connection, symbol: str, a: str, b: str) -> list[str]:
    """Real company news between two days, from the announcements already saved."""
    try:
        rows = con.execute("SELECT at, subject, kind FROM announcements WHERE symbol=? AND at>=? AND at<=? AND kind!='routine' ORDER BY at DESC", (symbol, a, b + " 23:59")).fetchall()
    except sqlite3.OperationalError:
        return []
    return [f"{r[0][:10]}: {r[1]}" for r in rows if kind_of(r[1] or "", "")[0] != "routine"][:3]


def facts(con: sqlite3.Connection, x: dict, d: str, m: Moves) -> dict:
    """News, insiders, business and size of one trade's stock. A fact that cannot be read is left out, never guessed."""
    s, a = x["symbol"], x["from"]
    rank = {n: i + 1 for i, n in enumerate(m.largest(a))}.get(s)
    out: dict = {"news": news(con, s, a, x["to"] or d), "size_rank": rank}
    try:
        out["insiders"] = insiders(s, date.fromisoformat(a) - timedelta(days=30), date.fromisoformat(x["to"] or d))
    except Exception:  # noqa: BLE001
        pass
    try:
        from .data import nse_results
        q = nse_results.quarterly(s, 1)
        if q:
            out["business"] = {k: q[0].get(k) for k in ("quarter", "revenue_cr", "profit_cr", "revenue_yoy_pct", "profit_yoy_pct") if q[0].get(k) is not None}
    except Exception:  # noqa: BLE001
        pass
    return out


def warnings(f: dict) -> list[str]:
    """Plain words for facts that speak against a stock."""
    b, i, out = f.get("business") or {}, f.get("insiders") or {}, []
    if (b.get("profit_cr") or 0) < 0:
        out.append("the company makes a loss")
    elif (b.get("profit_yoy_pct") or 0) <= -25:
        out.append(f"profit {b['profit_yoy_pct']:+.0f}% against the year before")
    if (b.get("revenue_yoy_pct") or 0) < 0:
        out.append(f"sales {b['revenue_yoy_pct']:+.0f}% against the year before")
    out += [f"{k} shares worth Rs {v / 1e7:.1f} crore" for k, v in i.items() if k.split(" ", 1)[1] != "bought" and v >= 1e6]
    if f.get("size_rank") and f["size_rank"] > 500:
        out.append(f"a small stock (number {f['size_rank']} by trading)")
    return out


def report(con: sqlite3.Connection, d: date | str, late: dict[str, float] | None = None, look_up: bool = False, plan_money: float | None = None) -> dict:
    """Everything for one evening: the day trades of d, both momentum books at d's close, and older swing trades."""
    d, m = str(d)[:10], Moves(con)
    momentum_book._ensure(con)
    out: dict = {"day": d}
    for name, rows in (("day trades", day_trades(con, d, m, late)), ("swing", swing_trades(con, d, "main", m)), ("swing, calm", swing_trades(con, d, "calm", m)),
                       ("older swing", older_trades(con, d, m, plan_money))):
        if rows:
            out[name] = total(rows) | {"list": sorted(rows, key=lambda x: x["net"])}
    for name, book in (("swing", "main"), ("swing, calm", "calm")):                                   # the day alone: why did the book rise or fall today?
        rows = swing_trades(con, d, book, m, today=True)
        if rows and name in out:
            out[name]["today"] = total(rows) | {"worst": [{k: x[k] for k in ("symbol", "net", "cause")} for x in sorted(rows, key=lambda x: x["net"])[:3] if x["net"] < 0]}
    if look_up:
        for name in ("day trades", "swing", "older swing"):
            for x in [x for x in out.get(name, {}).get("list", []) if x["net"] < 0][:5]:
                x["facts"] = facts(con, x, d, m)
                x["warnings"] = warnings(x["facts"])
    return out


def main(day: str | None = None, look_up: bool = True) -> None:
    from .db import session
    with session() as con:
        d = day or con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
        print(json.dumps(report(con, d or datetime.now().date().isoformat(), look_up=look_up), indent=1, default=str))
