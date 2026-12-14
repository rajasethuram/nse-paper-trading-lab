"""Swing: buy at the 09:15 open vs the 12:00-13:00 average price (5-minute bars, ~60 days)."""
import numpy as np, pandas as pd  # run: python -m tradelab.research_midday_swing (research only)
from tradelab.db import connect
from tradelab.data import store
from tradelab.setups import swing as sw
from tradelab import risk, charges as ch, backtest_intraday as bi
from tradelab.config import settings
from tradelab.research_ideas import _trail_exit_swing, _nifty, _mood_ok
con = connect(); nd = _nifty(con)
disabled = set(settings()["swing"].get("disabled_setups", []))
last = store.latest_date(con)
syms = [r[0] for r in con.execute(
    "SELECT symbol FROM daily_bars WHERE date>=? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
    "GROUP BY symbol ORDER BY AVG(turnover) DESC LIMIT 120",
    ((pd.Timestamp(last) - pd.Timedelta(days=60)).date().isoformat(),))]
cap = risk.book_start("swing")
acct = risk.Account(capital=cap, cash_free=cap, open_risk=0, today_realised=0, today_open_risk=0, entries_today=0)
out = []
for sym in syms:
    m5 = bi.fetch_5m(sym, max_age_hours=24 * 30)
    if m5.empty: continue
    first = m5.dt.min().date().isoformat()
    df = pd.read_sql_query("SELECT * FROM daily_bars WHERE symbol=? AND series='EQ' AND date>='2025-06-01' ORDER BY date",
                           con, params=[sym])
    g = store.adjust(df).reset_index(drop=True)
    for i in range(len(g) - 1):
        if g.date.iloc[i + 1] < first or i < sw.WARMUP: continue
        hist = g.iloc[:i + 1]; ds = hist.date.iloc[-1]
        n = nd[nd.index <= ds]
        if len(hist) < 65 or len(n) < 65: continue
        rs = (hist.close.iloc[-1] / hist.close.iloc[-64] - 1) - (n.iloc[-1] / n.iloc[-64] - 1)
        px5 = hist.close.iloc[-1] / hist.close.iloc[-6] - 1
        if not (rs > 0 and px5 > 0 and _mood_ok(nd, ds)): continue
        for s in sw.scan_symbol(sym, hist):
            atr = (s.plan or {}).get("atr14")
            if s.setup in disabled or not atr: continue
            after = g.iloc[i + 1:]
            o = float(after.open.iloc[0])
            if (s.target - o) / o * 100 < 5: continue
            day = bi._day(m5, pd.Timestamp(after.date.iloc[0]).date())
            if day.empty: continue
            tt = day.dt.dt.strftime("%H:%M")
            noon, pre = day[(tt >= "12:00") & (tt < "13:00")], day[tt < "12:00"]
            if noon.empty: continue
            mid = float(noon.close.mean())
            r = {"date": ds, "symbol": sym, "diff_pct": (mid / o - 1) * 100}
            for name, e in (("open", o), ("mid", mid)):
                if e <= s.stop or (name == "mid" and pre.low.min() <= s.stop):
                    r[name + "_pnl"] = 0.0          # no buy (already through the stop)
                    continue
                qty = risk.size(s, e, acct)
                px, _ = _trail_exit_swing(e, s.stop, atr, after, int(s.plan.get("max_days", 20)) * 2)
                if px is None: px = float(after.close.iloc[-1])   # still open: mark at last close
                r[name + "_pnl"] = (px - e) * qty - ch.round_trip("equity_delivery", e, px, qty).total if qty > 0 else 0.0
            out.append(r)
x = pd.DataFrame(out)
days = sorted(x.date.unique()); split = days[int(len(days) * 0.7)]
def st(p):
    p = np.asarray(p); p = p[p != 0]; g, l = p[p > 0].sum(), -p[p < 0].sum()
    return f"n{len(p)} win{(p > 0).mean()*100:.0f}% pf{(g/l if l else 9):.2f} net{p.sum():,.0f}"
print("signals:", len(x), "days", days[0], "-", days[-1], "split", split)
print("midday avg price vs open: mean %+.2f%%, median %+.2f%%, cheaper in %.0f%% of cases"
      % (x.diff_pct.mean(), x.diff_pct.median(), (x.diff_pct < 0).mean() * 100))
for half, sel in (("OLD", x.date < split), ("NEW", x.date >= split)):
    print(half, "open:", st(x[sel].open_pnl), "| midday:", st(x[sel].mid_pnl))
