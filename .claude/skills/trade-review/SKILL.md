---
name: trade-review
description: Review closed paper trades and the setup scorecard to decide what the system should learn — which setups to keep, pause or change. Use weekly, or when the owner asks which setups work.
---

# Trade review

1. Read the scorecard: `.venv/bin/python -c "from tradelab.db import session; from tradelab.learning import setup_stats
with session() as c: print(setup_stats(c).to_string())"`
2. Read recent closed trades from the `trades` table in `data/tradelab.sqlite` (read-only queries).
3. For each setup report: trades, win %, average net R vs gross R (cost drag), t-stat, status. Under 30 trades = still learning: say so, do not judge.
4. Look for patterns: time of day, exit reason mix (stops vs targets vs time), gaps through stops, MAE/MFE (stops too tight or targets too far).
5. Propose concrete rule changes, each with the evidence. Never change code or config without the owner's yes; count every variant tried.
6. End with the disclaimer.
