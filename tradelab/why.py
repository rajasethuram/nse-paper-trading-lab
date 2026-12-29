"""The reason for each day trade in plain words.

The brain adds up 452 price formulas and 80 other facts, so there is no single reason. For each pick the strongest facts are named: first
those from futures, options, delivery and news, with the share they really had in this pick's score (day_brain.pick), then what the
prices show. Seven simple price facts explain about a third of the choice made by the formulas (measured on 2022-2026): it likes stocks
that open high and slide during the day, swing a lot, trade heavily and closed weak. If nothing stands out, that is said too.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date

import numpy as np
import pandas as pd

# fact: weight in the brain's choice (sign = direction), from research/learning_speed_and_delay_2026-12-28.md
WEIGHT = {"rose": 0.325, "close": -0.298, "swing": 0.271, "gap": 0.178, "night": 0.175, "volume": 0.164, "day": -0.091}
STANDS_OUT = 0.2                       # rank at least this far from the middle (0.5 = the most extreme of the 200)
DAYS = 60
# fact: (words when it is low, words when it is high). {v} is its value. News facts are yes or no.
WORDS = {
    "put money share": ("option traders mostly buy calls: the crowd bets on a rise ({v:.0%} of option money is in puts)", "a lot of option money is in puts ({v:.0%})"),
    "pcr": ("few puts are open against calls", "many puts are open against calls"),
    "calls added": ("few new call options", "many new call options were opened"), "puts added": ("few new put options", "many new put options were opened"),
    "puts minus calls added": ("more new calls than puts", "more new puts than calls"),
    "premium change": ("futures weakened against the stock", "futures rose faster than the stock"),
    "premium": ("futures are cheap against the stock", "futures are dear against the stock"),
    "premium vs 20d": ("futures are cheaper than usual against the stock", "futures are dearer than usual against the stock"),
    "oi change": ("futures positions were closed", "many new futures positions"), "oi vs 20d": ("fewer open futures than usual", "more open futures than usual"),
    "oi 5d": ("futures positions fell this week", "futures positions grew this week"), "iv": ("options expect a quiet day", "options expect a big move"),
    "iv vs 20d": ("options are cheaper than usual", "options are dearer than usual"),
    "futures money vs 20d": ("little futures trading", "unusually heavy futures trading"),
    "options vs futures": ("little option trading", "very heavy option trading"), "skew": ("little demand for protection", "high demand for protection"),
    "deliv%": ("only {v:.0f}% of the shares were kept, the rest was day trading", "{v:.0f}% of the shares were kept"),
    "deliv% 20d": ("for weeks only {v:.0f}% of the shares are kept, the rest is day trading", "for weeks {v:.0f}% of the shares are kept"),
    "deliv% vs 20d": ("fewer shares kept than usual", "more shares kept than usual"),
    "deliv flow 5": ("this week most shares were really sold, on falling days", "this week most shares were really bought, on rising days"),
    "deliv flow 20": ("for weeks more shares were really sold than bought", "for weeks more shares were really bought than sold"),
    "close vs vwap": ("closed below the day's average price", "closed above the day's average price"),
    "own minus alike 1d": ("did worse than similar stocks", "rose more than similar stocks"),
    "own minus alike 5d": ("did worse than similar stocks this week", "rose more than similar stocks this week"),
    "own minus industry 1d": ("did worse than its industry", "rose more than its industry"),
    "own minus industry 5d": ("did worse than its industry this week", "rose more than its industry this week"),
    "trade size": ("many small trades: mostly private traders", "large trades"), "trade size vs 20d": ("smaller trades than usual", "larger trades than usual"),
    "night results": ("", "published results after the close"), "night orders": ("", "announced an order after the close"),
    "night press": ("", "press release after the close"), "night deal": ("", "announced a deal after the close"),
    "night payout": ("", "dividend, bonus or buyback news after the close"), "night people": ("", "a change in its management"),
    "night query": ("", "the exchange asked about its price"), "day results": ("", "published results the day before"),
    "day orders": ("", "announced an order the day before"), "night meets": ("", "meets analysts"), "night count": ("", "much news since the close")}
QUIET = "yesterday's move without news"          # the strongest single fact: such a rise tends to fade the next day
FAMILIES = {"news": ("night", "day ", "news"), "options": ("put", "pcr", "calls", "iv", "options", "skew"), "futures": ("premium", "oi", "futures", "roll", "build"),
            "delivery": ("deliv", "not deliv", "signed delivery"), "others": ("own minus", "industry", "alike"), "size": ("trade", "size", "signed size")}
WORTH_SAYING = {"rose": 1.0, "swing": 2.0, "gap": 0.4, "night": 0.1, "volume": 1.2}          # smaller than this is not a reason


def facts(con: sqlite3.Connection, d: date, stocks: int = 200) -> pd.DataFrame:
    """One row per stock (the 200 most traded), from prices before d only."""
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<? ORDER BY date DESC LIMIT ?", (d.isoformat(), DAYS))]
    if len(days) < 25:
        return pd.DataFrame()
    df = pd.read_sql_query("SELECT symbol, date, open, high, low, close, volume, turnover FROM daily_bars WHERE series='EQ' AND date>=? AND date<? "
                           "AND (isin IS NULL OR isin NOT LIKE 'INF%')", con, params=[days[-1], d.isoformat()])
    keep = df.groupby("symbol")["turnover"].sum().nlargest(stocks).index
    p = {k: df[df["symbol"].isin(keep)].pivot(index="date", columns="symbol", values=k).astype(float) for k in ("open", "high", "low", "close", "volume")}
    o, h, l, c, v = (p[k] for k in ("open", "high", "low", "close", "volume"))
    ret, gap, day = c / c.shift(1) - 1, o / c.shift(1) - 1, c / o - 1
    ret, gap = ret.where(ret.abs() < .25), gap.where(gap.abs() < .25)          # a split is not a move
    return pd.DataFrame({"rose": ret.iloc[-1] * 100, "close": ((c - l) / (h - l).replace(0, np.nan)).iloc[-1], "swing": ret.tail(20).std() * 100,
                         "gap": gap.iloc[-1] * 100, "night": gap.tail(20).mean() * 100, "volume": (v / v.rolling(20, min_periods=10).mean()).iloc[-1],
                         "day": day.tail(20).mean() * 100, "slid": (c < o).tail(20).sum(), "seen": c.tail(20).notna().sum()})


def _words(fact: str, x: pd.Series) -> str:
    return {"rose": f"rose {x['rose']:.1f}% the day before", "close": "closed near its low of the day", "swing": f"swings a lot (about {x['swing']:.1f}% a day)",
            "gap": f"opened {x['gap']:.1f}% higher the day before", "night": f"often opens higher ({x['night']:+.2f}% on average)",
            "volume": f"trading was {x['volume']:.1f} times normal", "day": f"slid after the open on {int(x['slid'])} of {int(x['seen'])} days"}[fact]


def beyond_prices(found: list, most: int = 2) -> list[str]:
    """Words for the strongest facts of one pick, one per family. found: rows of [fact, share, rank, value] from day_brain.pick, strongest first."""
    out, seen = [], set()
    for name, share, r, v in found or []:
        family = next((k for k, starts in FAMILIES.items() if name.startswith(starts)), name)
        if name not in WORDS or family in seen or abs(r) < STANDS_OUT or share <= 0:
            continue
        text = WORDS[name][r > 0]
        if not text or ("{v" in text and v is None):
            continue
        out.append(text.format(v=v))
        seen.add(family)
        if len(out) == most:
            break
    return out


def reasons(con: sqlite3.Connection, d: date, symbols: list[str], most: int = 3, facts: dict | None = None) -> dict[str, str]:
    """facts: the brain's own strongest facts per stock (day_brain.pick), if it used them."""
    prices = _from_prices(con, d, symbols, most)
    out = {}
    for s in symbols:
        found, rest = (facts or {}).get(s) or [], prices[s].split("; ")
        first, rose = beyond_prices(found), [x for x in rest if x.startswith("rose ")]
        if rose and any(n == QUIET and r >= STANDS_OUT for n, _, r, _ in found):
            first, rest = [re.sub("the day before$", "the day before, but the company filed no news", rose[0]), *first], [x for x in rest if x not in rose]
        rest = [] if first and rest[:1] and rest[0].startswith(NOTHING) else rest[:max(most - len(first), 0 if first else 1)]
        text = "; ".join([*first[:most], *rest])
        out[s] = text[:1].upper() + text[1:]
    return out


NOTHING = "many small signals together"


def _from_prices(con: sqlite3.Connection, d: date, symbols: list[str], most: int) -> dict[str, str]:
    f = facts(con, d)
    out = {}
    for s in symbols:
        if f.empty or s not in f.index:
            out[s] = NOTHING
            continue
        r = (f[list(WEIGHT)].rank(pct=True) - 0.5).loc[s]
        x = f.loc[s]
        good = {k: r[k] * w for k, w in WEIGHT.items() if pd.notna(r[k]) and r[k] * np.sign(w) >= STANDS_OUT}
        good = {k: v for k, v in good.items() if x[k] >= WORTH_SAYING.get(k, -99) and not (k == "close" and x[k] > 0.35)
                and not (k == "day" and x[k] >= -0.05)}
        best = sorted(good, key=lambda k: -good[k])[:most]
        out[s] = "; ".join(_words(k, x) for k in best) if best else NOTHING + ", none stands out"
    return out
