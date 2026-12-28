# Would a neural network be a better day-trade brain? No (28 December 2026)

Rule fixed before the first run: a new brain replaces the current one (ridge regression on 452 formulas) only if it makes at least ₹50 a day more
on ₹1 lakh over 2022–26 and is better in at least 4 of the 5 years. Every model learns from earlier years only.

## Round 1: six models (an earlier build of the data, 3 trainings averaged; trees 1)

| Brain | ₹ a day 2022–26 | Worst fall |
|---|---|---|
| Current brain | 238 | ₹21,726 |
| Net, 16 units | 195 | ₹21,774 |
| Net, 32 units | 265 | ₹16,235 |
| **Net, 64 and 16 units** | **322** | ₹16,650 |
| Net, 32 units, less restrained | 257 | ₹15,162 |
| Net, 32 units, more restrained | 139 | ₹16,319 |
| Boosted trees | 311 | ₹51,249 |

One net passed the rule, but it was the best of several. The trees also passed it, but a fall of half the money rules them out; they were not rechecked.

## Round 2: only that net, unchanged, 10 new trainings, in the live brain's own data pipeline

| | 2022 | 2023 | 2024 | 2025 | 2026 | Average | Worst fall |
|---|---|---|---|---|---|---|---|
| Current brain | 278 | 240 | 355 | 239 | 328 | **288** | ₹16,898 |
| Neural net | 350 | 116 | 347 | 234 | 317 | **273** | ₹35,240 |
| Prices 0.1% worse: current / net | | | | | | 188 / 173 | ₹17,198 / ₹41,028 |
| Net trained on shuffled results (must fail) | | | | | | −54 | |

The net was better in 1 of 5 years, and the difference per day was −₹15 (t = −0.5). The two together made ₹297, which is not a real improvement.
Among the 300 most traded stocks the net did better (₹329 against ₹246), but that is one more slice of the same data, so it was not used.

**Decision:** keep the current brain. Both find about the same signal. A net needs far more data than seven years of daily prices to do more. Look
again when the lab has at least a year of its own minute-by-minute prices.
