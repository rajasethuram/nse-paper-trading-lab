# Breaking the system on purpose (28 December 2026)

`python -m tradelab simulate` replays past years day by day through the real momentum code and makes things go wrong.
10 stretches of 122 sessions, starting from February 2021, 13 versions each = 130 replays. Result: `break_tests.json`, also on the website.

## 30 December 2026: all 130 replays again with the new swing rule

The main book now follows `own_strength.py` (strength beyond the market, two brakes) and buys at the close, as it does live. The calm trial keeps the older rule.
No money error in any replay. `break_tests.json` holds these results.

| Six months with | Main with gold and overnight fund | Main, stocks only | Before (old rule) | Calm |
|---|---|---|---|---|
| Nothing broken | **+13.6% / −12.3%** | +8.8% / −18.4% | +11.4% / −27.4% | +7.5% / −17.1% |
| Covid crash (Nifty's own moves of 20 Feb to 23 Mar 2020, stocks 1.2 times) | **−8.5% / −23.1%** | −16.0% / −30.9% | −31.0% / −48.7% | −20.2% / −36.4% |
| Crash and fast rebound | **+7.4% / −19.5%** | +1.8% / −25.5% | +1.8% / −32.2% | −1.9% / −24.6% |
| Three days of −10% | **−5.9% / −23.4%** | −13.3% / −32.9% | −14.7% / −44.2% | −14.2% / −32.8% |
| Trading costs three times higher | **+13.2% / −12.3%** | +8.3% / −18.4% | +11.0% / −27.5% | +7.2% / −17.3% |

(Middle result / worst fall of ten half-years since 2021. Run again on 30 December after a quarter of the money went into gold: 130 replays, no money error. In these
made-up crashes gold and the overnight fund do not fall with the stocks. In 2008 and 2020 gold fell a little too, see `swing_gold_and_idle_money_2026-12-30.md`. Gold rose
strongly from 2024 to 2026, so a normal half-year looks better here than it can be expected to be: over 20 years the gain was about the same with and without gold.)

The brakes work where they should: the Covid crash costs half as much. They cannot help against three days of −10% in a row, because the evening check
comes after the fall. In these ten stretches the old rule earned a little more in a normal half-year than the new one with stocks only (+11.4% against +8.8%); over 20 years the new one earns more.

System breaks: 68 of 70 within 3 points of the normal run. The other two (1 evening in 5 missed) were 4.0 and 4.3 points lower, because a missed evening moves the
trades to other days. This concerns a phone or laptop only: the cloud job plays every evening again from the daily prices, so a missed evening changes nothing there.

New faults found while building the rule, all fixed with a test: a demerger, rights issue or a split missing in NSE's list counted as a loss; two notices on one day
(bonus and split) counted only once; a renamed company lost its price; repaired old prices or a new name would have changed decisions already made; an order that
could not be filled would have been added to the next list's order.

# The first run, 28 December 2026 (old rule)

## Faults found and fixed

| Fault | What it did | Now |
|---|---|---|
| Evening job run twice on a split day | Shares doubled again: up to +14 points of fake profit | Each split is applied exactly once |
| Phone off on a split day | The split was never applied: up to 3 points of fake loss and a false stop-loss | Applied on the next run |
| NSE lists a split late | Same | The price jump is ignored for up to 2 sessions, then the split is applied |
| One wrong price | False stop-loss sales, and a fake fall of 24% to 37% on one day | A jump over 40% needs 3 sessions of proof |
| Sale filled on a split day | Would have received only part of the money | Split first, then the sale |
| Swing trade in a stock that splits | Would have been booked as a large fake loss | Shares, entry, stop and target move with the split |

After the fixes: 70 system-break replays, no money errors, 69 within 3 points of the normal run. The other one (1 evening in 5 missed)
was 3.3 points away, because its trades fell on other days.

## Market breaks (both books, six months, after charges)

| Six months with | Main, middle / worst fall | Calm, middle / worst fall |
|---|---|---|
| Nothing broken | +11.4% / −27.4% | +4.1% / −16.3% |
| Covid crash (Nifty's own moves of 20 Feb to 23 Mar 2020, stocks 1.2 times) | −31.0% / −48.7% | −20.1% / −35.2% |
| Crash and fast rebound | +1.8% / −32.2% | −4.2% / −24.9% |
| Three days of −10% | −14.7% / −44.2% | −15.1% / −32.4% |
| Trading costs three times higher | +11.0% / −27.5% | +3.6% / −16.4% |

No setting removes this risk. A crash can break the 25% rule of the 6-month test.

## Day-trade brain: 20,000 made-up six-month periods (blocks of its past-test days)

| Case | Middle result on ₹1 lakh | Made a profit | Fell over 10% | Passed profit, 4 good months and fall |
|---|---|---|---|---|
| As tested | ₹29,351 | 95% | 44% | 53% |
| Prices 0.1% worse | ₹16,881 | 83% | 66% | 30% |
| Prices 0.2% worse | ₹4,503 | 60% | 84% | 13% |
| Half the profit was luck | ₹14,710 | 80% | 69% | 28% |
| All of it was luck | −₹18,119 | 17% | 98% | 1% |
| Plus about 2 days of −16% in six months | −₹537 | 49% | 92% | 7% |

## Limits

- The past-test numbers were used to choose these methods, so real results are more likely to be worse than better.
- In a real crash some stocks are locked and cannot be sold. The replay sells at the next open.
- A stock that stops trading stays in the book at its last price, so that loss is not shown.
- Swing setups and live day-trading hours are covered by normal tests, not by this replay.
- The same seven years cannot be searched forever: each new try makes a lucky result more likely. The live test is new data.
