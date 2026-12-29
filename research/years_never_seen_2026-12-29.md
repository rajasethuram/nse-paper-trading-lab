# Years the brain had never seen, and a second learner (29 December 2026)

Two questions:

1. Does the day-trade brain also work in years that no rule and no weight was ever chosen on?
2. Does it get better when it may learn from those years too?

Answer: yes and yes. On 2016 to 2019 the brain of this morning made ₹545 a day on ₹1 lakh, with every year in profit. With those years to
learn from, a second learner (decision trees) now adds something real, so both learners decide together from tomorrow on. This is a test on
past data at the exact opening price, not a promise.

## Data

NSE's archive goes back further than the lab had used. Loaded into a database of its own: June 2015 to December 2019, 1,131 sessions of all
stocks, futures and options, indices, 269 splits and bonuses, and 295,623 company announcements (from December 2015). NSE's delivery files of those
years could not be downloaded, so the brain sees delivery as unknown there. `python -m tradelab brain-train` loads these years by itself if they are missing.

## 1. The brain of this morning on 2016 to 2019

Weights learned from 2020 to 2026 only. 4 shorts a day at the opening price, 3% stop, all charges, ₹1 lakh.

| | 2016 | 2017 | 2018 | 2019 | All |
|---|---|---|---|---|---|
| Average net ₹ a day | 449 | 522 | 655 | 556 | **545** |
| Prices only (the brain of 27 December) | 514 | 329 | 565 | 488 | 474 |

61% of the days and 46 of the 48 months ended in profit. Worst day -4,024, worst fall -14,072 (October and November 2019). If the opening price is
0.1% worse it is ₹445, at 0.2% worse ₹345.

## 2. Learning from those years too

Test years 2022 to 2026, always learned from earlier years only.

| | ₹ a day | 2022, 2023, 2024, 2025, 2026 | Against this morning's brain |
|---|---|---|---|
| This morning's brain: weights, learned from 2020 on | 376 | 375, 324, 430, 402, 349 | |
| The same, learned from June 2015 on | 405 | 462, 335, 450, 415, 359 | +28 a day, better in 5 of 5 years, t = 1.1 |
| Only learned from 2015 to 2019 | 340 | 354, 264, 384, 294, 403 | -37 |

The whole ranking of the 200 stocks fits better in every year (t = 3.3). The last row says how steady the signals are: what was learned seven to eleven
years earlier still works.

## 3. A second learner: decision trees

Weights add up single signals. Trees also see combinations ("rose much AND no news AND many new calls"). Yesterday trees and neural nets were tested
on prices only and dropped. Now there are 80 more facts and four and a half more years. The settings were written down before the first run and not changed:
150 small trees, at least 1,500 stock days in every leaf, 15% of the inputs at each split.

The bar, fixed days ago: at least ₹50 a day better, better in at least 4 of 5 years, t of 2 or more.

| 2022 to 2026 | ₹ a day | 2022, 2023, 2024, 2025, 2026 | Against this morning's brain |
|---|---|---|---|
| Trees alone, start 1 | 482 | 652, 408, 584, 335, 428 | +105, 4 of 5, t = 2.7 |
| Trees alone, start 2 | 461 | 576, 429, 540, 358, 398 | +84, 4 of 5, t = 2.2 |
| Half weights, half trees, start 1 | 465 | 577, 383, 599, 376, 390 | +89, 4 of 5, t = 2.6 |
| Half weights, half trees, start 2 | 488 | 591, 402, 616, 396, 435 | +112, 4 of 5, t = 3.4 |
| **Half weights, half trees, both starts averaged** | **496** | 557, 420, 647, 408, 449 | **+120, 5 of 5, t = 3.6** |

And the other way round, learned from 2020 to 2026 and tested on the never-seen years 2016 to 2019:

