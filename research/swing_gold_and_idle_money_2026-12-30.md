# Swing trades: a quarter in gold, and no money lies idle (30 December 2026)

**From the evening of 30 December a quarter of the main swing book is always in a gold fund, and money that is not in stocks waits in an overnight fund.** In the
20-year test after charges: worst fall 31% instead of 44%, 79 of 100 half-years in profit instead of 69, 21.8% a year instead of 22.5%. Gold is an insurance, not extra
profit. A test of the past, not a promise.

The question was: is there a better way to do the swing trades? Two answers came out, one no and one yes.

## No: shorter swings of 1 to 3 weeks

Ten ways to choose the stocks, each with a new list every 5, 10 and 15 trading days, 31 versions in all. Same book, brakes, stop-loss and charges as the rule of
30 December (new list every 21 days, a stock stays about two months). Points a year more or less than that rule:

| How the 20 stocks are chosen | 2007 to June 2016 | July 2016 to 2026 |
|---|---|---|
| Strength of its own, new list every 5 / 10 / 15 days | -1.3 / -0.3 / +0.5 | -1.8 / -0.6 / 0.0 |
| Strong, and a dip helps a little | +2.0 / +1.5 / +1.3 | -4.0 / -2.9 / -3.1 |
| Dip of a week in the 60 strongest | +0.4 / -0.2 / -0.3 | -18.1 / -14.3 / -12.8 |
| Dip of two weeks in the 60 strongest | -1.1 / -1.7 / -1.3 | -17.2 / -14.9 / -13.8 |
| Rise of a week in the 60 strongest | -20.8 / -12.2 / -9.4 | -15.6 / -11.0 / -10.1 |
| At its own 60-day high (breakout) | -13.6 / -8.0 / -4.8 | -12.0 / -8.5 / -7.6 |
| Strong over 3 months | -7.6 / -5.4 / -4.4 | -11.3 / -10.4 / -8.8 |
| Strong over 1 month | -16.9 / -13.1 / -10.1 | -18.8 / -18.0 / -16.4 |
| Fell most this week | -15.5 / -13.1 / -12.6 | -27.3 / -24.3 / -20.8 |
| Rose most this week | -27.1 / -18.9 / -13.9 | -26.5 / -20.9 / -18.2 |

The shorter the trade, the more goes to charges, and what a stock did this week says little about next week. Two months is where the money was.

## Yes: gold, and interest on unused money

The brakes of the swing rule often leave money unused, and a new half waits 10 days for its first list. That money earned nothing. And in a crash all 20 stocks fall
together, whatever the rule. Gold moves on its own: its daily moves have no link with those of the book (correlation 0.0).

The real test program (`own_strength.book`) with all 21 possible start days, April 2007 to 28 December 2026, after charges:

| | A year | Worst fall | Result per risk (Sharpe) | Half-years in profit | Worst half-year | Losing years |
|---|---|---|---|---|---|---|
| Stocks only, unused money earns nothing | 22.5% | -44% | 1.29 | 69% | -33% | 7 of 20 |
| Unused money in an overnight fund | 23.7% | -42% | 1.35 | | | 6 of 20 |
| the same with 15% gold | 22.7% | -35% | 1.47 | 75% | -25% | 4 of 20 |
| **the same with 25% gold** | **21.8%** | **-31%** | **1.55** | **79%** | **-20%** | **4 of 20** |
| the same with 35% gold | 21.0% | -26% | 1.59 | 80% | -16% | 2 of 20 |

- **Overnight fund:** a little more in 20 of 20 years (t = 48.7). It is assumed to earn 5.5% a year, about what such funds paid over these years. The real one (LIQUIDCASE)
  earned 5.2% a year over the last 308 trading days.
- **Gold:** the book with a quarter in gold earns 4.3 points a year that the stocks alone do not explain (t = 4.6, and 3.3 and 3.1 in the two halves of the time).
  The worst fall was smaller in 19 of 20 years. But the gain was bigger in only 8 of 20: gold helps in bad years and costs in good ones.

