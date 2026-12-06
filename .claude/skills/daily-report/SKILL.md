---
name: daily-report
description: Show and explain today's paper-trading report (predictions, entries, exits, net results after charges, setup scorecard, anything that looked wrong). Use when the owner asks how today went, for the daily report, or during the 2-week watch.
---

# Daily report

1. Run `.venv/bin/python -m tradelab report` (add `--date YYYY-MM-DD` for another day) from the repo root.
2. Summarise in plain words: closed trades and net result after charges, open positions, blocked predictions and why, setups whose status changed, and every line under "Things that looked wrong".
3. For each problem, say whether it is a data issue (missing bars, late Bhavcopy), a rule issue, or a code bug, and propose the fix.
4. End with: "For personal education and research only. Not investment advice. Paper trading only."
