"""Brokerage and statutory charges for one fill or a round trip.

Rates come from config/settings.toml [charges.*]. Products:
  equity_delivery (CNC), fund_delivery (gold and overnight funds), equity_intraday (MIS), futures, options (on premium).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .config import settings


@dataclass
class Charges:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    stamp: float = 0.0
    gst: float = 0.0
    dp: float = 0.0

    @property
    def total(self) -> float:
        return round(self.brokerage + self.stt + self.exchange + self.sebi + self.stamp + self.gst + self.dp, 2)

    def __add__(self, other: "Charges") -> "Charges":
        return Charges(**{k: round(v + getattr(other, k), 4) for k, v in asdict(self).items()})

    def as_dict(self) -> dict:
        d = {k: round(v, 2) for k, v in asdict(self).items()}
        d["total"] = self.total
        return d


def fill_charges(product: str, side: str, price: float, qty: int) -> Charges:
    """Charges for one executed order. side = BUY or SELL."""
    r = settings()["charges"][product]
    turnover = price * qty
    if r.get("brokerage_flat", 0.0):
        brokerage = r["brokerage_flat"]
    else:
        brokerage = turnover * r["brokerage_pct"] / 100
        if r["brokerage_cap"]:
            brokerage = min(brokerage, r["brokerage_cap"])
    stt = turnover * (r["stt_buy_pct"] if side == "BUY" else r["stt_sell_pct"]) / 100
    exchange = turnover * r["exchange_pct"] / 100
    sebi = turnover * r["sebi_per_crore"] / 1e7
    stamp = turnover * r["stamp_buy_pct"] / 100 if side == "BUY" else 0.0
    gst = (brokerage + exchange + sebi) * r["gst_pct"] / 100
    dp = r["dp_charge_per_sell"] if side == "SELL" else 0.0
    return Charges(brokerage, stt, exchange, sebi, stamp, gst, dp)


def round_trip(product: str, entry: float, exit_: float, qty: int, direction: str = "LONG") -> Charges:
    """Charges for opening and closing a position."""
    if direction == "LONG":
        return fill_charges(product, "BUY", entry, qty) + fill_charges(product, "SELL", exit_, qty)
    return fill_charges(product, "SELL", entry, qty) + fill_charges(product, "BUY", exit_, qty)


def slippage_pct(product: str) -> float:
    """Slippage per side, in percent."""
    s = settings()["slippage"]
    if product == "equity_intraday":
        return s["intraday_round_trip_pct"] / 2
    if product == "equity_delivery":
        return s["delivery_per_side_pct"]
    if product == "fund_delivery":
        return s["fund_per_side_pct"]
    return s["fo_per_side_pct"]