| 2016 to 2019 | ₹ a day | 2016, 2017, 2018, 2019 | Against this morning's brain |
|---|---|---|---|
| Trees alone | 655 | 591, 669, 742, 615 | +109, 4 of 4, t = 2.5 |
| Half and half | 627 | 536, 661, 651, 661 | +82, 3 of 4, t = 2.4 |
| **Half and half, three starts averaged** | **636** | 538, 710, 614, 681 | **+91, 3 of 4, t = 2.6** |

So two periods that have nothing in common say the same.

### The official training

`python -m tradelab brain-train` averages three random starts and writes the weights and trees that the live day uses. It was run twice and gave exactly the same
weights and trees. 2022 to 2026, always learned from earlier years only:

| | ₹ a day | 2022, 2023, 2024, 2025, 2026 | Against this morning's brain under the same rule |
|---|---|---|---|
| All stocks | 456 | 533, 396, 581, 377, 395 | +80, 4 of 5, t = 2.4 |
| **Only stocks that brokers accept (section 6), as traded from 30 December** | **438** | 554, 398, 584, 319, 334 | **+94, 4 of 5, t = 2.9** |
| Weights alone | 369 | 460, 334, 454, 345, 249 | +24, 3 of 5, t = 1.0 |
| Trees alone | 421 | 599, 375, 538, 249, 344 | +77, 4 of 5, t = 2.1 |

The bar is passed. But 456 is less than the 496 of the first experiment: part of that was luck of the random starts. The official numbers count. `research/day_brain.json`
says 441.5 because it holds one more day and one more stock.

### Attempts to break it

