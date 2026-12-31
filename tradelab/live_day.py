"""The running day from NSE's live prices, without a database: morning news, entry check and the result right after the close.

  python -m tradelab paper-now --short HEROMOTORS,IIFL --long CUPID,MCX --hold TMB:203:614.5      (from 07:00; --date for an earlier day)

Same rules as the paper book: day trades are sold at NSE's opening price with a 3% stop and bought back at 15:00 (F&O stocks) or 15:10,
swing buys (--long, Rs 50,000 each or SYMBOL:RUPEES) are filled at the closing price and swing sales (--sell) at the opening price, all with
charges and slippage. --hold shows the day's gain of the momentum stocks already held (shares and yesterday's close; of a stock sold in part only
the shares that stay), --hold-old that of older swing trades (--sell-old: those sold at the opening price), --up and --down score our 20 calls.
"on_1_lakh" is the number to watch: the day's result on Rs 1 lakh, half in the day trades and half in the momentum book. From 15:41 NSE shows the
official closing price, so the swing figures are final then. The books themselves are written later from NSE's daily file (cloud-day).
Paper trading only: nothing here places an order.
"""
from __future__ import annotations

from datetime import date, datetime, time

from . import charges, day_brain, momentum_book, news
from .data import nse_chart
from .handover import path
from .market import flat_by, is_trading_day, now, previous_trading_day, round_to_tick

CAPITAL, CASH_KEPT, SWING_EACH = 100_000, 0.05, 50_000
SHORT = "equity_intraday"
KEPT = "bought back to keep the profit"
CLOSING = 939                            # 15:39: from here on a candle shows the closing auction's price


