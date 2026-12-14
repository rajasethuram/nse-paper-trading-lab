"""Position sizing and the PASS/BLOCK risk gate every paper order must clear.

Defaults (config [account]): 1% risk per trade, 3% daily loss cap, 5 entries a day,
10% max per sector, 5% cash buffer, reward:risk >= 1.5.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from .config import settings
from .setups.base import Signal


@dataclass
class Account:
    capital: float           # starting virtual capital + realised net P&L
    cash_free: float         # capital minus money in open positions
    open_risk: float         # sum of risk in open positions
    today_realised: float    # net P&L of trades closed today
    today_open_risk: float   # risk still open from trades entered today
    entries_today: int                       # swing entries today
    open_symbols: set[str] = field(default_factory=set)
    intraday_entries_today: int = 0
    swing_value: float = 0.0                 # money in open swing positions
    open_value: float = 0.0                  # money in all open positions
    start: float = 0.0                       # the book's starting money
    book: str = "all"
    exposure_ceiling: float = 1.0            # market mood: share of capital allowed in positions (and of entry caps)
    mood: str = ""


def book_start(book: str | None) -> float:
    """Starting money of a book: 'intraday', 'swing', or None = both together."""
    a = settings()["account"]
    if book == "intraday":
        return float(a.get("intraday_capital", a["virtual_capital"]))
    if book == "swing":
        return float(a.get("swing_capital", a["virtual_capital"]))
    return float(a["virtual_capital"])


def acfg(book: str | None = None) -> dict:
    """[account] settings, with [account.intraday_overrides] applied for the intraday book."""
    a = dict(settings()["account"])
    if book == "intraday":
        a.update(a.get("intraday_overrides", {}))
    return a


def _since_sql(book: str | None) -> str:
    """The intraday book can start fresh on a date (intraday_since): older intraday trades stay as history only."""
    since = settings()["account"].get("intraday_since")
    if book == "intraday" and since:
        return f" AND session_date >= '{since}'"
    return ""


def _book_sql(book: str | None) -> str:
    return "" if book is None else (" AND style='intraday'" if book == "intraday" else " AND style!='intraday'")


def account_state(con: sqlite3.Connection, session_date: str, book: str | None = None) -> Account:
    """Account for one book ('intraday' or 'swing'): its own starting money, P&L, open positions and limits."""
    a = settings()["account"]
    w = _book_sql(book)
    realised = con.execute("SELECT COALESCE(SUM(net_pnl),0) FROM trades WHERE status='closed'" + w
                           + _since_sql(book)).fetchone()[0]
    start = book_start(book)
    capital = start + realised
    rows = con.execute("SELECT symbol, qty, entry_price, risk_per_unit, session_date, product FROM trades "
                       "WHERE status='open'" + w).fetchall()
    # cash tied up: full value, except leveraged products use 1/leverage (leverage 1 = full value, no borrowing)
    lev = max(1.0, float(a.get("intraday_leverage", 1.0)))
    used = sum(r["qty"] * r["entry_price"] * (1 / lev if r["product"] in ("equity_intraday", "futures") else 1.0)
               for r in rows)
    today_closed = con.execute(
        "SELECT COALESCE(SUM(net_pnl),0) FROM trades WHERE status='closed' AND substr(exit_time,1,10)=?" + w,
        (session_date,)).fetchone()[0]
    entries = con.execute("SELECT COUNT(*) FROM trades WHERE session_date=? AND style!='intraday'",
                          (session_date,)).fetchone()[0]
    intra = con.execute("SELECT COUNT(*) FROM trades WHERE session_date=? AND style='intraday'",
                        (session_date,)).fetchone()[0]
    return Account(
        capital=capital, cash_free=capital - used,
        open_risk=sum(r["qty"] * r["risk_per_unit"] for r in rows),
        today_realised=today_closed,
        today_open_risk=sum(r["qty"] * r["risk_per_unit"] for r in rows if r["session_date"] == session_date),
        entries_today=entries, open_symbols={r["symbol"] for r in rows}, intraday_entries_today=intra,
        swing_value=sum(r["qty"] * r["entry_price"] for r in rows if r["product"] == "equity_delivery"),
        open_value=sum(r["qty"] * r["entry_price"] for r in rows),
        start=start, book=book or "all", **_mood(con, session_date))


def _mood(con: sqlite3.Connection, session_date: str) -> dict:
    if not settings().get("guards", {}).get("use_regime", True):
        return {}
    try:
        from datetime import date as _d
        from .guards import regime
        m = regime(con, _d.fromisoformat(session_date[:10]))
        return {"exposure_ceiling": float(m.get("ceiling", 1.0)), "mood": m.get("label", "")}
    except Exception:  # noqa: BLE001
        return {}


def size(sig: Signal, entry_price: float, acct: Account, lot: int = 1) -> int:
    """Units (shares, or contracts as a multiple of lot) so the loss at the stop is about risk_per_trade_pct."""
    a = acfg("intraday" if sig.style == "intraday" or getattr(acct, "book", None) == "intraday" else None)
    risk_unit = abs(entry_price - sig.stop)
    if risk_unit <= 0:
        return 0
    max_loss = acct.capital * a["risk_per_trade_pct"] / 100
    qty = math.floor(max_loss / risk_unit)
    cash_cap = acct.cash_free - acct.capital * a["cash_buffer_pct"] / 100
    if sig.product in ("equity_delivery",) and entry_price > 0:
        qty = min(qty, math.floor(max(cash_cap, 0) / entry_price))
    if sig.product == "equity_intraday" and entry_price > 0:
        # no borrowed money by default (intraday_leverage = 1): exposure <= free cash
        lev = max(1.0, float(a.get("intraday_leverage", 1.0)))
        qty = min(qty, math.floor(max(cash_cap, 0) * lev / entry_price))
    if sig.style == "swing" and a.get("max_swing_pct") and entry_price > 0:
        room = acct.capital * a["max_swing_pct"] / 100 - acct.swing_value
        qty = min(qty, math.floor(max(room, 0) / entry_price))
    if acct.exposure_ceiling < 1.0 and entry_price > 0:      # market mood: less money in positions
        room = acct.capital * acct.exposure_ceiling - acct.open_value
        qty = min(qty, math.floor(max(room, 0) / entry_price))
    if a.get("max_position_pct") and entry_price > 0:
        qty = min(qty, math.floor(acct.capital * a["max_position_pct"] / 100 / entry_price))
    atr = (sig.plan or {}).get("atr14")
    if atr and atr > 0 and a.get("volatility_cap_pct"):
        qty = min(qty, math.floor(acct.capital * a["volatility_cap_pct"] / 100 / atr))
    if lot > 1:
        qty = (qty // lot) * lot
    if lot == 1 and qty * entry_price < a.get("min_position_value", 0):
        return 0                              # too small to be worth the charges
    return max(qty, 0)


def sector_room(con, symbol: str, capital: float, book: str | None = None) -> tuple[str | None, float]:
    """(sector, value still allowed in it). Unknown sector -> (None, inf)."""
    from .sectors import sector_of
    cap = acfg(book).get("max_sector_pct", 10.0)
    sec = sector_of(con, symbol)
    if not sec:
        return None, float("inf")
    held = sum(r["qty"] * r["entry_price"] for r in con.execute("SELECT symbol, qty, entry_price FROM trades WHERE status='open'" + _book_sql(book))
               if sector_of(con, r["symbol"], online=False) == sec)
    return sec, max(0.0, capital * cap / 100 - held)


def sector_block(con, symbol: str, value: float, capital: float) -> str | None:
    """Block if this position would push one sector above max_sector_pct of capital. Sector from Moneycontrol
    (cached 30 days); unknown sector = no block (logged by the caller)."""
    from .sectors import sector_of
    cap = settings()["account"].get("max_sector_pct", 10.0)
    sec = sector_of(con, symbol)
    if not sec:
        return None
    held = 0.0
    for r in con.execute("SELECT symbol, qty, entry_price FROM trades WHERE status='open'"):
        if sector_of(con, r["symbol"], online=False) == sec:
            held += r["qty"] * r["entry_price"]
    if (held + value) / capital * 100 > cap + 1e-9:
        return f"sector {sec} would be {(held + value) / capital * 100:.1f}% of capital (max {cap:.0f}%)"
    return None


def gate(sig: Signal, entry_price: float, qty: int, acct: Account, when: datetime,
         upper_circuit: float | None = None, series: str = "EQ") -> list[str]:
    """Return a list of BLOCK reasons; an empty list means PASS."""
    a = acfg("intraday" if sig.style == "intraday" else None)
    blocks: list[str] = []
    if qty <= 0:
        blocks.append("size is zero (no free cash, swing budget full, or under the minimum trade size)")
    if sig.direction == "LONG" and sig.stop >= entry_price:
        blocks.append("stop is not below entry")
    if sig.direction == "LONG" and sig.target <= entry_price:
        blocks.append("target is not above entry")
    if sig.direction == "SHORT" and sig.stop <= entry_price:
        blocks.append("stop is not above entry (short)")
    if sig.direction == "SHORT" and sig.target >= entry_price:
        blocks.append("target is not below entry (short)")
    rr = abs(sig.target - entry_price) / abs(entry_price - sig.stop) if entry_price != sig.stop else 0
    min_rr = a["min_reward_risk"] if sig.style != "swing" or sig.plan.get("exit") != "mean_reversion" else 1.0
    if rr < min_rr - 1e-9:
        blocks.append(f"reward:risk {rr:.2f} below {min_rr}")
    loss_cap = acct.capital * a["daily_loss_cap_pct"] / 100
    if -acct.today_realised + acct.today_open_risk + qty * abs(entry_price - sig.stop) > loss_cap + 1e-6:
        blocks.append(f"daily loss cap: realised loss + open risk today would exceed {loss_cap:,.0f}")
    dd = a.get("max_drawdown_pct")
    if dd and acct.capital < (acct.start or a["virtual_capital"]) * (1 - dd / 100):
        blocks.append(f"drawdown brake: equity {acct.capital:,.0f} is more than {dd:.0f}% below start - "
                      "review the post-mortems before trading again")
    k = acct.exposure_ceiling
    mood = f" (market mood: {acct.mood})" if k < 1.0 else ""
    if sig.style == "intraday":
        cap = max(1, math.floor(a.get("max_intraday_entries_per_day", a["max_entries_per_day"]) * k))
        if acct.intraday_entries_today >= cap:
            blocks.append(f"max {cap} intraday entries a day reached{mood}")
    else:
        cap = max(1, math.floor(a["max_entries_per_day"] * k))
        if acct.entries_today >= cap:
            blocks.append(f"max {cap} swing entries a day reached{mood}")
    if sig.symbol in acct.open_symbols:
        blocks.append("already holding this symbol")
    if sig.product == "equity_intraday" and series in ("BE", "BZ"):
        blocks.append(f"series {series} is trade-to-trade: no intraday")
    if upper_circuit and entry_price >= upper_circuit * 0.99:
        blocks.append("within 1% of upper circuit")
    return blocks