| Check | Result |
|---|---|
| Learned from results shuffled within each day (must lose) | -72 a day |
| Opening price 0.1% worse / 0.2% worse (official) | 339 / 239 |
| Other random starts | all better than this morning's brain |
| Without the 5 best days of every year (official) | 325 |
| Without the 10 best stocks | 352. 449 different stocks were sold short in 4,890 trades; 66% of them made money |
| Quarters in profit | 20 of 20, the lowest 121 a day |
| Since NSE changed the opening session (7 September 2026, 74 days) | 431 a day, 55% of the days won |
| Is there room for our order? | half of the picked stocks trade more than ₹330 crore a day, 99 of 100 more than ₹25 crore. The most traded quarter earned the most (0.51% a trade, the least traded 0.36%) |
| Deepest fall | 2022 to 2026: -11,214. 2016 to 2019: -16,409 (this morning's brain -14,072, trees alone -30,983) |

The deep fall was October and November 2019: a few nearly bankrupt stocks (RELINFRA, RELCAPITAL) jumped to their upper limit day after day, and the brain
sold them again and again. A pause after a stop-loss was tested as a cure. It would have halved that one fall, but in 2022 to 2026 every length of pause (1 to 20 days)
made less, because the next sale of such a stock is usually a good one. Not used. The rule "at most 2 of 4 without futures" stays.

"Strong day" and "weak day": 513 against 335 a day in 2022 to 2026 and 687 against 559 in 2016 to 2019, where the difference could be chance (t = 1.1). A hint, not a rule.

## 4. The swing rule on 2016 to 2019: an honest warning

12-month momentum, top 20 of the 200 most traded, all charges, middle of the starting days:

| | 2021 to 2026 | Mid 2016 to 2019 |
|---|---|---|
| Momentum (our swing book) | 26% a year, worst fall -33% | **11% a year, worst fall -26%** |
| Nifty 50 | 9 to 12% a year | 12% a year, worst fall -11% |
| The other 7 published rules | 7 to 22% a year | 3 to 12% a year |

In those years momentum only matched Nifty and fell deeper. None of the eight rules was clearly better, so the book stays as it is, but nobody should
count on 26% a year. 10 to 20% is the fair expectation.

## 5. What one minute costs

Minute prices of 126 big stocks, 4 shorts a day, out at 15:00. 2017 to 2019: 735 days. 2020: the whole year.

| Sold at | 2017 to 2019, ₹ a day | Share kept | 2020, ₹ a day |
|---|---|---|---|
| The opening price | 352 | 100% | 423 |
| 1 minute later | 202 | 57% | 273 |
| 2 minutes later | 178 | 51% | 293 |
| 5 minutes later | 174 | 49% | 278 |
| 15 minutes later | 117 | 33% | 175 |
| 30 minutes later | 52 | 15% | 224 |
| 1 hour later | 29 | 8% | 139 |

So with real money the sell order has to be in before the open: a market order between 9:00 and 9:05. Holding until 15:00 or later was best again.

## 6. Only trades that a broker accepts

Brokers refuse same-day (MIS) orders, and with them short sales, in stocks on NSE's watch lists (GSM, ASM, ESM), with a narrow price limit, or in delivery-only
stocks ([Zerodha: MIS not allowed](https://support.zerodha.com/category/trading-and-markets/trading-faqs/general/articles/mis-not-allowed-on-certain-scrips),
[Zerodha: ASM](https://support.zerodha.com/category/trading-and-markets/trading-faqs/articles/what-is-asm)). NSE publishes both lists every evening. Its archive
has the price limits since 2020 and the watch lists since January 2024. The official brain on 735 days from 2024 to 2026:

| | ₹ a day | 2024, 2025, 2026 | Days won |
|---|---|---|---|
| All stocks | 451 | 581, 377, 395 | 57% |
| **Only what brokers accept** | **413** | 584, 319, 334 | 56% |
| Only stocks with futures and options | 336 | 472, 261, 274 | 54% |

12% of the trades were in stocks on a watch list. They made 0.75% each, the others 0.41%: the most hyped stocks fall the most, and they are the ones that
brokers block. From 30 December on the brain leaves them out (`day_facts.refused`). A paper profit that nobody could earn is worth nothing.

## 7. Day trades and swing together: 13 of 20 days in profit

Half the money in the day trades (official scores; in 2022 to 2026 only what brokers accept), half in the momentum book, all charges, profit or loss counted every day:

| | 2022 to 2026 | Mid 2016 to 2019 |
|---|---|---|
| Day trades alone: days in profit | 57% (11.4 of 20) | 63% (12.6 of 20) |
| Swing alone | 58% (11.5 of 20) | 54% (10.8 of 20) |
| **Half and half** | **66% (13.2 of 20)** | **68% (13.5 of 20)** |
| Half and half: weeks in profit, calendar months in profit | 80%, 92% | 83%, 91% |
| Average a day on ₹1 lakh, worst fall | ₹268, -5.7% | ₹345, -8.9% |
| The same if the opening price is 0.1% worse | 63% (12.7 of 20), ₹218 | 66% (13.2 of 20), ₹295 |

Why it works: the two move against each other (correlation -0.53 and -0.48). When Nifty rises, only 48% of the day-trade days win but 76% of the swing days. When it
falls it is 67% against 37%. The swing book turned 47% of the losing day-trade days into a profit day (35% in the old years) and spoiled 20% (13%) of the winning ones.

Not luck of the split: with 40% to 70% in day trades it is 12.6 to 13.2 days of 20 in the new years and 13.3 to 13.5 in the old ones. A Nifty fund in place of the momentum
stocks gives 12.2 and 13.2 days. Any 20 days in a row: 13 good days in the middle (14 in the old years), 8 (6) in the worst stretch, 20 (19) in the best. So a
stretch of 20 days with only 8 good ones is normal and no reason to change anything.

### A real ₹1 lakh, with small orders

₹50,000 in 4 day trades of ₹12,500 and ₹50,000 in 20 swing stocks of ₹2,500, whole shares only, ₹15.93 for every delivery sale, before income tax:

| | 2022 to 2026 | Mid 2016 to 2019 |
|---|---|---|
| Average a day, days in profit | ₹248, 12.8 of 20 | ₹329, 13.7 of 20 |
| Average a month, middle month | ₹5,071, ₹4,832 | ₹6,664, ₹7,294 |
| Months with at least ₹1,000 | 86% | 85% |
| Worst month, worst fall | -₹3,270, -₹6,493 | -₹2,231, -₹8,597 |
| If the opening price is 0.1% worse: a month | ₹4,133 | ₹5,681 |

Nearly all of it comes from the day trades (₹203 of the ₹248). The swing half earned ₹45 a day; its real job is to cover the losing days.

## 8. Should we stop for the day at a small profit?

A daily target of ₹200 to ₹500 sounds safe. Minute prices of 126 big stocks, 4 shorts a day at the opening price, out at 15:00 at the latest, early exits filled one
minute later, per ₹1 lakh:

| | 2017 to 2019: ₹ a day, good days of 20 | 2020: ₹ a day, good days of 20 | With swing, half each, 2017 to 2019 |
|---|---|---|---|
| **Hold until 15:00 (our rule)** | **352**, 11.5 | **531**, 12.2 | **212**, 12.7 |
| Stop for the day at +200 | 158, 16.6 | 155, 16.1 | 115, 12.1 |
| Stop for the day at +500 | 189, 14.5 | 214, 15.1 | 130, 12.4 |
| Stop for the day at +1,000 | 266, 12.6 | 335, 13.7 | 169, 12.3 |
| After +500, out if it falls back to +200 | 287, 13.4 | 393, 13.7 | 180, 12.4 |
| After +1,500, out if it falls back to +500 | 343, 11.9 | 531, 12.8 | 208, 12.8 |
| Loss limit for the whole day: -1,000 | 292, 10.7 | 487, 11.1 | 182, 12.2 |
| Loss limit for the whole day: -1,500 | 348, 11.5 | 536, 12.0 | 210, 12.7 |
| Loss limit for the whole day: -2,000 | 351, 11.5 | 558, 12.1 | 211, 12.7 |

- A small target gives many more green days and takes more than half of the money. Beside the swing book it does not even give more green days: the big day-trade wins on falling
  days are what pays for the swing losses of those days. So profits run until the end of the day.
- A loss limit of ₹1,500 to ₹2,000 for the whole day costs nothing and makes the worst day smaller (2017 to 2019: -1,766 instead of -3,246). It does not help against a
  bad jump in the first minutes (2020: -3,045). It needs a program that watches all four trades together every minute, so it is on the list for the day real money starts.

## 9. Tested today and not used

- **Buying the 10 "rise" calls.** At the open for one day: ₹69 a day lost in 2022 to 2026 and ₹59 in 2016 to 2019. They do rise, but overnight, before
  anyone can buy. The evening before: loses ₹115 to ₹180 a day after delivery charges, in all 5 years.
- **Buying the stocks the new brain expects to rise during the day** (open to close, 3% stop): they beat the average stock, +0.11% against -0.12%, but charges take
  0.15%. The 4 best lose ₹33 a day after charges. Half shorts, half longs is no better than shorts alone.
- **A brain that starts after the open** (25 inputs from the first minutes, learned from earlier years): up to ₹165 a day in 2018 to 2020, but a loss at every
  starting time in December 2026.
- **Choosing by how the stock opens** (a limit order before the open is only filled above its limit): only picks that open more than 1% lower earn less
  (0.19% a trade against 0.38%). Leaving them out would add about ₹12 a day.
- **Trading less on "bad" market days.** Nifty's opening jump, its move the day before and how wild it was in the last 20 days: none of them tells good days from
  bad ones in both periods (rank correlations between -0.09 and +0.06). What counts is Nifty's move after the open (-0.42), and nobody knows that before.
- **Learning from the reasons of wrong calls.** 250 days picked at random from 2022 to 2026: 42% of the wrong calls were the stock alone, 26% a tiny move (under a quarter of
  its normal day, so chance), 21% the whole market, 11% its industry. Good and bad days show the same mix, so there is no single fault to repair. From today the evening
  run names the reason for each one (`why.wrong`).
- **The new facts in the swing book:** +1.42% in 20 days against 1.83% for momentum itself. Steadier, not better.

## Limits

- Everything hangs on the exact opening price.
- 43% of the day-trade days still lose. The worst day in the test cost about 8% of the day-trade money.
- The old years had more small private traders and wider prices than today, so their higher profit is not a forecast.
