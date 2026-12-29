# Swing trades: buy at the close, sell at the open (29 December 2026)

**Strong stocks rise at night and slip a little during the day. So new swing stocks are now bought at the close, not at the open.** It is a small, steady gain: 0.6 to 0.9
points a year in the test.

The question came from the first day of the momentum book. It bought its 20 stocks at the open, and at the close they stood a little lower. Chance, or a habit?

## A habit

What new momentum stocks did between the open and the close of the day after the decision (every session as a possible decision day):

| | 2021 to 2026 | Mid 2016 to 2019 |
|---|---|---|
| Average | **-0.15%** (t = -3.3) | **-0.16%** (t = -2.8) |
| Years in which they fell | 6 of 6 | 4 of 4 |
| Without the days with moves over 5% | -0.23% (t = -7.3) | -0.22% (t = -5.6) |
| Without stocks locked at their upper limit at the close | -0.18% (t = -3.9) | -0.17% (t = -3.1) |
| The night before and the night after | +0.28%, +0.28% | +0.22%, +0.22% |
| All 200 stocks, open to close | -0.07% | -0.22% |

So it is not something special about our picks: money comes in overnight, and the opening price is on average a bad one to buy at. This fits the day trades, which sell at
that same opening price. On minute prices of 126 big stocks (2017 to 2019) the 20 strongest slipped slowly through the day and were cheapest from about 14:30 on.

## What it is worth

The whole book, the same stocks and the same charges on every traded rupee, average of all 21 possible start days (`python -m tradelab.research_buy_time`):

| | 2021 to 2026 | against the open | Mid 2016 to 2019 | against the open |
|---|---|---|---|---|
| Sell and buy at the open (until now) | 26.2% a year | | 14.0% a year | |
| Sell and buy at the close | 26.2% | 0.0 | 13.9% | -0.1 |
| **Sell at the open, buy at the close** | **27.1%** | **+0.85**, 16 of 21 starts, t = 3.2 | **14.6%** | **+0.59**, 15 of 21 starts, t = 2.5 |

Better in each of the 10 calendar years, by 0.2 to 1.1 points. Three ways were compared, so one of them looking this good in both periods by chance is unlikely.
A stock that is sold has the same habit (-0.14% and -0.16% during the day), which is why it goes at the open.

The same comparison with the real book code (`momentum_book`, run evening by evening as in the paper test, each book new at the start of a half-year):

| | Half-years | Main book | Calm book | Problems found |
|---|---|---|---|---|
| 2021 to 2026 | 11 | +0.70 points per half-year, better in 7 | +0.55, better in 7 | 0 |
| 2017 to 2019 | 6 | +0.41, better in 5 | +0.51, better in 5 | 0 |

A new book buys all its stocks at once, so the gain of its first half-year is bigger than later. In 5 of 17 half-years the old way was better, once by 3.4 points: in a
single half-year chance is stronger than this rule.

## The rule since 30 December 2026

- Decided at a session's close, as before. In the next session stocks are sold at the opening price and bought at the closing price (`momentum_book.BUY_AT_CLOSE`).
- Buys made before that day keep their fills at the open.
- A stock that closes at its upper price limit has no sellers, so the order waits for the next day. A stock that stands at its lower limit all day has no buyers: it waits too.
- With real money: since August 2026 NSE fixes the closing price of futures stocks in a closing auction, and an order in that auction gets this price. For other stocks
  the closing price is the average of the last half hour, so buying in that half hour comes close to it.

## Limits

- It is small: on ₹1 lakh in swing stocks about ₹600 to ₹850 a year. It does not turn a bad month into a good one.
- The gain exists only when stocks are swapped, about every 21 sessions.
- The minute prices end in 2020 and cover big stocks only.
