# Our own system: what the losing calls have in common, and two engines together (28 December 2026)

All tests: the 200 most traded NSE stocks, learned from earlier years only, tested on 2022–26 unless stated. Rules were written before looking.

## 1. The losing pattern in the chart-based UP and DOWN calls

About 121,000 past calls made by the chart rules ("above its averages and near its high" = UP, "below its averages" = DOWN):

| Call | Right | Against the average stock that day |
|---|---|---|
| UP | 50.1% | +0.01% |
| DOWN | 49.5% | −0.01% |
| UP after closing near the day's high | 48.3% | worse in 5 of 5 years |
| DOWN when already 8% or more from its 20-day average | 45.9% | worse in 4 of 5 years |
| DOWN on double volume | 46.0% | worse in 3 of 5 years |

The rules chase: they buy what has just jumped and sell what has just fallen, and it often turns back.

## 2. The 452 formulas scored together

| | Right | Any stock |
|---|---|---|
| 10 best = UP | 52.3% | 49.8% |
| 10 worst = DOWN | 53.4% | 49.8% |

Better than the average stock in every year 2022–26. The UP edge is not tradable: from open to close those stocks lose 0.04% on
average. The DOWN side earns 0.24% from open to close before charges, and that is what the day-trade brain trades.
On 28 December 2026, which the weights had not seen, 15 of 20 calls were right (chart rules 7 of 20). In 22–24 December the chart
calls that the formulas agreed with did worse (5 of 13) than the ones they disagreed with (18 of 30). Both samples are too small to prove anything.

## 3. Tried and dropped

- **A second "mistake brain"** that learns from our own past calls, with candles, volume, price levels, market state and our record in each
  stock (44 inputs, 29,520 calls, tested 2023–26): ₹198 to ₹268 a day against ₹290. Dropped. Its most confident 5% won 60 to 62%, not 70 to 80%.
- **The formulas as a filter for momentum:** 0.09 to 0.19 points worse per 20 days. Dropped.

## 4. Two engines together (adopted for the paper record)

Half the money in the day-trade brain, half in 12-month momentum. Their daily results move against each other (correlation −0.52).

| 2022–26 | Worst fall | Months in profit | Worst month |
|---|---|---|---|
| Day brain alone | −17% | 78% | −8.1% |
| Momentum alone | −38% | 55% | −14.9% |
| **Both, exact opening prices** | **−8%** | **88%** | −4.8% |
| Both, day fills 0.1% worse | −12% | 83% | −5.9% |
| Both, day fills 0.2% worse | −16% | 65% | −7.0% |

## Limits

- The opening price decides everything. In 19 sessions of 1-minute prices, selling at 09:16 instead of the open cost about 0.27% of the
  money a day, which is worse than the last row.
- The mix assumes equal halves every day, and the day brain's formulas were known when the test was designed.
- It is a paper record from 28 December 2026, judged by the same six-month rules as before.
