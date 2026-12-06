---
name: market-brief
description: Pre-open or post-close market brief for NSE using stockmcp (indices, India VIX, breadth, sector moves, top movers) plus today's paper-trading predictions. Use when the owner asks what the market did or what is planned today.
---

# Market brief

1. With the stockmcp connector: `get_index_snapshot` (Nifty 50, Nifty Bank, India VIX, sectors), `get_market_breadth`, `get_top_movers`.
2. Today's predictions: `curl -s http://127.0.0.1:8765/api/predictions` if the dashboard is running, else read the `predictions` table for the next session.
3. Write: market state in 3 lines, sector leaders and laggards, VIX context, then each prediction with setup, entry plan, stop, target and the reasons.
4. Tag every number with its source and date. End with the disclaimer.
