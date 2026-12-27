"""Common shape for every prediction a setup produces."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Signal:
    symbol: str
    style: str                 # swing | intraday | fno
    setup: str                 # e.g. swing_breakout20
    direction: str             # LONG | SHORT
    product: str               # equity_delivery | equity_intraday | futures | options
    trigger_type: str          # next_open | next_bar_open | market_open
    stop: float
    target: float
    ref_price: float           # price the plan was built on (signal bar close)
    score: float = 0.0
    trigger_price: float | None = None
    reasons: list[str] = field(default_factory=list)
    plan: dict = field(default_factory=dict)   # exit rule: {"exit": "target_stop", "max_days": 20, ...}

    @property
    def risk_per_unit(self) -> float:
        return abs(self.ref_price - self.stop)

    @property
    def reward_risk(self) -> float:
        r = self.risk_per_unit
        return abs(self.target - self.ref_price) / r if r else 0.0
