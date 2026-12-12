"""Pattern book: learn once what usually follows each 3-candle pattern, then look it up instantly.

Each daily candle (split/bonus-adjusted) becomes a short code: body (UB up-big, US up-small, DB down-big,
DS down-small, H hammer-like long lower wick, T shooting-star long upper wick) + gap (^ gap up over the
previous high, v gap down under the previous low, - none) + volume (! high, . normal). 6 x 3 x 2 = 36 codes.
A "word" is the last 3 codes. Learning walks about 5 years of the ~300 most-traded stocks once and records,
for every word, what came next: next-day close-to-close, buy next open and sell next close, and buy next
open and hold 5 sessions net of delivery charges.

Test: words are chosen on the first 70% of dates only (count >= 100 and next-day up rate >= 5 points above
the base rate); the trades are taken on the last 30% (unseen). Pass: 5-day profit factor >= 1.10 with
>= 100 trades and better than buying every day. Overlapping holds on one stock are counted as separate trades.
The book is rebuilt at most weekly. It never places or blocks trades; if it passes, swing signals carry its
odds in their reasons. Evidence, not a promise.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from .config import path
from .data import store
from .db import kv_get, kv_set

DELIVERY_COST = 0.0023        # round trip, delivery, as a fraction (STT both sides + fees + stamp + GST)
INTRADAY_COST = 0.0005        # buy next open, sell next close (same day)
MIN_COUNT = 100
EDGE_PTS = 5.0


def encode(df: pd.DataFrame) -> pd.Series:
    """Per-day candle code. df: one symbol's adjusted bars (date, open, high, low, close, volume), oldest first.
    Uses only the day itself and the days before it."""
    o, h, l, c, v = (df[k].astype(float) for k in ("open", "high", "low", "close", "volume"))
    rng = (h - l).clip(lower=1e-9)
    avg_rng = rng.rolling(20, min_periods=10).mean()
    body = c - o
    lower = np.minimum(o, c) - l
    upper = h - np.maximum(o, c)
    big = body.abs() >= 0.6 * avg_rng
    shape = np.where(body >= 0, np.where(big, "UB", "US"), np.where(big, "DB", "DS"))
    shape = np.where((lower >= 2 * body.abs()) & (lower >= 0.4 * rng), "H", shape)
    shape = np.where((upper >= 2 * body.abs()) & (upper >= 0.4 * rng), "T", shape)
    gap = np.where(o > h.shift(1), "^", np.where(o < l.shift(1), "v", "-"))
    vol = np.where(v >= 1.5 * v.rolling(20, min_periods=10).mean().shift(1), "!", ".")
    code = pd.Series(shape, index=df.index) + gap + vol
    return code.where(avg_rng.notna())


def words(df: pd.DataFrame) -> pd.Series:
    code = encode(df)
    w = code.shift(2) + "|" + code.shift(1) + "|" + code
    return w.where(code.notna() & code.shift(1).notna() & code.shift(2).notna())


def _universe(con: sqlite3.Connection, n: int = 300) -> list[str]:
    last = store.latest_date(con)
    start = (date.fromisoformat(last) - timedelta(days=90)).isoformat()
    return [r[0] for r in con.execute(
        "SELECT symbol FROM daily_bars WHERE date>=? AND series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') "
        "GROUP BY symbol ORDER BY AVG(turnover) DESC LIMIT ?", (start, n))]


def samples(con: sqlite3.Connection, n_symbols: int = 300) -> pd.DataFrame:
    """One row per stock-day: its word and what happened next (fractions)."""
    syms = _universe(con, n_symbols)
    q = ",".join("?" * len(syms))
    raw = pd.read_sql_query(f"SELECT symbol, date, open, high, low, close, prev_close, volume FROM daily_bars "
                            f"WHERE series='EQ' AND symbol IN ({q}) ORDER BY symbol, date", con, params=syms)
    out = []
    for sym, g in raw.groupby("symbol", sort=False):
        if len(g) < 60:
            continue
        d = store.adjust(g).reset_index(drop=True)
        w = words(d)
        c, o = d["close"], d["open"]
        out.append(pd.DataFrame({
            "symbol": sym, "date": d["date"], "word": w,
            "f1": c.shift(-1) / c - 1,                                   # next day close to close
            "f1oc": c.shift(-1) / o.shift(-1) - 1 - INTRADAY_COST,      # buy next open, sell next close
            "f5": c.shift(-5) / o.shift(-1) - 1 - DELIVERY_COST,        # buy next open, hold 5 sessions
            "end": d["date"].shift(-5)}))
    s = pd.concat(out, ignore_index=True)
    return s.dropna(subset=["word"])


def stats(s: pd.DataFrame) -> pd.DataFrame:
    s = s.dropna(subset=["f1", "f5"])
    g = s.groupby("word")
    return pd.DataFrame({"n": g.size(), "up_pct": g["f1"].apply(lambda x: (x > 0).mean() * 100),
                         "avg1": g["f1"].mean() * 100, "avg1oc": g["f1oc"].mean() * 100,
                         "avg5": g["f5"].mean() * 100, "med5": g["f5"].median() * 100})


def _pf(x: np.ndarray):
    gpos, gneg = x[x > 0].sum(), -x[x < 0].sum()
    return round(float(gpos / gneg), 2) if gneg > 0 else None


def _trade_stats(x: pd.Series) -> dict:
    x = x.dropna().to_numpy()
    if not len(x):
        return {"trades": 0}
    return {"trades": int(len(x)), "win_pct": round(float((x > 0).mean() * 100), 1), "pf": _pf(x),
            "avg_pct": round(float(x.mean() * 100), 3)}


def build(con: sqlite3.Connection, n_symbols: int = 300) -> dict:
    """Learn (train part), test (unseen part), then store the full book for live lookup."""
    s = samples(con, n_symbols)
    dates = sorted(s["date"].unique())
    split = dates[int(len(dates) * 0.7)]
    train = s[s["end"].notna() & (s["end"] < split)]          # forward window fully inside the train period
    test = s[s["date"] >= split]
    st = stats(train)
    base_up = float((train["f1"].dropna() > 0).mean() * 100)
    common = st[st["n"] >= MIN_COUNT]
    bull = common[common["up_pct"] - base_up >= EDGE_PTS].sort_values("up_pct", ascending=False)
    bear = common[base_up - common["up_pct"] >= EDGE_PTS].sort_values("up_pct")
    tb = test[test["word"].isin(bull.index)]
    res = {"built_at": datetime.now().isoformat(timespec="seconds"), "from": dates[0], "to": dates[-1],
           "split_date": split, "symbols": int(s["symbol"].nunique()), "samples": int(len(s)),
           "codes": int(pd.concat([s["word"].str.split("|").str[i] for i in range(3)]).nunique()),
           "words_seen_100": int(len(common)), "base_up_pct": round(base_up, 1),
           "bullish_words": int(len(bull)), "bearish_words": int(len(bear)),
           "test": {"five_day": {"selected": _trade_stats(tb["f5"]), "base": _trade_stats(test["f5"])},
                    "one_day": {"selected": _trade_stats(tb["f1oc"]), "base": _trade_stats(test["f1oc"])}},
           "top_bullish": [{"word": w, **{k: round(float(v), 2) for k, v in r.items()}} for w, r in bull.head(10).iterrows()],
           "top_bearish": [{"word": w, **{k: round(float(v), 2) for k, v in r.items()}} for w, r in bear.head(10).iterrows()]}
    sel, base = res["test"]["five_day"]["selected"], res["test"]["five_day"]["base"]
    res["passes"] = bool(sel.get("trades", 0) >= 100 and (sel.get("pf") or 0) >= 1.10
                         and (sel.get("pf") or 0) > (base.get("pf") or 0))
    full = stats(s[s["end"].notna()])                         # live book: all completed history
    full = full[full["n"] >= 30]
    res["bullish_set"] = list(bull.index)
    book = {"meta": {k: v for k, v in res.items() if k not in ("top_bullish", "top_bearish", "bullish_set")},
            "bullish": res["bullish_set"], "base_up_pct": res["base_up_pct"],
            "words": {w: [int(r.n), round(r.up_pct, 1), round(r.avg1, 3), round(r.avg5, 3)] for w, r in full.iterrows()}}
    kv_set(con, "pattern_book", json.dumps(book))
    kv_set(con, "pattern_book_test", json.dumps({k: v for k, v in res.items() if k != "bullish_set"}))
    return res


def _book(con: sqlite3.Connection) -> dict:
    return json.loads(kv_get(con, "pattern_book") or "{}")


def lookup(con: sqlite3.Connection, symbol: str, book: dict | None = None) -> dict:
    """Today's 3-candle word for a stock and what followed it in the past."""
    book = book if book is not None else _book(con)
    if not book:
        return {"symbol": symbol, "error": "pattern book not built yet: python -m tradelab pattern-book"}
    g = pd.read_sql_query("SELECT * FROM (SELECT date, open, high, low, close, prev_close, volume FROM daily_bars "
                          "WHERE symbol=? AND series='EQ' ORDER BY date DESC LIMIT 60) ORDER BY date", con, params=[symbol])
    if len(g) < 30:
        return {"symbol": symbol, "error": "not enough history"}
    w = words(store.adjust(g)).iloc[-1]
    st = book["words"].get(w) if isinstance(w, str) else None
    meta = book.get("meta", {})
    out = {"symbol": symbol, "as_of": g["date"].iloc[-1], "word": w, "base_up_pct": book.get("base_up_pct"),
           "passed_test": bool(meta.get("passes")), "bullish_word": w in set(book.get("bullish", []))}
    if st:
        out.update({"seen": st[0], "up_pct": st[1], "avg_next_day_pct": st[2], "avg_5day_net_pct": st[3]})
    else:
        out["seen"] = 0
    return out


