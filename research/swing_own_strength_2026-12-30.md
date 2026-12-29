# Swing trades: buy strength of its own, with two brakes (30 December 2026)

**From the evening of 30 December the main swing book buys stocks that rose beyond what the whole market explains, and holds less when markets get wild or weak.** In a
20-year test after all charges: 21.6% a year instead of 15.2%, worst fall 45% instead of 77%. A test of the past, not a promise.

The question was: why do swing trades lose money, and what can be done about it?

## Why swing trades lost

**The first swing rules (breakout, dip to the 20-day average, short dip) have no edge.** Tested on 10 years of daily prices with charges:

| | 2016 to 2019 | 2020 to 2026 |
|---|---|---|
| Trades won | 38% | 39% |
| Average result of a trade | -0.27% | +0.10% |
| Money won for each rupee lost | 0.93 | 1.03 |

They are switched off.

**The rule that came after them (the 20 biggest risers of 12 months) works, but it is mostly a bet on the market.** After a good year for the market the biggest risers are
stocks that move more than the market. When it turns they fall hardest: 75% in the crash of 2008, and a loss in 6 of the last 20 years.

## The new rule

1. Take the 200 most traded stocks and a year of their daily moves.
2. Split each stock's moves into its usual share of the market's move (market: the average of these 200) and the rest.
3. Score = the average of the rest, divided by how much the rest jumps around. The 20 best are held, with equal money.
4. Brake 1: money in stocks = 25% divided by how much these 20 together swing in a year (measured over the last 60 sessions), never more than all of it.
5. Brake 2: half of that while Nifty closes below its 200-day average.
6. The brakes are looked at every 5 sessions, and money is moved only when the share changes by 20 points or more. A stock that stays is only traded when it is more than
   a quarter away from its equal part. This avoids many small orders.

Unchanged: two halves 10 sessions apart, a new list every 21 sessions, a 25% stop-loss, sold at the open, bought at the close. Known in the literature as residual momentum
(Blitz, Huij and Martens, 2011). The live book (`tradelab/momentum_book.py`) takes the score and the brakes from `tradelab/own_strength.py`, so what was tested is traded.

## The exam

The idea was one of 14 improvements tried on 2016 to 2026. One good idea among 14 can be luck. So NSE's daily files of 2006 to 2015 were loaded (2,325 sessions, 15,745
company notices for splits and bonuses). Nobody had looked at these years, and the marks to pass were written down first.

| After charges | 2007 to June 2016, **never seen** | July 2016 to 2026 | All 20 years | Nifty 50, all |
|---|---|---|---|---|
| Old rule, a year | 5.6% | 24.5% | 15.2% | 9.7% |
| **New rule, a year** | **17.8%** | **25.1%** | **21.6%** | |
| Old rule, worst fall | -77% | -45% | -77% | -60% |
| **New rule, worst fall** | **-45%** | **-29%** | **-45%** | |
| Result per risk (Sharpe), old and new | 0.34, **1.06** | 1.05, **1.39** | 0.69, **1.24** | |
| One-year periods in profit, old and new | 59%, **75%** | 71%, **78%** | 65%, **76%** | |
| Gain that the old rule does not explain | 12.7 points a year (t = 5.0) | 7.7 (t = 3.3) | 10.5 (t = 6.1) | |

| Year | Old | New | Nifty | | Year | Old | New | Nifty |
|---|---|---|---|---|---|---|---|---|
| 2007 | 130 | 99 | 53 | | 2017 | 80 | 77 | 29 |
| 2008 | -74 | -40 | -52 | | 2018 | -21 | -7 | 3 |
| 2009 | 66 | 63 | 76 | | 2019 | 9 | -2 | 12 |
| 2010 | 6 | 19 | 19 | | 2020 | 40 | 37 | 15 |
| 2011 | -21 | -14 | -24 | | 2021 | 61 | 89 | 24 |
| 2012 | 45 | 27 | 26 | | 2022 | 0 | -2 | 4 |
| 2013 | -9 | 2 | 7 | | 2023 | 73 | 63 | 20 |
| 2014 | 78 | 80 | 32 | | 2024 | 32 | 34 | 9 |
| 2015 | 1 | 4 | -5 | | 2025 | -1 | -1 | 11 |
| 2016 | -20 | -7 | 3 | | 2026 | 31 | 17 | -3 |

| When the market fell | Old | New | Nifty |
|---|---|---|---|
| Crash of 2008 | -75% | -42% | -60% |
| Slow fall of 2011 | -31% | -23% | -27% |
| 2015 and 2016 | -24% | -13% | -23% |
| Covid, 2020 | -30% | -14% | -38% |
| 2024 and 2025 | -28% | -20% | -16% |

