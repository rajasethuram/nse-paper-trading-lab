# NSE Paper Trading Lab

Personal NSE paper-trading system: it makes predictions, paper-trades them on real prices,
scores every trade after charges, and learns which setups work.

**For personal education and research only. Not investment advice. No real orders are ever placed.**


## Setup (Mac)

```bash
cd ~/Desktop/work/trading
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m tradelab init
.venv/bin/python -m tradelab holidays
.venv/bin/python -m tradelab backfill --days 300     # ~5 min, once
.venv/bin/python -m pytest -q                         # all tests should pass
.venv/bin/python -m tradelab serve                    # dashboard: http://127.0.0.1:8765
```

## Daily jobs (Mon-Fri, Mac clock must be IST)

| Time | Job | What it does |
| --- | --- | --- |
| 08:40 | `holidays` | Refresh NSE trading holidays |
| 09:10 | `live` | Every minute until the close: fetch 1-minute bars (NSE chart site), run intraday setups, paper-trade and manage exits |
| 15:45 | `archive` | Save the day's 1-minute bars (the NSE chart site keeps only about a month) |
| 16:15 | `report` | Daily report in `reports/YYYY-MM-DD.md` + Mac notification |
| 19:00 | `eod` | Load Bhavcopy (cash, F&O, indices), close any day trade left open by a crash, fill and exit swing trades, learn, scan for tomorrow, report |
| 21:30 | `eod` | Retry if NSE published late |

Install: `scripts/install_schedule.sh` · remove: `scripts/uninstall_schedule.sh`.
Jobs run only while the Mac is awake. To wake it on weekdays: `sudo pmset repeat wakeorpoweron MTWRF 08:35:00`.

## Rules (config/settings.toml)

Three separate paper books: **day trades ₹1 lakh** (fresh start 15 Dec 2026; older intraday trades are history only), the **swing book ₹20 lakh**
(20 of the 200 most traded stocks: since the evening of 30 Dec 2026 those that rose beyond the market, with two brakes, `tradelab/own_strength.py` and
`research/swing_own_strength_2026-12-30.md`; a quarter of the money in a gold fund and unused money in an overnight fund,
`research/swing_gold_and_idle_money_2026-12-30.md`; since the same evening only a fifth of it, ₹4 lakh, takes risk, with a stop-loss of 20%; before that the biggest 12-month rise, `research/momentum_2026-12-27.md`; sold at the open and bought at the
close, `research/buy_at_the_close_2026-12-29.md`) and the **old swing trades ₹20 lakh** (first rules, switched off) · 1% risk per trade · stop new entries after a 3% daily loss · max 5 swing entries a day ·
reward:risk ≥ 1.5 · full Zerodha-style charges and slippage · fills only at real traded prices after the trigger.

**No room for luck.** Nothing is trusted because it made money once:
- A method is judged on its own paper trades after 30 of them: switched off if the average net R is below 0,
  "proven" only with a t-stat of 3 or more. The scorecard also warns when the last 20 trades are getting worse.
- A day-trade method that fails the out-of-sample past-data test (profit factor ≥ 1.10, drawdown ≤ 12%, 20+ trades)
  records its signals but does not trade (`[backtest] gate = true`).
- Swing methods that tested at or below break-even on every day of 2 years are switched off
  (`[swing] disabled_setups`). Research uses walk-forward folds, Monte Carlo, Deflated Sharpe and PBO
  (`tradelab/validation.py`).
- The mistake book blocks day-trade patterns that lost (15+ trades, ≤ 25% won).
- Portfolio rules are judged on 6+ years with every rule tried counted (`python -m tradelab edge`), on every
  rebalance day of the cycle (timing luck), and need 3+ full years before they can be called proven.
- Day trades: 603 published ideas tested on 7 years (`research/day_brain_2026-12-27.md`). No candle or chart strategy passes alone. 452 formulas and
  80 facts from futures, options, delivery and company news (`tradelab/day_facts.py`) judged together (`tradelab/day_brain.py`) made money in every
  year the brain had not seen, 2016 to 2019 included. Two learners decide half each, weights and decision trees
  (`research/years_never_seen_2026-12-29.md`). Paper trial (`[intraday] day_brain`): 4 shorts a day at the opening price, 3% stop-loss.
  Retrain every quarter: `python -m tradelab brain-train` (45 minutes, 10 GB of memory, `requirements.txt` installed; the first time it loads 2015 to 2019 too).
- Without a phone or laptop: `scripts/cloud.sh cloud-picks` before the open, `paper-now` during the day, `cloud-day` after 16:35. The evening run also
  names the most likely reason for every wrong call and losing day trade (`tradelab/why.py`).
- 6-month test (28 Dec 2026 to 30 Jun 2027, `tradelab/scoreboard.py`, top of the **Everything** page): pass or fail rules written before
  the first trade. Do not loosen them during the test. F&O has no paper book because none of 108 methods passed (`research/fno_2026-12-27.md`).
- Break-it simulator: `python -m tradelab simulate` replays past years through the real swing code while phones die, prices are wrong and
  markets crash (about 15 minutes, needs several years of bars). Results: `research/break_tests_2026-12-28.md`.
