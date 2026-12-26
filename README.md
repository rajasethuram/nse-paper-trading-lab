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
| 19:00 | `eod` | Load Bhavcopy (cash, F&O, indices), fill and exit swing trades, scan for tomorrow, report |
| 21:30 | `eod` | Retry if NSE published late |

Install: `scripts/install_schedule.sh` · remove: `scripts/uninstall_schedule.sh`.
Jobs run only while the Mac is awake. To wake it on weekdays: `sudo pmset repeat wakeorpoweron MTWRF 08:35:00`.

## Rules (config/settings.toml)

₹10 lakh virtual capital · 1% risk per trade · stop new entries after a 3% daily loss · max 5 entries a day ·
reward:risk ≥ 1.5 · full Zerodha-style charges and slippage · fills only at real traded prices after the trigger ·
a setup is judged after 30 trades (disabled if average net R < 0, promoted if t-stat ≥ 3).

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