Risk and reward of the single trades, all 20 years, after charges:

| | Old | New |
|---|---|---|
| Trades won | 50% | 49% |
| Average win | +26.0% | +28.8% |
| Average loss | -14.3% | -12.3% |
| Win per rupee risked | 1.82 | **2.33** |
| Money won for each rupee lost | 1.80 | **2.25** |
| Stopped at -25% | 13 of 100 | 11 of 100 |
| Held, the middle one | 42 sessions | 42 sessions |

## Is it only this one setting?

No. Each line changes one thing. Per year and worst fall over all 20 years (old rule: 15.2%, -77%):

| Changed | A year | Worst fall | | Changed | A year | Worst fall |
|---|---|---|---|---|---|---|
| **As chosen** | **21.6%** | **-45%** | | Swing target 20% | 19.8% | -37% |
| No stop-loss | 21.7% | -45% | | Swing target 30% | 22.3% | -51% |
| Stop-loss 15% | 20.5% | -40% | | No stocks at all when weak | 17.6% | -34% |
| 10 stocks | 23.3% | -43% | | Only the brake for a weak market | 21.2% | -65% |
| 30 stocks | 20.2% | -45% | | Only the brake for wild stocks | 22.4% | -58% |
| Of the 150 most traded | 19.3% | -44% | | No brakes | 21.2% | -78% |
| Of the 300 most traded | 24.0% | -47% | | New list every 10 sessions | 21.5% | -45% |
| Last month left out | 19.6% | -44% | | New list every 42 sessions | 20.8% | -44% |
| Charges twice as high | 19.5% | -45% | | Brakes looked at every day | 21.0% | -43% |

The score brings the money, the brakes keep it. Settings that look a little better here (10 stocks, 300 stocks) were not taken: they were seen only after the exam.

**The hardest version:** every stock that stopped trading loses half of its money, charges and slippage twice as high. New rule 18.0% a year, old rule 11.6%, falls 46% and 79%.

## Mistakes found in our own calculation

- **Real crashes counted as zero.** The test and the live book treated every unexplained one-day move over 40% as a split. That hid 30 real crashes (Satyam 2009, Yes Bank
  2020, DHFL 2018). Now a fall counts when the stock opened near its old price and its shares changed hands far below it on average.
- **Demergers and rights issues counted as losses.** A stock cannot open more than 20% lower by itself (NSE's price bands). Tata Motors in October 2025 and Vedanta in April 2026
  opened 40 and 63% lower because holders got shares of a new company. The live book would have sold them with its stop-loss. Such a day now counts as zero.
- **Splits missed or read wrongly.** NSE words its notices in many ways ("Fv Splt Frm Rs 10 To Rs 2", "Bonus1:1"). Of 42,033 notices 58 were missed and 30 read wrongly.
  Two notices on one day (Bosch, 23 December 2026: bonus and split) counted only once; now both count (right in 30 of 30 past cases).
- All of this is in the numbers above. It changed them by less than half a point a year.
- **Renamed companies.** A held stock with a new symbol looked like a stock without a price. It now stays in the book under its new name. And a renamed company
  counted as a new one, so it could not be chosen for a year (HEG is HEGAM since September 2026, LTIMindtree is LTM since February). Old and new names are now
  joined by their ISIN. In the 20-year test (446 name changes from NSE's list) that brings 0.5 points a year, +0.2 until June 2016 and +0.8 after. The numbers above are
  without this repair: with it the new rule makes 22.2% a year and the old one 16.0%.

The live program was replayed evening by evening on eight half-years between 2017 and 2026: no money errors, and its daily results follow the test closely (correlation 0.97 to 1.00).

## What did not help swing

Tested in the same night, each on both periods (all lines in `ideas_log.md`): insider buying and selling, pledged shares, company results and margins, the reaction to
results, holding times from 5 to 63 sessions, tighter stops, selling losers in parts, a limit per industry, an early dip as a warning, a learning brain for swing.

## Beside the day trades

Half the money in each, per ₹1 lakh: 13 to 14 of 20 days in profit, 95% of the months in 2022 to 2026 (92% with the old rule), worst month -2.6% instead of -4.1%.

## Limits

- **A fall of 30 to 45% can happen again.** 7 of 20 years ended with a loss: six of them of 1 to 14%, 2008 with 40%.
- It is slow: a stock stays about two months, and half of the trades lose. The money comes from winners that are twice as big as the losers.
- The past test cannot know new taxes, new rules or how many others trade the same idea. Income tax is not included.
- It gives less than the old rule in strong rebounds and in some good years (2007, 2012, 2026).
- Paper money until the 6-month test is over.
