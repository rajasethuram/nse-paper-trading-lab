"""Three new buy methods for the Indian market, tested fairly (paper-trading research only).

  M1 "Jump that holds"   The stock opens at least 1% above yesterday's close (often news), and 15 minutes later
                         (09:30) it is still above today's open. Buy the next 5-minute bar; stop = the 09:15-09:30
                         low; target 2x the risk; out by 15:10.
                         Also a 5-year version on daily bars: open gap 1-5%, buy at the open, sell at the close.
  M2 "Follow big money"  Yesterday a big fund / institution BOUGHT the stock in a bulk or block deal worth >= Rs 5 crore
                         and did not sell it the same day. Buy today at the open; sell at today's close (intraday),
                         and a second exit: sell at the close 5 days later (short swing).
  M3 "Strong when market is weak"  At 10:15 NIFTY is below its open, but the stock is up >= 0.5% since its open and
                         above its day's average price (VWAP). Buy the next bar; stop = day's low so far; target 2x risk;
                         out by 15:10.

Fair-test rules used everywhere in this lab:
  - full charges + slippage; Rs 20,000 per trade
  - split by date: first 70% and last 30% of days; PASS only if profit factor >= 1.10 in BOTH, with >= 20 trades each
  - luck check: the same exit rules on randomly chosen stocks the same day/time ("random"). A method must beat random.
"""
from __future__ import annotations

import json
import random
import re
from datetime import date, datetime, time, timedelta

import pandas as pd

from . import backtest_intraday as bt
from . import charges as ch
from .config import path
from .paper import _slip

PER_TRADE = 20000.0
FLAT = time(15, 10)
INST = re.compile(r"FUND|MUTUAL|INSURANCE|ASSET MANAGEMENT|PENSION|\bPLC\b|LIFE|SOCIETE|MORGAN STANLEY|GOLDMAN|"
                  r"CITIGROUP|BNP PARIBAS|NOMURA|JPMORGAN|J P MORGAN|\bUBS\b|VANGUARD|BLACKROCK|GOVERNMENT|"
                  r"INVESTMENT CORPORATION|SMALLCAP WORLD|NORGES|ABU DHABI|MONETARY AUTHORITY", re.I)


