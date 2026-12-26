# Suggested topics for this lab

The tutor in `SKILL.md` is copied unchanged from Jane Street's `agent_skills` repository
(https://github.com/janestreet/agent_skills, commit 45a7e47, MIT licence in `LICENSE.md`).
This file is ours: topics that match what this lab does. Say "teach me <topic>" or "drill me on <topic>".

Where tools are available, the tutor can set practical exercises on the lab's own code and data
(for example "predict what `validation.dsr` returns for these trades", then run it).

| Topic | Where it lives in the lab |
|---|---|
| Is a backtest real or luck? (t-stat, PSR, Deflated Sharpe, PBO, walk-forward, Monte Carlo) | `tradelab/validation.py`, `tradelab/learning.py` |
| Risk and position sizing (1% risk, R multiples, daily-loss stop, Kelly) | `tradelab/risk.py`, `config/settings.toml` |
| Indian trading costs (brokerage, STT, exchange fees, stamp duty, GST, slippage) | `tradelab/charges.py` |
| The five setups and why each might work | `tradelab/setups/swing.py`, `tradelab/setups/intraday.py` |
| Factor investing (momentum, reversal, low volatility, information coefficient) | `tradelab/factors.py`, `tradelab/momentum.py` |
| Core indicators (RSI, MACD, ATR, Supertrend, VWAP, Bollinger Bands) | `tradelab/research_tv.py` |
| Look-ahead bias and realistic fills (next-bar entry, fills only at traded prices) | `tradelab/paper.py`, `tradelab/engine.py` |

Paper trading only: the tutor teaches concepts; it never places orders.
