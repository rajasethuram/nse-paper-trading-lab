# Can ₹1 lakh of day trades make ₹100 to ₹500 every day? (27 Dec 2026)

**Replaced the same day by `day_brain_2026-12-27.md`.** With stocks locked at their upper limit counted, the opening-jump rule below lost
about ₹30 a day in 2022–26, so it was never started.

**Short answer: not every day. One rule averaged that in most years, but it stopped paying in 2026. It runs as a paper trial.**

- NSE daily prices 2021-01-05 to 2026-12-24, 100 most traded stocks, 4 trades a day of ₹25,000, no borrowed money.
- After Zerodha charges and slippage: 0.146% of each trade, about ₹146 a day for ₹1 lakh traded once.
- Rules were written down before looking. If a day touched both entry and stop, the stop counts as hit.
- 29 rules and 24 settings of the best one were tried. The Deflated Sharpe (DSR) allows for 60 tries. Code: `tradelab/research_day.py`.

| Rule | ₹ a day, older 70% | ₹ a day, newer 30% | Days with ₹100+ | Worst day | DSR | Verdict |
|---|---|---|---|---|---|---|
| gap_up_short | 219 | 49 | 53% | -8745 | 0.82 | failed |
| gap_up_short stop 2% | 221 | 22 | 48% | -2146 | 0.98 | fading |
| winners_short | 127 | 126 | 51% | -8196 | 0.57 | failed |
| gap_up_short stop 1% | 171 | 0 | 42% | -1146 | 0.96 | fading |
| losers_short | 146 | 6 | 50% | -12983 | 0.38 | failed |
| losers_short stop 2% | 130 | -5 | 44% | -2146 | 0.49 | failed |
| losers_short stop 1% | 76 | 27 | 38% | -1146 | 0.35 | failed |
| winners_short stop 2% | 46 | 66 | 43% | -2146 | 0.15 | failed |
| breakdown_short | -12 | 45 | 21% | -24924 | 0.02 | failed |
| gap_down_buy stop 1% | 17 | -25 | 38% | -1146 | 0.01 | failed |
| winners_short stop 1% | -6 | 26 | 37% | -1146 | 0.01 | failed |
| breakout_buy | -19 | 53 | 18% | -4939 | 0.01 | failed |
| gap_down_buy stop 2% | -19 | -21 | 42% | -2146 | 0.00 | failed |
| gap_down_buy | -45 | -56 | 46% | -18144 | 0.00 | failed |
| gap_down_short stop 1% | -204 | -98 | 29% | -1146 | 0.00 | failed |
| gap_down_short stop 2% | -229 | -112 | 34% | -2146 | 0.00 | failed |
| strong_year_buy stop 1% | -242 | -130 | 30% | -1146 | 0.00 | failed |
| gap_down_short | -248 | -236 | 38% | -11351 | 0.00 | failed |
| strong_year_buy stop 2% | -289 | -151 | 34% | -2146 | 0.00 | failed |
| gap_up_buy stop 1% | -237 | -282 | 27% | -1146 | 0.00 | failed |
| winners_buy stop 1% | -295 | -295 | 25% | -1146 | 0.00 | failed |
| losers_buy stop 1% | -366 | -216 | 24% | -1146 | 0.00 | failed |
| gap_up_buy stop 2% | -339 | -317 | 32% | -2146 | 0.00 | failed |
| strong_year_buy | -388 | -233 | 39% | -13075 | 0.00 | failed |
| winners_buy stop 2% | -352 | -347 | 31% | -2146 | 0.00 | failed |
| losers_buy | -438 | -298 | 37% | -13753 | 0.00 | failed |
| losers_buy stop 2% | -458 | -254 | 30% | -2146 | 0.00 | failed |
| winners_buy | -419 | -418 | 37% | -20187 | 0.00 | failed |
| gap_up_buy | -511 | -341 | 36% | -10880 | 0.00 | failed |

## The survivor: short the biggest opening jumps

Setting picked on days before 6 Dec 2024 only: 200 most traded stocks, jump of 1% or more, 3% stop-loss.
All 24 settings made money on the older days and 22 of 24 on the newer ones.

| Fills compared with the opening price | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | Days with ₹100+ | Worst fall |
|---|---|---|---|---|---|---|---|---|---|
| 0% worse | 575 | 209 | 287 | 240 | 342 | 366 | -14 | 47% | -32957 |
| 0.1% worse | 481 | 117 | 204 | 148 | 247 | 279 | -102 | 45% | -43323 |
| 0.2% worse | 387 | 25 | 122 | 57 | 153 | 192 | -190 | 43% | -54685 |

Average net ₹ a day on ₹1 lakh.

## What is not known

- Nobody can be sure of getting the opening price. 0.1% worse costs about ₹90 a day. The trial enters at the 09:16 price and measures this.
- 2026 may be a bad patch, or the effect may be gone. The trial and the 10% drawdown brake decide, not hope.
- The broker may not allow same-day short selling in some smaller stocks.

## Stop-loss on the momentum book

Same 7 years, 5 different start days: no stop 25.5% a year; 25% stop 25.5%; 15% stop 22.1%; 8% stop 13.7%.
The worst fall barely changes (33% to 38%). A 25% stop is now on: it costs nothing and limits a collapse in one stock.
