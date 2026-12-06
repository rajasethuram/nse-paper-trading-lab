"""Next-day up/down model: features from NSE daily data, walk-forward test, daily calls and scoring.

Honesty rules
- Features for day t use only data up to t's close. The label is the next session's close vs t's close.
- Prices are adjusted for splits/bonuses by chaining NSE's own close/prev_close (prev_close is the adjusted
  base price on an ex-date), so a 1:1 bonus is not read as a -50% day.
- The walk-forward test trains only on the past and tests on the next quarter, exactly as live use would.
- Next-day direction is close to a coin flip. The test report shows the hit rate next to the base rate
  (how often liquid stocks simply went up), and net of costs.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .config import path
from .db import kv_get, kv_set, log
from .market import next_trading_day

MODEL_VERSION = "gbm-v3"
MIN_PRICE = 50.0
MIN_VOL20 = 0.004            # 0.4% daily return SD (20 sessions)
MIN_TURNOVER = 20e7          # ₹20 crore average daily traded value (20 sessions)
COST_PCT = 0.25              # round-trip costs + slippage assumed per call, in %
TOP_N = 10
FEATURES = [
    "r1", "r5", "r20", "r60", "d_sma20", "d_sma50", "d_sma200", "rsi14", "rsi2", "atr_pct", "vol20",
    "turn_x", "log_turn", "gap", "clv", "d_hi52", "d_lo52", "rs20", "up_streak",
    "n_r1", "n_r5", "n_d_sma50", "vix", "vix_chg", "dow",
    # book indicators (NSE workbook / Varsity): MACD, Bollinger, OBV, Stochastic, Williams %R, MFI
    "macd_h", "bb_b", "bb_w", "obv_slope", "stoch_k", "will_r", "mfi14",
    # candlestick patterns and regime
    "c_hammer", "c_shoot", "c_bull_eng", "c_bear_eng", "c_inside", "c_morning", "c_evening", "regime_code",
    "n_regime_code",
    # delivery (Alphave idea, from NSE sec_bhavdata_full)
    "deliv_pct", "deliv_x",
]
REGIME_CODE = {"bull": 1, "range": 0, "bear": -1, "unknown": 0}


# ------------------------------------------------------------------ data

def _load(con: sqlite3.Connection, start: str | None = None) -> pd.DataFrame:
    q = ("SELECT b.symbol, b.date, b.open, b.high, b.low, b.close, b.prev_close, b.turnover, b.volume, "
         "d.deliv_qty, d.deliv_pct FROM daily_bars b LEFT JOIN delivery d ON d.symbol=b.symbol AND d.date=b.date "
         "WHERE b.series='EQ' AND (b.isin IS NULL OR b.isin NOT LIKE 'INF%')"   # INF = ETF / fund units, not stocks
         + (" AND b.date>=?" if start else "") + " ORDER BY b.symbol, b.date")
    df = pd.read_sql_query(q, con, params=[start] if start else [])
    for c in ("deliv_qty", "deliv_pct", "volume", "turnover"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df


def _index(con: sqlite3.Connection, name: str) -> pd.DataFrame:
    return pd.read_sql_query("SELECT date, close, prev_close FROM index_bars WHERE name=? ORDER BY date",
                             con, params=[name])


def _rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _per_symbol(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    ret = (g["close"] / g["prev_close"] - 1).where(g["prev_close"] > 0)
    adj = (1 + ret.fillna(0)).cumprod()
    adj = adj / adj.iloc[-1] * g["close"].iloc[-1]          # anchored to the latest real close
    k = adj / g["close"]
    o, h, l, c = g["open"] * k, g["high"] * k, g["low"] * k, adj
    g["ret"] = ret
    g["r1"] = ret
    g["r5"] = c.pct_change(5)
    g["r20"] = c.pct_change(20)
    g["r60"] = c.pct_change(60)
    for n in (20, 50, 200):
        g[f"d_sma{n}"] = c / c.rolling(n).mean() - 1
    g["rsi14"] = _rsi(c, 14)
    g["rsi2"] = _rsi(c, 2)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    g["atr_pct"] = tr.ewm(alpha=1 / 14, adjust=False).mean() / c
    g["vol20"] = ret.rolling(20).std()
    avg_turn = g["turnover"].rolling(20).mean()
    g["avg_turn"] = avg_turn
    g["turn_x"] = g["turnover"] / avg_turn.shift()
    g["log_turn"] = np.log10(avg_turn.clip(lower=1))
    g["gap"] = o / c.shift() - 1
    g["clv"] = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    g["d_hi52"] = c / h.rolling(250, min_periods=120).max() - 1
    g["d_lo52"] = c / l.rolling(250, min_periods=120).min() - 1
    up = (ret > 0).astype(int)
    g["up_streak"] = up.groupby((up != up.shift()).cumsum()).cumsum() * np.where(up == 1, 1, -1)
    from . import indicators as ind
    a = pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": g["turnover"] / c})
    g["macd_h"] = ind.macd(c)["hist"] / c
    bb = ind.bollinger(c)
    g["bb_b"], g["bb_w"] = bb["pct_b"], bb["bandwidth"]
    ob = ind.obv(c, a["volume"])
    g["obv_slope"] = (ob - ob.shift(20)) / (a["volume"].rolling(20).mean() * 20)
    g["stoch_k"] = ind.stochastic(a)["k"]
    g["will_r"] = ind.williams_r(a)
    g["mfi14"] = ind.mfi(a)
    cd = ind.candles(a)
    for src, dst in (("hammer", "c_hammer"), ("shooting_star", "c_shoot"), ("bull_engulfing", "c_bull_eng"),
                     ("bear_engulfing", "c_bear_eng"), ("inside_bar", "c_inside"), ("morning_star", "c_morning"),
                     ("evening_star", "c_evening")):
        g[dst] = cd[src].astype(int)
    g["regime"] = ind.regime(c)
    g["regime_code"] = g["regime"].map(REGIME_CODE)
    g["deliv_x"] = g["deliv_qty"] / g["deliv_qty"].rolling(20, min_periods=10).mean().shift()
    g["next_ret"] = ret.shift(-1)                              # label source: next session's adjusted return
    g["next_date"] = g["date"].shift(-1)
    g["n_hist"] = np.arange(1, len(g) + 1)
    return g


def build_features(con: sqlite3.Connection, start: str | None = None) -> pd.DataFrame:
    """One row per (symbol, date) with features and the next-day label where known."""
    raw = _load(con, start)
    if raw.empty:
        return raw
    from .data.corp_actions import factors, fix_prev_close
    raw = fix_prev_close(raw, factors(con))
    df = pd.concat([_per_symbol(g) for _, g in raw.groupby("symbol", sort=False) if len(g) >= 30],
                   ignore_index=True)
    nifty = _index(con, "Nifty 50")
    if not nifty.empty:
        nc = (1 + (nifty["close"] / nifty["prev_close"] - 1).fillna(0)).cumprod()
        from .indicators import regime
        nifty = pd.DataFrame({"date": nifty["date"], "n_r1": nc.pct_change(), "n_r5": nc.pct_change(5),
                              "n_r20": nc.pct_change(20), "n_d_sma50": nc / nc.rolling(50).mean() - 1,
                              "n_regime_code": regime(nc).map(REGIME_CODE)})
        df = df.merge(nifty, on="date", how="left")
    else:
        df[["n_r1", "n_r5", "n_r20", "n_d_sma50", "n_regime_code"]] = np.nan
    vix = _index(con, "India VIX")
    if not vix.empty:
        vix = pd.DataFrame({"date": vix["date"], "vix": vix["close"], "vix_chg": vix["close"].pct_change()})
        df = df.merge(vix, on="date", how="left")
    else:
        df[["vix", "vix_chg"]] = np.nan
    df["rs20"] = df["r20"] - df["n_r20"]
    df["dow"] = pd.to_datetime(df["date"]).dt.day_of_week
    # vol20 floor: cash-like instruments that rise a tiny amount every day "win" but can never beat costs
    df["liquid"] = ((df["close"] >= MIN_PRICE) & (df["avg_turn"] >= MIN_TURNOVER) & (df["n_hist"] >= 60)
                    & (df["vol20"] >= MIN_VOL20))
    # a >40% one-day move is almost always a corporate action NSE's prev_close did not absorb: drop as label
    df.loc[df["next_ret"].abs() > 0.4, "next_ret"] = np.nan
    df["y"] = (df["next_ret"] > 0).astype("float").where(df["next_ret"].notna())
    return df


# ------------------------------------------------------------------ model

def _new_model():
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_iter=250, learning_rate=0.04, max_leaf_nodes=31,
                                          min_samples_leaf=800, l2_regularization=1.0, random_state=7)


def _fit(train: pd.DataFrame):
    m = _new_model()
    feats = [f for f in FEATURES if train[f].notna().any()]      # e.g. delivery missing in a test DB
    m.fit(train[feats].to_numpy(dtype=float), train["y"].to_numpy(dtype=int))
    m.tl_features = feats
    return m


def _predict(m, df: pd.DataFrame) -> np.ndarray:
    return m.predict_proba(df[getattr(m, "tl_features", FEATURES)].to_numpy(dtype=float))[:, 1]


def walk_forward(df: pd.DataFrame, first_test: str | None = None, min_train_days: int = 250) -> dict:
    """Quarterly retrain on all past data, test on the next quarter. Returns per-quarter and overall stats."""
    from sklearn.metrics import roc_auc_score
    data = df[df["liquid"] & df["y"].notna()].copy()
    dates = np.sort(data["date"].unique())
    if len(dates) < min_train_days + 40:
        return {"error": f"not enough history: {len(dates)} sessions"}
    start = first_test or dates[min_train_days]
    quarters = pd.period_range(pd.Timestamp(start), pd.Timestamp(dates[-1]), freq="Q")
    rows, picks = [], []
    for q in quarters:
        q0, q1 = str(q.start_time.date()), str(q.end_time.date())
        test = data[(data["date"] >= q0) & (data["date"] <= q1)]
        if test.empty:
            continue
        last_train = dates[dates < q0]
        if len(last_train) < min_train_days:
            continue
        # labels of the last training day come from the first test day: leave it out (no peeking)
        train = data[data["date"] < last_train[-1]]
        m = _fit(train)
        p = _predict(m, test)
        t = test.assign(p=p)
        auc = roc_auc_score(t["y"], t["p"]) if t["y"].nunique() > 1 else float("nan")
        for d, g in t.groupby("date"):
            g = g.sort_values("p")
            for side, sel in (("UP", g.tail(TOP_N)), ("DOWN", g.head(TOP_N))):
                r = sel["next_ret"] * (1 if side == "UP" else -1)
                picks.append({"date": d, "side": side, "n": len(sel), "hits": int((r > 0).sum()),
                              "gross_pct": float(r.mean() * 100), "net_pct": float(r.mean() * 100 - COST_PCT)})
        qp = pd.DataFrame([x for x in picks if q0 <= x["date"] <= q1])
        rows.append({"quarter": str(q), "train_rows": len(train), "test_rows": len(t), "auc": round(auc, 4),
                     "base_up_rate": round(float(t["y"].mean()), 4),
                     "up_hit": round(qp[qp.side == "UP"].hits.sum() / qp[qp.side == "UP"].n.sum(), 4),
                     "down_hit": round(qp[qp.side == "DOWN"].hits.sum() / qp[qp.side == "DOWN"].n.sum(), 4),
                     "up_net_pct_per_call": round(qp[qp.side == "UP"].net_pct.mean(), 3),
                     "down_net_pct_per_call": round(qp[qp.side == "DOWN"].net_pct.mean(), 3)})
    pk = pd.DataFrame(picks)
    overall = {}
    for side in ("UP", "DOWN"):
        s = pk[pk.side == side]
        daily = s.set_index("date")["net_pct"]
        overall[side] = {"days": int(len(s)), "hit_rate": round(s.hits.sum() / s.n.sum(), 4),
                         "avg_gross_pct": round(s.gross_pct.mean(), 3), "avg_net_pct": round(s.net_pct.mean(), 3),
                         "t_stat_net": round(float(daily.mean() / (daily.std() / np.sqrt(len(daily)))), 2)
                         if len(daily) > 2 and daily.std() > 0 else None}
    return {"quarters": rows, "overall": overall, "cost_pct": COST_PCT, "top_n": TOP_N,
            "first_test": start, "last_test": str(dates[-1]), "model": MODEL_VERSION}


def write_walkforward_report(res: dict) -> str:
    md = [f"# Next-day model — walk-forward test ({res.get('model')})\n",
          "_For personal education and research only. Not investment advice. Paper trading only._\n",
          f"Tested {res.get('first_test')} to {res.get('last_test')}. Each quarter is predicted by a model "
          f"trained only on earlier data. Each day: top {res.get('top_n')} UP and top {res.get('top_n')} DOWN "
          f"calls among liquid NSE stocks (close ≥ ₹{MIN_PRICE:.0f}, 20-day avg traded value ≥ ₹20 cr). "
          f"Net = after {res.get('cost_pct')}% costs per call.\n",
          "## Overall\n", "| Side | Days | Hit rate | Avg gross % per call | Avg net % per call | t-stat (net) |",
          "| --- | --- | --- | --- | --- | --- |"]
    for side, o in res.get("overall", {}).items():
        md.append(f"| {side} | {o['days']} | {o['hit_rate']:.1%} | {o['avg_gross_pct']} | {o['avg_net_pct']} | "
                  f"{o['t_stat_net']} |")
    md += ["\n## By quarter\n",
           "| Quarter | AUC | Base up-rate | UP hit | DOWN hit | UP net % | DOWN net % | Train rows |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for q in res.get("quarters", []):
        md.append(f"| {q['quarter']} | {q['auc']} | {q['base_up_rate']:.1%} | {q['up_hit']:.1%} | "
                  f"{q['down_hit']:.1%} | {q['up_net_pct_per_call']} | {q['down_net_pct_per_call']} | "
                  f"{q['train_rows']:,} |")
    md.append("\nHow to read: AUC 0.50 = no skill. A hit rate only counts if it beats the base up-rate "
              "(for UP) or 1 − base (for DOWN), and the net column stays above 0.")
    text = "\n".join(md) + "\n"
    (path("reports_dir") / "model_walkforward.md").write_text(text)
    return text


def _model_file():
    p = path("cache_dir") / "model" / f"{MODEL_VERSION}.joblib"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def train_latest(con: sqlite3.Connection, df: pd.DataFrame | None = None) -> dict:
    import joblib
    df = build_features(con) if df is None else df
    train = df[df["liquid"] & df["y"].notna()]
    m = _fit(train)
    joblib.dump(m, _model_file())
    info = {"trained_through": str(train["date"].max()), "rows": int(len(train)), "model": MODEL_VERSION}
    kv_set(con, "model_info", json.dumps(info))
    return info


def _load_model(con: sqlite3.Connection, d: date):
    import joblib
    info = json.loads(kv_get(con, "model_info") or "{}")
    f = _model_file()
    stale = (not f.exists() or not info.get("trained_through")
             or date.fromisoformat(info["trained_through"]) < d - timedelta(days=7))
    if stale:
        info = train_latest(con)          # full history, retrained at most weekly
    return joblib.load(f), info


def _reasons(r: pd.Series) -> list[str]:
    def pct(x):
        return "n/a" if pd.isna(x) else f"{x * 100:+.1f}%"
    out = [f"1d {pct(r['r1'])}, 5d {pct(r['r5'])}, 20d {pct(r['r20'])}",
           f"vs SMA50 {pct(r['d_sma50'])}, vs SMA200 {pct(r['d_sma200'])}",
           f"RSI14 {r['rsi14']:.0f}, RSI2 {r['rsi2']:.0f}" if pd.notna(r["rsi14"]) else "RSI n/a",
           f"traded value {r['turn_x']:.1f}x 20d avg" if pd.notna(r["turn_x"]) else "",
           f"vs Nifty 20d {pct(r['rs20'])}", f"from 52w high {pct(r['d_hi52'])}",
           f"MACD hist {'+' if r['macd_h'] > 0 else '-'}, Bollinger %B {r['bb_b']:.2f}"
           if pd.notna(r["macd_h"]) and pd.notna(r["bb_b"]) else "",
           f"delivery {r['deliv_pct']:.0f}% ({r['deliv_x']:.1f}x 20d)" if pd.notna(r["deliv_pct"])
           and pd.notna(r["deliv_x"]) else "",
           f"regime {r['regime']}",
           ", ".join(k[2:] for k in ("c_hammer", "c_shoot", "c_bull_eng", "c_bear_eng", "c_morning", "c_evening")
                     if r.get(k) == 1)]
    return [x for x in out if x]


def make_calls(con: sqlite3.Connection, d: date, df: pd.DataFrame | None = None) -> int:
    """Write top-N UP and DOWN calls for the session after d (reference = d's close). Never overwrites."""
    ds = d.isoformat()
    nxt = next_trading_day(d).isoformat()
    if con.execute("SELECT COUNT(*) FROM daily_calls WHERE session_date=?", (nxt,)).fetchone()[0]:
        return 0
    df = build_features(con, start=(d - timedelta(days=420)).isoformat()) if df is None else df
    today = df[(df["date"] == ds) & df["liquid"]].dropna(subset=["r20", "d_sma50"])
    if today.empty:
        log(con, "warning", "model", f"no liquid rows for {ds}; no calls made")
        return 0
    m, info = _load_model(con, d)
    today = today.assign(p=_predict(m, today)).sort_values("p")
    rows = []
    for side, sel in (("UP", today.tail(TOP_N).iloc[::-1]), ("DOWN", today.head(TOP_N))):
        for rank, (_, r) in enumerate(sel.iterrows(), 1):
            prob = r["p"] if side == "UP" else 1 - r["p"]
            rows.append((nxt, r["symbol"], side, rank, round(float(prob), 4), float(r["close"]), ds,
                         json.dumps(_reasons(r)), MODEL_VERSION, info.get("trained_through")))
    con.executemany(
        "INSERT OR IGNORE INTO daily_calls(session_date, symbol, side, rank, prob, ref_close, ref_date, reasons, "
        "model, trained_through) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    log(con, "info", "model", f"{len(rows)} calls for {nxt} (model trained through {info.get('trained_through')})")
    return len(rows)


def score_calls(con: sqlite3.Connection, d: date) -> int:
    """Score calls whose session is d against d's official close (adjusted via prev_close)."""
    ds = d.isoformat()
    calls = con.execute("SELECT * FROM daily_calls WHERE session_date=? AND close IS NULL", (ds,)).fetchall()
    n = 0
    for c in calls:
        b = con.execute("SELECT close, prev_close FROM daily_bars WHERE symbol=? AND date=?",
                        (c["symbol"], ds)).fetchone()
        if not b or not b["prev_close"]:
            continue
        ret = b["close"] / b["prev_close"] - 1          # prev_close = ref close, adjusted if an ex-date
        signed = ret if c["side"] == "UP" else -ret
        con.execute("UPDATE daily_calls SET close=?, ret_pct=?, hit=?, net_pct=? WHERE id=?",
                    (b["close"], round(ret * 100, 3), int(signed > 0), round(signed * 100 - COST_PCT, 3), c["id"]))
        n += 1
    return n


def calls_scorecard(con: sqlite3.Connection) -> dict:
    out = {}
    for side in ("UP", "DOWN", "ALL"):
        where = "" if side == "ALL" else f"AND side='{side}'"
        r = con.execute(f"SELECT COUNT(*) n, SUM(hit) h, AVG(net_pct) a, COUNT(DISTINCT session_date) s "
                        f"FROM daily_calls WHERE hit IS NOT NULL {where}").fetchone()
        out[side] = {"calls": r["n"], "hits": r["h"] or 0, "sessions": r["s"],
                     "hit_rate": round((r["h"] or 0) / r["n"], 4) if r["n"] else None,
                     "avg_net_pct": round(r["a"], 3) if r["a"] is not None else None}
    return out