- Swing, calm trial: the older rule (12-month rise) without the wildest third of stocks, half invested while Nifty is below its 200-day average.
- Where the money went: `scripts/cloud.sh where-money` (and every evening run) splits each result into market, industry, the stock itself, stop or exit time,
  slippage and charges (`tradelab/autopsy.py`). Every idea ever tried, passed or failed: `research/ideas_log.md`.
- **The one website** (`tradelab/web/index.html`, online with `tradelab/screens.py` for its answers and `tradelab/web/online.js` instead of a server; the pages about days, losses, rules and words are `tradelab/website.py` and `tradelab/web/site.html`): every trading day on one private page that keeps its address. Four cloud jobs fill it:
  `scripts/cloud.sh site-morning` (plan before the open), `site-live` (entry check and first result), `site-evening` (official books, losses, next swing orders and
  a check of every repair, `tradelab/checks.py`) and `site-note --file texts.json` (news and lessons). The figures stay in `~/tradelab-cloud/site/records.json`, never in this repository.
- Laptop: `zsh scripts/install_schedule.sh` once. The lab's own local website is then always on at http://localhost:8766 and the code
  updates itself at 08:30.
- **Everything** page: what was built, every trade, where money was made and lost, lessons, a quiz, the plan, and
  whether each job ran on time. All numbers come from the device's own records.
- The evening job writes a diary (website: More > Diary): the day's mistakes, mistakes that keep coming back,
  what the lab changed, and the plan for the next session.

Charges, square-off times and tick sizes can change: each has a source note in the config. Verify against a real
contract note.

## Starter setups

| Setup | Style | Rule |
| --- | --- | --- |
| `swing_breakout20` | swing | Close above prior 20-day high close, volume ≥ 1.5× 50-day avg, uptrend; stop close − 2×ATR14; target 2R; max 20 days |
| `swing_ema20_pullback` | swing | Uptrend, low touches EMA20, close holds above; stop min(3-day low, close − ATR); target 2R |
| `swing_rsi2_dip` | swing | Close > SMA200, RSI(2) < 10; stop close − 2.5×ATR; exit when close > SMA5 or 10 days |
| `intra_orb15` | intraday | 5-min close above the 09:15-09:30 range high with ≥ 1.5× volume; stop range midpoint; target 2R |
| `intra_vwap_pb` | intraday | Above VWAP, EMA21 > EMA50 (5-min), Nifty above its average; VWAP touch and hold; stop 3-bar low; target 2R |

Uptrend = close > SMA200, SMA50 > SMA200, EMA20 > SMA50. Liquidity: price ≥ ₹20, 20-day average turnover ≥ ₹5 crore.

## Runners

The paper test runs online, without a phone or a laptop. A free GitHub server starts `python -m tradelab online` at fixed times
(`.github/workflows/lab.yml`); the program decides by the clock what is due: today's plan, live prices, the official books,
tomorrow's plan. Every job may run twice, so a late start does no harm. Between two runs the server keeps NSE's public price files only.

While the market is open, `.github/workflows/live.yml` (`tradelab/live_feed.py`) puts a small locked file with the newest prices on the branch `live` every minute, and the open page lays it over the full files. The website is the branch `gh-pages`, shown free by GitHub Pages. This repository is public, the figures are not: they stand in locked
files (AES-256-GCM), and only the owner's private link opens them. The key is the repository's secret `LAB_KEY`.

- `records.bin`: every day, trade, loss, repair and tested idea. `before-mon.bin` to `before-fri.bin` are its copies of the days before.
- `market.bin`, at every start: all stocks at NSE's newest price, indices, industries, company news (`tradelab/market_pages.py`).
- `stocks.bin`, `bets.bin`, `c-00.bin` to `c-31.bin`, once a day: names and longer figures, what big traders do, one year of daily
  prices for the charts.

The branch always holds one single commit, because locked files change completely each time.

The practice trades from before the test stand only on the phone and the Mac. Each hands them over once with its next code update, locked
(`tradelab/handover.py`), and the next start in the cloud session puts them into the website's records.
The server's log is public, so it names jobs and seconds, never trades.

The same jobs run in a cloud session with `scripts/cloud.sh online`. The Android phone has retired: `scripts/android/setup.sh` now ends
its old schedule by itself. The Mac's jobs (`scripts/launchd`) still work, but nothing depends on them.

## Data sources

- NSE Bhavcopy (public archive, UDiFF format): daily cash, F&O and index files — the same source stockmcp serves.
- NSE charting site: 1-minute bars for stocks, indices, futures and options (unofficial; personal low-volume use).
- Every trade records its data source.

## Layout

```
tradelab/
  config.py market.py charges.py db.py      settings, NSE clock and rules, charges, SQLite schema
  data/  bhavcopy.py nse_chart.py nse_http.py store.py
  setups/ swing.py intraday.py base.py
  risk.py paper.py learning.py report.py     sizing + gate, paper broker, scorecard, daily report
  engine.py __main__.py api.py web/          jobs, CLI, dashboard
tests/                                       rules, setups, full swing and intraday cycles, API
scripts/                                     run.sh, Mac schedule install/uninstall
.claude/skills/                              daily-report, trade-review, market-brief, socratic-tutor (Jane Street, MIT)
```