| When the market fell | Stocks only | With both funds | Gold | Nifty |
|---|---|---|---|---|
| Crash of 2008 | -44% | -30% | -18% | -60% |
| Slow fall of 2011 | -26% | -20% | -9% | -27% |
| 2015 and 2016 | -16% | -10% | -11% | -23% |
| Covid, 2020 | -19% | -16% | -11% | -38% |
| 2024 and 2025 | -21% | -13% | -8% | -16% |

| Year | Stocks | Both funds | Gold | | Year | Stocks | Both funds | Gold |
|---|---|---|---|---|---|---|---|---|
| 2007 (from April) | 106 | 79 | 12 | | 2017 | 74 | 54 | 2 |
| 2008 | -40 | -25 | 24 | | 2018 | -8 | -4 | 7 |
| 2009 | 64 | 56 | 25 | | 2019 | -1 | 6 | 23 |
| 2010 | 20 | 21 | 22 | | 2020 | 39 | 39 | 27 |
| 2011 | -15 | -3 | 30 | | 2021 | 98 | 67 | -5 |
| 2012 | 29 | 25 | 11 | | 2022 | 0 | 3 | 13 |
| 2013 | 5 | 3 | -6 | | 2023 | 59 | 48 | 15 |
| 2014 | 79 | 54 | -9 | | 2024 | 32 | 29 | 19 |
| 2015 | 5 | 4 | -8 | | 2025 | -2 | 16 | 72 |
| 2016 | -6 | 0 | 13 | | 2026 | 17 | 14 | -7 |

## What if gold stands still from now on?

Gold rose 13% a year in these 20 years. That will not simply go on. The same test with a gold fund that moves the same way but earns less:

| Gold earns | A year | Worst fall |
|---|---|---|
| 13% (as it was) | 21.8% | -31% |
| 5% | 19.4% | -32% |
| nothing | 17.9% | -33% |
| No gold, the same quarter in the overnight fund | 19.3% | -33% |

So most of the smaller fall comes from having only three quarters in stocks. Gold pays for that insurance as long as it earns more than an overnight fund. A quarter was
taken because it stands in the middle of what was tried; 15% and 35% work in the same way.

## How it works in the book

- Gold fund: GOLDBEES. A quarter of the money of each half from the first evening on. Put back to a quarter only with a new list, and only when it is 5 points or more away.
- Overnight fund: LIQUIDCASE. Each evening everything that is not needed the next day goes in, and what new stocks need comes out. Half a percent stays cash.
- Both are bought and sold at the close: their first trade of the day is often a stray price (up to 18% off for the gold fund in 2022).
- No securities transaction tax on such funds, a charge of ₹15.93 for each sale like for a stock, and 0.02% for the price gap. Both trade for hundreds of crores a day.
- With real money the sale of the overnight fund and the buys happen on the same day. Brokers allow that: all of the money from sold holdings may be used at once.
- A split of a fund is not in NSE's list of splits (gold, 19 December 2019: one unit became 100). The book recognises it by the price and carries on without a loss.

The real program, evening by evening, against the test program (one-year stretches, result and worst fall):

| From | Real, stocks only | Real, both funds | Test, stocks only | Test, both funds |
|---|---|---|---|---|
| January 2017 | +71.7%, -7.2% | +51.5%, -5.1% | +73.8%, -7.4% | +52.8%, -5.3% |
| September 2018 | -19.7%, -21.7% | -10.2%, -12.9% | -19.7%, -21.7% | -9.9%, -12.7% |
| June 2021 | +27.4%, -17.5% | +20.5%, -12.0% | +29.4%, -17.2% | +23.2%, -11.4% |
| March 2024 | +14.0%, -19.2% | +19.3%, -11.8% | +10.8%, -20.0% | +16.3%, -12.3% |

## Beside the day trades

Half the money in each, 2022 to 2026: about the same gain (₹261 instead of ₹260 a day on ₹1 lakh) and the same 13 of 20 days in profit, but 97% of the months in profit instead of
95%, and the worst month -1.7% instead of -3.4%.

## Limits

- **A fall of 20 to 30% can still happen**, and gold and stocks can fall together for weeks.
- In a year in which stocks rise strongly this book earns less than before.
- The calm trial book stays without both funds, so that the two can be compared.
- With little real money 20 stocks and 2 funds are too many orders: ₹15.93 for each sale. This has to be made smaller before real money is used.
- Paper money until the 6-month test is over.
