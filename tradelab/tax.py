"""Estimated Indian tax per closed paper trade - for learning what costs a real account would face.

Rules as of 2026-12-06 (from the reference notes; verify each year):
- Equity delivery held < 12 months: STCG 20% (sales from 23 Jul 2024).
- Equity delivery held >= 12 months: LTCG 12.5% above Rs 1.25 lakh a year (exemption not applied per trade).
- Intraday equity: speculative business income at your slab rate.
- F&O: non-speculative business income at your slab rate.
Plus 4% health and education cess. Losses are shown as 0 tax (set-off rules not modelled).
"""
from __future__ import annotations

from datetime import date

from .config import settings

AS_OF = "2026-12-06"
CESS = 0.04


def rate(product: str, held_days: int) -> tuple[float, str]:
    slab = settings().get("tax", {}).get("slab_rate_pct", 30.0) / 100
    if product == "equity_delivery":
        return (0.125, "LTCG 12.5%") if held_days >= 365 else (0.20, "STCG 20%")
    if product == "equity_intraday":
        return slab, f"speculative business income at slab {slab * 100:.0f}%"
    return slab, f"F&O business income at slab {slab * 100:.0f}%"


def estimate(product: str, net_pnl: float, entry_date: str, exit_date: str) -> dict:
    held = (date.fromisoformat(exit_date[:10]) - date.fromisoformat(entry_date[:10])).days
    r, label = rate(product, held)
    tax = max(net_pnl, 0) * r * (1 + CESS)
    return {"tax_est": round(tax, 2), "tax_rule": label, "after_tax": round(net_pnl - tax, 2), "as_of": AS_OF}
