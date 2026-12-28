# Minute-by-minute test: can we really sell at the opening price? (28 December 2026)

The day-trade brain's paper trades sell at NSE's official opening price. NSE keeps 1-minute prices for about 20 sessions, so this is a small test:
19 sessions, 30 November to 24 December 2026, 4 picks a day, brain weights learned from years before 2026, 3% stop watched minute by minute, out at 15:05,
₹1 lakh, after charges.

| Sold at | ₹ a day, 4 picks | Good days | Price against the official open | ₹ a day, picks 5 to 12 (scaled to ₹1 lakh) |
|---|---|---|---|---|
| Official opening price | 585 | 11 of 19 | 0 | 413 |
| 09:16 | 318 | 10 | −0.25% | 254 |
| 09:17 | 392 | 9 | −0.15% | 270 |
| 09:20 | 349 | 12 | −0.22% | 141 |
| 09:30 | 348 | 11 | −0.26% | 120 |

- Shorting all 200 stocks on the same days lost ₹280 a day after charges, so the picks were better than the market's own move.
- About 45% of the profit is gone one minute after the open. The 6-month test allows 0.1% worse prices at 09:16; these days were 0.25% worse, so that
  rule would have failed.
- None of these results is statistically certain (t between 1.2 and 1.9). 19 days cannot prove a profit.

A neural brain cannot be trained on 20 days. From now on the lab saves the 1-minute prices of 200 stocks every evening (`tradelab/minutes.py`)
and tests a minute-by-minute brain after about 250 sessions.

# Swing position size

`max_position_pct` was still 10% from the time the book had ₹10 lakh, so positions in the ₹20 lakh book were ₹2 lakh, not the intended ₹1 lakh. It is
5% from 28 December 2026. This halves the damage of one bad stock; it does not make the swing setups profitable (7-year profit factor about 1.0).
The pass rules of the 6-month test are unchanged. A smaller size makes its 10% fall limit easier to keep, and its profit smaller too.