def _trade(entry_raw: float, exit_raw: float, product: str = "equity_intraday") -> float:
    e = _slip(entry_raw, product, "BUY")
    x = _slip(exit_raw, product, "SELL")
    q = int(PER_TRADE // e)
    if q <= 0:
        return 0.0
    return (x - e) * q - ch.round_trip(product, e, x, q).total


def _exit(entry_dt, stop, target, bars):
    after = bars[bars["dt"] >= entry_dt]
    for i, b in enumerate(after.itertuples(index=False)):
        if b.dt.time() >= FLAT:
            return b.open
        if i > 0 and b.open <= stop:
            return b.open
        if b.low <= stop:
            return stop
        if b.high >= target:
            return target
    return float(after["close"].iloc[-1]) if len(after) else None


# ------------------------------------------------------------------ stats

def stats(p: list[dict]) -> dict:
    if not p:
        return {"trades": 0}
    s = pd.Series([x["pnl"] for x in p])
    w, l = s[s > 0].sum(), -s[s <= 0].sum()
    return {"trades": len(s), "win_rate": round((s > 0).mean() * 100, 1), "net": round(s.sum()),
            "avg": round(s.mean(), 1), "pf": round(w / l, 2) if l else None}


def verdict(rows: list[dict], rnd: list[dict]) -> dict:
    days = sorted({r["date"] for r in rows})
    if not days:
        return {"all": {"trades": 0}, "passes": False}
    cut = days[int(len(days) * 0.7)]
    a, b = [r for r in rows if r["date"] < cut], [r for r in rows if r["date"] >= cut]
    sa, sb, sr = stats(a), stats(b), stats(rnd)
    ok = all((s.get("pf") or 0) >= 1.10 and s["trades"] >= 20 for s in (sa, sb)) and \
        (stats(rows).get("avg", -1e9) > sr.get("avg", -1e9))
    return {"all": stats(rows), "first_70": sa, "last_30": sb, "random": sr, "passes": ok,
            "days": [days[0], days[-1], len(days)]}


# ------------------------------------------------------------------ 5-minute data (about 60 days, ~120 stocks)

def _five_min(con):
    import os
    os.environ.setdefault("TRADELAB_OFFLINE", "1")
    from .engine import watchlist
    syms = watchlist(con, 150)
    nifty = bt.fetch_5m("NIFTY 50")
    data = {s: bt.fetch_5m(s) for s in syms}
    return nifty, {s: d for s, d in data.items() if not d.empty}


def _prev_close(con, sym, d):
    r = con.execute("SELECT close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? ORDER BY date DESC LIMIT 1",
                    (sym, d.isoformat())).fetchone()
    return r[0] if r else None


def m1_m3(con) -> dict:
    nifty, data = _five_min(con)
    days = sorted(set(nifty["dt"].dt.date))
    rng = random.Random(7)
    m1, m3, r1, r3 = [], [], [], []
    for d in days:
        nb = bt._day(nifty, d)
        if len(nb) < 20:
            continue
        n_open = float(nb["open"].iloc[0])
        n_1015 = nb[nb["dt"].dt.time < time(10, 15)]
        nifty_weak = len(n_1015) and float(n_1015["close"].iloc[-1]) < n_open
        day_bars = {s: bt._day(df, d) for s, df in data.items()}
        day_bars = {s: b for s, b in day_bars.items() if len(b) >= 20}
        pool = list(day_bars)
        for s, b in day_bars.items():
            o = float(b["open"].iloc[0])
            # ---- M1 jump that holds
            pc = _prev_close(con, s, d)
            first = b[b["dt"].dt.time < time(9, 30)]
            nxt = b[b["dt"].dt.time >= time(9, 30)]
            if pc and len(first) >= 3 and len(nxt):
                gap = o / pc - 1
                if 0.01 <= gap <= 0.05 and float(first["close"].iloc[-1]) > o:
                    e = float(nxt["open"].iloc[0])
                    stop = float(first["low"].min())
                    if e > stop:
                        x = _exit(nxt["dt"].iloc[0], stop, e + 2 * (e - stop), b)
                        if x:
                            m1.append({"date": d.isoformat(), "symbol": s, "pnl": _trade(e, x)})
                            rs = day_bars[rng.choice(pool)]          # luck check: random stock, same rule shape
                            rf, rn = rs[rs["dt"].dt.time < time(9, 30)], rs[rs["dt"].dt.time >= time(9, 30)]
                            if len(rn):
                                re_, rst = float(rn["open"].iloc[0]), float(rf["low"].min())
                                if re_ > rst:
                                    rx = _exit(rn["dt"].iloc[0], rst, re_ + 2 * (re_ - rst), rs)
                                    if rx:
                                        r1.append({"date": d.isoformat(), "pnl": _trade(re_, rx)})
            # ---- M3 strong when market is weak
            if nifty_weak:
                upto = b[b["dt"].dt.time < time(10, 15)]
                after = b[b["dt"].dt.time >= time(10, 15)]
                if len(upto) and len(after):
                    last = float(upto["close"].iloc[-1])
                    vw = (upto["close"] * upto["volume"]).sum() / max(upto["volume"].sum(), 1)
                    if last / o - 1 >= 0.005 and last > vw:
                        e = float(after["open"].iloc[0])
                        stop = float(upto["low"].min())
                        if e > stop:
                            x = _exit(after["dt"].iloc[0], stop, e + 2 * (e - stop), b)
                            if x:
                                m3.append({"date": d.isoformat(), "symbol": s, "pnl": _trade(e, x)})
                                rs = day_bars[rng.choice(pool)]
                                ru, ra = rs[rs["dt"].dt.time < time(10, 15)], rs[rs["dt"].dt.time >= time(10, 15)]
                                if len(ra):
                                    re_, rst = float(ra["open"].iloc[0]), float(ru["low"].min())
                                    if re_ > rst:
                                        rx = _exit(ra["dt"].iloc[0], rst, re_ + 2 * (re_ - rst), rs)
                                        if rx:
                                            r3.append({"date": d.isoformat(), "pnl": _trade(re_, rx)})
    return {"M1_jump_holds_5min": verdict(m1, r1), "M3_strong_when_market_weak": verdict(m3, r3)}


# ------------------------------------------------------------------ 5-year daily version of M1

def m1_daily(con) -> dict:
    df = pd.read_sql("SELECT symbol, date, open, close, prev_close, turnover FROM daily_bars WHERE series='EQ' "
                     "AND date >= '2022-01-01'", con)
    df["liq"] = df.groupby("symbol")["turnover"].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    df = df[(df["liq"] >= 2e9) & (df["open"] >= 50)]                  # >= Rs 200 crore a day: very liquid
    df["gap"] = df["open"] / df["prev_close"] - 1
    pick = df[(df["gap"] >= 0.01) & (df["gap"] <= 0.05)]
    rows = [{"date": r.date, "symbol": r.symbol, "pnl": _trade(r.open, r.close)} for r in pick.itertuples()]
    rng = random.Random(7)
    by_day = {d: g for d, g in df.groupby("date")}
    rnd = []
    for r in pick.itertuples():
        g = by_day[r.date]
        x = g.iloc[rng.randrange(len(g))]
        rnd.append({"date": r.date, "pnl": _trade(x.open, x.close)})
    return {"M1_gap_open_to_close_5yr": verdict(rows, rnd)}


# ------------------------------------------------------------------ M2 big money (bulk/block deals, 2 years)

def deals_history(months: int = 24) -> pd.DataFrame:
    from .data.nse_http import shared
    f = path("cache_dir") / "deals_hist.json"
    if f.exists():
        return pd.DataFrame(json.loads(f.read_text()))
    s = shared()
    out = []
    end = date.today().replace(day=1)
    for k in range(months):
        m_end = end - timedelta(days=1)
        m_start = m_end.replace(day=1)
        for kind in ("bulk_deals", "block_deals"):
            u = (f"https://www.nseindia.com/api/historicalOR/bulk-block-short-deals?optionType={kind}"
                 f"&from={m_start:%d-%m-%Y}&to={m_end:%d-%m-%Y}")
            try:
                for x in s.get(u).json().get("data", []):
                    out.append({"date": datetime.strptime(x["BD_DT_DATE"], "%d-%b-%Y").date().isoformat(),
                                "symbol": x["BD_SYMBOL"], "client": x["BD_CLIENT_NAME"], "side": x["BD_BUY_SELL"],
                                "qty": x["BD_QTY_TRD"], "price": x["BD_TP_WATP"], "kind": kind})
            except Exception:  # noqa: BLE001
                pass
        end = m_start
    f.write_text(json.dumps(out))
    return pd.DataFrame(out)


def m2(con) -> dict:
    dl = deals_history()
    if dl.empty:
        return {"M2_big_money": {"error": "no deal history"}}
    dl["value"] = dl["qty"].astype(float) * dl["price"].astype(float)
    sells = set(zip(dl[dl.side == "SELL"].date, dl[dl.side == "SELL"].symbol, dl[dl.side == "SELL"].client))
    buys = dl[(dl.side == "BUY") & dl.client.str.contains(INST) & (dl.value >= 5e7)]
    buys = buys[[(r.date, r.symbol, r.client) not in sells for r in buys.itertuples()]]
    sig = buys.drop_duplicates(["date", "symbol"])
    px = pd.read_sql("SELECT symbol, date, open, close, turnover FROM daily_bars WHERE series='EQ' AND date >= ?",
                     con, params=(sig.date.min(),))
    px = px.sort_values(["symbol", "date"])
    g = {s: x.reset_index(drop=True) for s, x in px.groupby("symbol")}
    by_day = {d: x for d, x in px[px.turnover >= 5e7].groupby("date")}
    rng = random.Random(7)
    intra, swing, r_in, r_sw = [], [], [], []
    for r in sig.itertuples():
        x = g.get(r.symbol)
        if x is None:
            continue
        later = x.index[x["date"] > r.date]
        if not len(later):
            continue
        i = later[0]
        d = x.at[i, "date"]
        if x["turnover"].iloc[max(0, i - 20):i].mean() < 5e7:     # skip illiquid stocks (< Rs 5 crore a day)
            continue
        intra.append({"date": d, "symbol": r.symbol, "pnl": _trade(x.at[i, "open"], x.at[i, "close"])})
        if i + 5 < len(x):
            swing.append({"date": d, "symbol": r.symbol,
                          "pnl": _trade(x.at[i, "open"], x.at[i + 5, "close"], "equity_delivery")})
        if d in by_day:                                          # luck check: random liquid stock, same day
            y = by_day[d].iloc[rng.randrange(len(by_day[d]))]
            r_in.append({"date": d, "pnl": _trade(y.open, y.close)})
            yy = g[y.symbol]
            j = yy.index[yy["date"] == d]
            if len(j) and j[0] + 5 < len(yy):
                r_sw.append({"date": d, "pnl": _trade(yy.at[j[0], "open"], yy.at[j[0] + 5, "close"], "equity_delivery")})
    return {"M2_big_money_intraday": {**verdict(intra, r_in), "signals": len(sig)},
            "M2_big_money_5day_swing": verdict(swing, r_sw)}


def main():
    from .db import connect
    con = connect()
    res = {"run_at": datetime.now().isoformat(timespec="seconds")}
    res.update(m1_m3(con))
    res.update(m1_daily(con))
    res.update(m2(con))
    (path("cache_dir") / "research_new3.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