def maybe_rebuild(con: sqlite3.Connection, every_days: int = 7) -> dict | None:
    meta = _book(con).get("meta", {})
    built = meta.get("built_at")
    if built and datetime.fromisoformat(built) > datetime.now() - timedelta(days=every_days):
        return None
    return build(con)


def write_report(res: dict) -> str:
    t5, t1 = res["test"]["five_day"], res["test"]["one_day"]
    row = lambda name, x: (f"| {name} | {x.get('trades', 0)} | {x.get('win_pct', '')} | {x.get('pf', '')} | "  # noqa: E731
                           f"{x.get('avg_pct', '')} |")
    md = ["# Pattern book (3-candle words, daily bars)\n",
          f"{res['symbols']} stocks, {res['from']} to {res['to']}, {res['samples']:,} stock-days, {res['codes']} candle codes. "
          f"Words chosen on dates before {res['split_date']}; tested on the dates after (unseen).\n",
          f"Base: next day up {res['base_up_pct']}% of the time. Words seen 100+ times: {res['words_seen_100']}; "
          f"bullish (>= {EDGE_PTS:.0f} points above base): {res['bullish_words']}; bearish: {res['bearish_words']}.\n",
          f"**Verdict: {'PASS' if res['passes'] else 'not proven'}** (rule: 5-day profit factor >= 1.10, >= 100 trades, "
          "better than buying every day). _Evidence, not a promise._\n",
          "## Unseen period", "| Trades | Count | Win % | Profit factor | Avg % |", "| --- | --- | --- | --- | --- |",
          row("Bullish words, hold 5 days (net)", t5["selected"]), row("Every day, hold 5 days (net)", t5["base"]),
          row("Bullish words, next day open to close", t1["selected"]), row("Every day, next day open to close", t1["base"]),
          "\n## Top bullish words (learning period)", "| Word | Seen | Up next day % | Avg next day % | Avg 5-day net % |",
          "| --- | --- | --- | --- | --- |"]
    md += [f"| `{w['word']}` | {int(w['n'])} | {w['up_pct']} | {w['avg1']} | {w['avg5']} |" for w in res["top_bullish"]]
    md += ["\n## Top bearish words (learning period)", "| Word | Seen | Up next day % | Avg next day % | Avg 5-day net % |",
           "| --- | --- | --- | --- | --- |"]
    md += [f"| `{w['word']}` | {int(w['n'])} | {w['up_pct']} | {w['avg1']} | {w['avg5']} |" for w in res["top_bearish"]]
    md += ["\nCodes: UB/US up big/small body, DB/DS down big/small, H long lower wick, T long upper wick; "
           "^ gap up, v gap down, - no gap; ! high volume, . normal."]
    f = path("reports_dir") / "pattern_book.md"
    f.write_text("\n".join(md) + "\n")
    return str(f)