def _all(symbol: str, d: date) -> list[tuple]:
    """(minute of the day, open, high, low, close), with the pre-open and the closing auction."""
    try:
        rows = nse_chart.candles(symbol, d)
    except Exception:  # noqa: BLE001
        return []
    return [((c["time"] // 60000) % 1440, c["open"], c["high"], c["low"], c["close"]) for c in rows if c.get("close")]


def _bars(symbol: str, d: date) -> list[tuple]:
    """The same for the market's own hours."""
    return [b for b in _all(symbol, d) if 555 <= b[0] < 930]


def _last(rows: list[tuple]) -> tuple[float, str, bool] | None:
    """Last price, its time, and whether it is the official close."""
    rows = [b for b in rows if b[0] >= 555]
    return (rows[-1][4], _clock(rows[-1][0]), rows[-1][0] >= CLOSING) if rows else None


def _clock(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def short(symbol: str, d: date, opening: float | None, money: float, fo_stock: bool = False, bars: list | None = None, leave: int | None = None) -> dict:
    """One day trade: sold at the opening price, followed minute by minute. leave: the minute in which all are bought back to keep the profit."""
    b = _bars(symbol, d) if bars is None else bars
    o = opening or (b[0][1] if b else None)
    if not o or not b:
        return {"symbol": symbol, "opening_price": o, "status": "no trades yet"}
    slip = charges.slippage_pct(SHORT) / 100
    qty, sold, stop = int(money // o), round(o * (1 - slip), 2), round_to_tick(o * (1 + day_brain.STOP_PCT / 100), "up")
    end = flat_by(fo_stock)
    status, price, at = "open", b[-1][4], b[-1][0]
    for m, op, hi, _, _ in b:
        if m >= end.hour * 60 + end.minute:
            status, price, at = "bought back at day end", op, m
            break
        if leave and m >= leave:
            status, price, at = KEPT, op, m
            break
        if hi >= stop:
            status, price, at = "stopped", max(op, stop), m
            break
    back = round(price * (1 + slip), 2)
    late = next((x[1] for x in b if x[0] >= 556), None)
    net = (sold - back) * qty - charges.round_trip(SHORT, sold, back, qty, "SHORT").total if qty else 0.0
    return {"symbol": symbol, "opening_price": o, "qty": qty, "sold": sold, "stop": stop, "price_0916": late, "status": status,
            "price": back, "time": _clock(at), "net": round(net, 2), "path": path(b, at)}


def swing(symbol: str, d: date, opening: float | None, money: float = SWING_EACH) -> dict:
    """One new swing buy, counted like the momentum book: at the closing price (before momentum_book.BUY_AT_CLOSE at the opening price),
    slippage and buying charges are taken off."""
    a, late = _all(symbol, d), d.isoformat() >= momentum_book.BUY_AT_CLOSE
    b, z = [x for x in a if 555 <= x[0] < 930], _last(a)
    o = opening or (b[0][1] if b else None)
    if not o or not z:
        return {"symbol": symbol, "opening_price": o, "status": "no trades yet"}
    if late and not z[2]:
        return {"symbol": symbol, "opening_price": o, "price": z[0], "time": z[1], "status": "will be bought at the close"}
    kind = momentum_book.product(symbol)
    px = (z[0] if late else o) * (1 + charges.slippage_pct(kind) / 100)
    qty = int(money // (px * 1.0015))
    cost = charges.fill_charges(kind, "BUY", px, qty).total if qty else 0.0
    return {"symbol": symbol, "qty": qty, "opening_price": o, "bought": round(px, 2), "price": z[0], "time": z[1], "official_close": z[2],
            "change_pct": round((z[0] / o - 1) * 100, 2), "result": round((z[0] - px) * qty - cost)}


def held(symbol: str, qty: int, before: float, d: date) -> dict:
    """The day's gain of a stock already held. before = yesterday's close."""
    z = _last(_all(symbol, d))
    if not z:
        return {"symbol": symbol, "qty": qty, "status": "no trades yet"}
    return {"symbol": symbol, "qty": qty, "before": before, "price": z[0], "time": z[1], "official_close": z[2],
            "change_pct": round((z[0] / before - 1) * 100, 2), "result": round((z[0] - before) * qty)}


def sold(symbol: str, qty: int, before: float, d: date, opening: float | None) -> dict:
    """A momentum stock sold at the opening price: its gain since yesterday's close, after slippage and selling charges.
    The gold fund and the overnight fund are sold at the close, together with the buys they pay for."""
    a, fund = _all(symbol, d), symbol in momentum_book.funds()
    b, z = [x for x in a if 555 <= x[0] < 930], _last(a)
    o = z and z[0] if fund else opening or (b[0][1] if b else None)
    if not o:
        return {"symbol": symbol, "qty": qty, "status": "no trades yet"}
    if not fund and b and max(x[2] for x in b) <= min(x[3] for x in b) and b[-1][4] / before - 1 <= -momentum_book.AT_LIMIT:
        return held(symbol, qty, before, d) | {"status": "no buyers at the lower limit: still held"}                  # the books cannot sell it either
    kind = momentum_book.product(symbol)
    px = o * (1 - charges.slippage_pct(kind) / 100)
    return {"symbol": symbol, "qty": qty, "before": before, "sold": round(px, 2),
            "result": round((px - before) * qty - charges.fill_charges(kind, "SELL", px, qty).total)} | ({"status": "will be sold at the close"} if fund and not z[2] else {})


def calls(up: list[str], down: list[str], d: date) -> dict:
    """Our UP and DOWN calls: last price against the close of the session before (both days end with the official close)."""
    before, out = previous_trading_day(d), []
    for s, side in [(s, "UP") for s in up] + [(s, "DOWN") for s in down]:
        a, b = _last(_all(s, d)), _last(_all(s, before))
        m = (a[0] / b[0] - 1) * 100 if a and b else None
        if m is None or abs(m) >= 21:                                          # no price, or a split
            out.append({"symbol": s, "call": side, "status": "not counted"})
        else:
            out.append({"symbol": s, "call": side, "move_pct": round(m, 2), "hit": m > 0 if side == "UP" else m < 0, "official_close": a[2]})
    n = [c for c in out if "hit" in c]
    return {"right": sum(c["hit"] for c in n), "of": len(n), "list": out}


def filings(symbols: list[str], d: date) -> list[dict]:
    """What these companies told the exchange since the last close."""
    since = datetime.combine(previous_trading_day(d), time(15, 30))
    got = news.overnight_filings(since, min(datetime.combine(d, time(23, 59)), now().replace(tzinfo=None)))
    return [x for x in got if x["symbol"] in symbols]


def run(shorts: list[str], longs: list[str], d: date | None = None, hold: list[tuple] | None = None, up: list[str] | None = None,
        down: list[str] | None = None, old: list[tuple] | None = None, sell: list[tuple] | None = None, sell_old: list[tuple] | None = None) -> dict:
    hold, old, sell, sell_old = hold or [], old or [], sell or [], sell_old or []
    money = {s: float(m) for s, _, m in (x.partition(":") for x in longs) if m}
    longs = [x.partition(":")[0] for x in longs]
    d = d or now().date()
    out: dict = {"day": d.isoformat(), "time": now().strftime("%H:%M"), "trading_day": is_trading_day(d)}
    if not out["trading_day"]:
        return out
    out["filings"] = filings(shorts + longs + [h[0] for h in hold + old + sell + sell_old], d)
    today = d == now().date()
    if today and out["time"] < "09:08":
        return out | {"note": "the market has not opened"}
    pre = {s: q["iep"] for s, q in news.preopen("ALL").items() if q.get("iep")} if today else {}
    out["pre_open"] = {s: pre.get(s) for s in shorts + longs} if pre else "not available, first trade used"
    fo = set(news.preopen("FO"))
    left, trades, how = CAPITAL * (1 - CASH_KEPT), [], []
    for s in shorts:
        how.append((s, d, pre.get(s), min(CAPITAL / day_brain.NAMES, left), s in fo, _bars(s, d)))
        t = short(*how[-1])
        left -= t.get("qty", 0) * t.get("sold", 0)
        trades.append(t)
    leave = day_brain.keep_profit(d.isoformat(), [{"sold": t.get("sold"), "qty": t.get("qty"), "net": t.get("net"), "bars": h[5] if t.get("sold") else [],
                                                   "out": None if not t.get("sold") or t["status"] == "open" else int(t["time"][:2]) * 60 + int(t["time"][3:])} for t, h in zip(trades, how)])
    if leave:                                                  # what waiting until 15:00 would have brought stands beside it
        out["stay"] = {"net": round(sum(t["net"] for t in trades), 2), "at": _clock(leave)}
        trades = [short(*h, leave) for h in how]
    out["day_trades"], out["day_trades_net"] = trades, round(sum(t.get("net", 0) for t in trades), 2)
    out["swing"] = [swing(s, d, pre.get(s), money.get(s, SWING_EACH)) for s in longs]
    out["swing_result"] = sum(t.get("result", 0) for t in out["swing"])
    out["held"] = [held(s, q, p, d) for s, q, p in hold]
    out["held_result"] = sum(t.get("result", 0) for t in out["held"])
    out["sold"] = [sold(s, q, p, d, pre.get(s)) for s, q, p in sell]
    out["sold_result"] = sum(t.get("result", 0) for t in out["sold"])
    swings = out["swing_result"] + out["held_result"] + out["sold_result"]
    out["on_1_lakh"] = round((out["day_trades_net"] / CAPITAL + swings / momentum_book.cfg()["capital"]) / 2 * 100_000)
    out["old_swing"] = [held(s, q, p, d) for s, q, p in old] + [sold(s, q, p, d, pre.get(s)) for s, q, p in sell_old]
    out["old_swing_result"] = sum(t.get("result", 0) for t in out["old_swing"])
    if up or down:
        out["calls"] = calls(up or [], down or [], d)
    try:
        n = _all("NIFTY 50", d)
        out["nifty_from_open_pct"] = round((_last(n)[0] / next(b[1] for b in n if b[0] >= 555) - 1) * 100, 2)
    except Exception:  # noqa: BLE001
        out["nifty_from_open_pct"] = None
    return out
