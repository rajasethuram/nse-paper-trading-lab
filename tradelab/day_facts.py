"""What prices alone do not show: 80 facts from futures and options, delivery, trade sizes, industry, look-alike stocks and company news.

The day-trade brain (day_brain.py) adds them to its 452 price formulas. Stocks with futures and options get their own weights.
Everything is known before the market opens: NSE's files of the day before (futures and options about 19:00-20:00, delivery before
midnight) and the companies' own announcements up to 09:00. One code for the 7-year test and for the live day (`table`).

Prices and share counts are compared on the scale of the same day. Mixing them with prices corrected for LATER splits would let the
test see the future (that mistake was made and found: research/new_facts_2026-12-29.md).
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .data import bhavcopy, store
from .db import log

FO = ["oi change", "oi vs 20d", "premium", "premium change", "premium vs 20d", "roll", "iv", "iv change", "iv vs 20d", "iv vs real", "pcr",
      "pcr change", "pcr vs 20d", "calls added", "puts added", "puts minus calls added", "put money share", "options vs futures", "skew",
      "skew change", "build-up", "build-up 5", "futures vs cash", "futures money vs 20d", "oi 5d"]
DELIVERY = ["deliv%", "deliv% vs 20d", "delivered vs 20d", "deliv% 5 vs 60", "signed delivery", "deliv% 20d", "not delivered vs 20d",
            "close vs vwap", "close vs vwap 5d", "close vs delivered vwap 20", "deliv flow 5", "deliv flow 20", "move x low delivery"]
SIZE = ["trade size vs 20d", "trades vs 20d", "size 5 vs 60", "signed size", "trade size", "size flow 10"]
INDUSTRY = ["industry 1d", "industry 5d", "industry 20d", "own minus industry 1d", "own minus industry 5d", "own minus industry 20d",
            "industry day part 20", "own minus industry day part"]
ALIKE = ["alike 1d", "alike 5d", "alike 20d", "alike day part", "own minus alike 1d", "own minus alike 5d", "own minus alike 20d"]
KINDS = {"results": r"financial result|outcome of board|integrated filing|quarterly", "orders": r"bagging|awarding of order|receiving of order|order\(s\)/contract",
         "press": r"press release", "meets": r"analyst|investor meet|con\. call|investor presentation",
         "people": r"resign|change in director|change in management|cessation|appointment|demise|retire|change in company sec",
         "legal": r"action\(s\)|litigation|insolvency|default|disruption|strike|suspension|penalt",
         "money": r"allotment|issue of sec|institutional placement|preferential|rights issue|raising of fund",
         "payout": r"dividend|bonus|buyback|buy back|split|sub-division|record date|book closure", "rating": r"credit rating",
         "deal": r"acquisition|amalgamation|merger|scheme of arr|agreement|memorandum|sale or disposal|joint venture|tie up",
         "query": r"spurt|price movement|verification|clarification"}
ORDER_TEXT = re.compile(r"(?:receiv|bag|secur|award|win|won)\w* .{0,60}(?:order|contract|letter of (?:intent|award))")
BAD_TEXT = re.compile(r"fraud|penalt|show cause|default|search (?:and|&) seiz|raid|fire |downgrad|summon|tax demand")
NEWS = [f"night {k}" for k in KINDS] + ["night bad words", "night count", "day news", "day results", "day orders", "news last 5 days",
                                        "yesterday's move with news", "yesterday's move without news", "move x night news", "move x results"]
NAMES = FO + DELIVERY + SIZE + INDUSTRY + ALIKE + NEWS

UNIVERSE, MARKET = 300, 200                       # the brain's ranking list; the stocks whose average is "the market"
FO_COLS = ["s1", "f2", "foi", "fdoi", "fval", "dte", "coi", "poi", "cdoi", "pdoi", "cval", "pval", "straddle", "atm_gap", "pwing", "cwing"]
PRICE_DAYS, DELIVERY_DAYS, FO_DAYS, NEWS_DAYS, ALIKE_DAYS = 160, 62, 26, 7, 125
MANY = 100                                        # a file with fewer stocks than this is not complete
ALLOWED = "what brokers allow"
SCHEMA = f"""CREATE TABLE IF NOT EXISTS fo_facts (date TEXT NOT NULL, symbol TEXT NOT NULL, {' REAL, '.join(FO_COLS)} REAL, PRIMARY KEY (date, symbol));
CREATE TABLE IF NOT EXISTS announcements (at TEXT NOT NULL, symbol TEXT NOT NULL, kind TEXT NOT NULL, bad INTEGER, subject TEXT,
  PRIMARY KEY (at, symbol, kind));
CREATE TABLE IF NOT EXISTS limits (date TEXT NOT NULL, symbol TEXT NOT NULL, band REAL, watch TEXT NOT NULL, PRIMARY KEY (date, symbol));"""


@lru_cache(1)
def industry() -> dict[str, str]:
    return json.loads(Path(__file__).with_name("industry.json").read_text())


# ------------------------------------------------------------------ NSE's futures and options file -> one row per stock

def read_fo(blob: bytes) -> pd.DataFrame:
    """Stock futures and options from either file format (the old one was used until July 2024)."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    d = pd.read_csv(z.open(next(n for n in z.namelist() if n.lower().endswith(".csv"))), low_memory=False)
    d.columns = [c.strip() for c in d.columns]
    if "INSTRUMENT" in d:
        d = d[d["INSTRUMENT"].isin(["FUTSTK", "OPTSTK"])]
        return pd.DataFrame({"s": d["SYMBOL"].str.strip(), "fut": d["INSTRUMENT"] == "FUTSTK", "k": d["STRIKE_PR"], "cp": d["OPTION_TYP"],
                             "exp": pd.to_datetime(d["EXPIRY_DT"], format="mixed", dayfirst=True), "c": d["CLOSE"], "st": d["SETTLE_PR"],
                             "val": d["VAL_INLAKH"] * 1e5, "oi": d["OPEN_INT"], "doi": d["CHG_IN_OI"]})
    d = d[d["FinInstrmTp"].isin(["STF", "STO"])]
    return pd.DataFrame({"s": d["TckrSymb"].str.strip(), "fut": d["FinInstrmTp"] == "STF", "k": d["StrkPric"], "cp": d["OptnTp"],
                         "exp": pd.to_datetime(d["XpryDt"]), "c": d["ClsPric"], "st": d["SttlmPric"], "val": d["TtlTrfVal"],
                         "oi": d["OpnIntrst"], "doi": d["ChngInOpnIntrst"]})


def fo_day(blob: bytes, d: date) -> pd.DataFrame:
    x = read_fo(blob)
    f, o = x[x["fut"]].sort_values("exp"), x[~x["fut"]]
    g, nth = f.groupby("s"), f.groupby("s").cumcount()
    a = pd.DataFrame({"s1": g["st"].first(), "f2": f[nth == 1].set_index("s")["st"], "foi": g["oi"].sum(), "fdoi": g["doi"].sum(),
                      "fval": g["val"].sum(), "dte": (g["exp"].first() - pd.Timestamp(d)).dt.days})
    for cp, p in (("CE", "c"), ("PE", "p")):
        q = o[o["cp"] == cp].groupby("s")
        a[p + "oi"], a["cdoi" if p == "c" else "pdoi"], a[p + "val"] = q["oi"].sum(), q["doi"].sum(), q["val"].sum()
    near = o[o["exp"] == o.groupby("s")["exp"].transform("min")]
    p = near.pivot_table(index=["s", "k"], columns="cp", values="c", aggfunc="first").reset_index()
    if {"CE", "PE"} <= set(p.columns):
        p["f"] = p["s"].map(a["s1"])
        p = p[p["f"] > 0]
        p["m"] = (p["k"] / p["f"] - 1).abs()
        q = p.sort_values("m").groupby("s").first()
        a["straddle"], a["atm_gap"] = (q["CE"] + q["PE"]) / q["f"], q["m"]
        lo = p[(p["k"] < p["f"] * .97) & (p["k"] > p["f"] * .85)].sort_values("k").groupby("s").tail(1).set_index("s")
        hi = p[(p["k"] > p["f"] * 1.03) & (p["k"] < p["f"] * 1.15)].sort_values("k", ascending=False).groupby("s").tail(1).set_index("s")
        a["pwing"], a["cwing"] = lo["PE"] / lo["f"], hi["CE"] / hi["f"]
    a = a.reindex(columns=FO_COLS).astype(float).rename_axis("symbol").reset_index()
    a.insert(0, "date", d.isoformat())
    return a


def fo_blob(d: date) -> bytes:
    from .config import settings
    try:
        return bhavcopy._fetch(settings()["data"]["bhavcopy_fo_url"].format(yyyymmdd=f"{d:%Y%m%d}"), bhavcopy._cache("fo", d, "zip"))
    except bhavcopy.NotPublished:
        if d >= date(2024, 7, 9):
            raise
    url = bhavcopy.LEGACY_FO_URL.format(yyyy=d.year, mon=f"{d:%b}".upper(), dd=f"{d:%d}")
    return bhavcopy._fetch(url, bhavcopy._cache("foold", d, "zip"))


# ------------------------------------------------------------------ company announcements

def kind_of(subject: str, text: str) -> tuple[str, int]:
    s, t = subject.lower(), text.lower()[:220]
    k = next((k for k, p in KINDS.items() if re.search(p, s)), "routine")
    if k in ("press", "routine") and ORDER_TEXT.search(t):
        k = "orders"
    return k, int(k != "routine" and bool(BAD_TEXT.search(t)))


def save_news(con: sqlite3.Connection, rows: list[tuple]) -> int:
    """rows: (symbol, '28-Dec-2026 18:07:40', subject, text)."""
    out = []
    for s, at, subject, text in rows:
        try:
            when = datetime.strptime(at or "", "%d-%b-%Y %H:%M:%S").isoformat(sep=" ")
        except ValueError:
            continue
        if s:
            k, bad = kind_of(subject or "", text or "")
            out.append((when, s, k, bad, (subject or "")[:80]))
    con.executemany("INSERT OR REPLACE INTO announcements(at, symbol, kind, bad, subject) VALUES (?,?,?,?,?)", out)
    return len(out)


def fetch_news(con: sqlite3.Connection, first: date, last: date) -> int:
    from .data.nse_http import shared
    n = 0
    while first <= last:
        to = min(first + timedelta(days=3), last)
        r = shared().get(f"https://www.nseindia.com/api/corporate-announcements?index=equities&from_date={first:%d-%m-%Y}&to_date={to:%d-%m-%Y}",
                         api=True, headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
        got = r.json() if r.status_code == 200 else None
        if not isinstance(got, list):
            raise RuntimeError(f"announcements {first} to {to}: status {r.status_code}")
        n += save_news(con, [(x.get("symbol"), x.get("an_dt"), x.get("desc"), (x.get("attchmntText") or "")[:220]) for x in got])
        first = to + timedelta(days=1)
    return n


# ------------------------------------------------------------------ loading

def prepare(con: sqlite3.Connection, days: list[str], upcoming: date, fetch: bool = True, everything: bool = False) -> dict:
    """Get what is missing for the newest sessions (everything: for all days, before a training). Returns what is still missing;
    the brain then uses prices only (futures, delivery) or the last list it has (what brokers allow)."""
    con.executescript(SCHEMA)
    out = {}
    for name, table, need, load, save in (
            ("futures and options", "fo_facts", FO_DAYS, lambda d: fo_day(fo_blob(d), d),
             lambda x: store._upsert(con, "fo_facts", ["date", "symbol", *FO_COLS], x)),
            ("delivery", "delivery", DELIVERY_DAYS, bhavcopy.load_delivery, lambda x: store.save_delivery(con, x)),
            (ALLOWED, "limits", 1, bhavcopy.load_limits, lambda x: store._upsert(con, "limits", ["date", "symbol", "band", "watch"], x))):
        want = days if everything else days[-need:]
        if name == ALLOWED:                                      # NSE's archive of these lists starts later
            want = [x for x in want if x >= bhavcopy.FIRST_BAND.isoformat()]
        need = len(want)
        if not want:
            continue
        have = {r[0] for r in con.execute(f"SELECT date FROM {table} WHERE date>=? GROUP BY date HAVING COUNT(*)>=?", (want[0], MANY))}
        with ThreadPoolExecutor(4) as pool:                      # files are read side by side, stored one after the other
            jobs = [(x, pool.submit(load, date.fromisoformat(x))) for x in want if x not in have] if fetch else []
            while jobs:
                x, job = jobs.pop(0)
                try:
                    if save(job.result()) >= MANY:
                        have.add(x)
                except Exception as exc:  # noqa: BLE001
                    log(con, "warning", "data", f"{name} for {x} missing: {exc!r}"[:200])
                con.commit()
        if want[-1] not in have or len(have) < 0.9 * need:
            out[name] = f"{len(have)} of {need} sessions" + ("" if want[-1] in have else f", {want[-1]} is missing")
    if fetch:
        try:
            start, have = days[0 if everything else -NEWS_DAYS], con.execute("SELECT MIN(at), MAX(at) FROM announcements").fetchone()
            if have[0] and have[0][:10] <= start:                 # the rest is here already: only what came since
                start = max(start, have[1][:10])
            fetch_news(con, date.fromisoformat(start), upcoming)
        except Exception as exc:  # noqa: BLE001
            log(con, "warning", "data", f"announcements missing: {exc!r}"[:200])
    n = con.execute("SELECT COUNT(*) FROM announcements WHERE at>=?", (days[-1],)).fetchone()[0]
    if n < 20:
        out["news"] = f"only {n} announcements since {days[-1]}"
    con.commit()
    return out


def refused(con: sqlite3.Connection, first: str, last: str) -> pd.DataFrame:
    """date, symbol, why: stocks that brokers do not let us sell short on the session after `date`, by NSE's lists of that evening. Brokers refuse
    same-day (MIS) orders in stocks on a watch list (GSM, ASM, ESM; stocks with futures are fine in stage 1 of the short-term list), with a price
    limit of 5% or less, and in delivery-only stocks."""
    x = pd.read_sql_query("SELECT l.*, f.foi FROM limits l LEFT JOIN fo_facts f ON f.date=l.date AND f.symbol=l.symbol AND f.foi>0 "
                          "WHERE l.date BETWEEN ? AND ?", con, params=[first, last])
    x["band"] = x["band"].astype(float)
    watched = (x["watch"] != "") & ~((x["watch"] == "short-term ASM 1") & x["foi"].notna())
    x["why"] = np.where(watched, "on NSE's watch list (" + x["watch"] + ")",
                        np.where(x["band"] == 0, "delivery only", "price limit " + x["band"].map("{:g}%".format)))
    return x.loc[watched | (x["band"] < 10), ["date", "symbol", "why"]]


def _wide(con: sqlite3.Connection, table: str, fields: list[str], days: list[str], cols: list[str], where: str = "") -> dict[str, pd.DataFrame]:
    df = pd.read_sql_query(f"SELECT date, symbol, {', '.join(fields)} FROM {table} WHERE date>=? {where}", con, params=[days[0]])
    df = df[df["symbol"].isin(set(cols))]
    df[fields] = df[fields].astype(float)
    return {f: df.pivot(index="date", columns="symbol", values=f).reindex(index=days, columns=cols) for f in fields}


def number(x) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 5)


# ------------------------------------------------------------------ the facts

def _others(x: pd.DataFrame, ok: pd.DataFrame, group: np.ndarray) -> pd.DataFrame:
    """Average of the OTHER liquid stocks of the same industry (at least 3 of them)."""
    v, w = x.where(ok).to_numpy(), np.full(x.shape, np.nan)
    for k in set(group) - {""}:
        q = v[:, group == k]
        has = np.isfinite(q)
        n = has.sum(1, keepdims=True) - has
        with np.errstate(invalid="ignore", divide="ignore"):
            w[:, group == k] = np.where(n >= 3, (np.nansum(q, 1, keepdims=True) - np.nan_to_num(q)) / n, np.nan)
    return pd.DataFrame(w, index=x.index, columns=x.columns)


def _alike(ex: np.ndarray, ok: np.ndarray, sources: list[np.ndarray], last_only: bool) -> list[np.ndarray]:
    """Average of the 10 stocks that moved most alike in the 125 sessions before. Chosen anew every day, in the test as in the live day."""
    out, m = [np.full(ex.shape, np.nan) for _ in sources], np.where(ok, ex, np.nan)
    n = len(ex)
    for a in [n - 1] if last_only else range(ALIKE_DAYS, n):
        if a < ALIKE_DAYS:
            break
        w = m[a - ALIKE_DAYS:a]
        k = np.flatnonzero(np.isfinite(w).sum(0) >= .64 * ALIKE_DAYS)
        if len(k) < 30:
            continue
        q = np.nan_to_num(w[:, k]).astype("float32")
        q = (q - q.mean(0)) / (q.std(0) + 1e-9)
        c = q.T @ q / len(q)
        np.fill_diagonal(c, -9)
        top = np.argpartition(-c, 10, axis=1)[:, :10]
        for x, s in zip(out, sources):
            x[a, k] = np.nan_to_num(s[a, k])[top].mean(1)
    return out


def price_facts(con: sqlite3.Connection, p: dict, rank: pd.DataFrame, last_only: bool = False) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(facts known at each close, liquid stocks, move against the market, has futures and options)."""
    days, cols = list(rank.index), list(rank.columns)
    raw = _wide(con, "daily_bars", ["close", "volume", "turnover", "trades"], days, cols, "AND series='EQ'")
    dl = _wide(con, "delivery", ["deliv_qty", "deliv_pct"], days, cols)
    f = _wide(con, "fo_facts", FO_COLS, days, cols)
    c, o, rc = p["close"], p["open"], raw["close"]
    k = c / rc                                                                   # the day's own scale: today's price unit against the panel's
    r, it = np.log(c / c.shift(1)).clip(-.25, .25), np.log(c / o).clip(-.2, .2)
    mean = lambda x, n: x.rolling(n, min_periods=max(3, int(n * .6))).mean()  # noqa: E731
    ok, top = rank <= UNIVERSE, rank.shift(1) <= MARKET
    ex, exday = r.sub(r.where(top).mean(axis=1), axis=0), it.sub(it.where(top).mean(axis=1), axis=0)
    e5, e20, sg = ex.rolling(5, min_periods=4).sum(), ex.rolling(20, min_periods=14).sum(), np.sign(r)

    oi, tot, pcr = f["foi"] / k, f["coi"] + f["poi"], f["poi"] / f["coi"]
    prem = f["s1"] / rc - 1
    prem = prem.where(prem.abs() < .05)
    iv = f["straddle"].where(f["atm_gap"] < .03) / np.sqrt(f["dte"].clip(lower=.7) + .5)
    do, skew, money = (f["fdoi"] / f["foi"]).clip(-1, 1), f["pwing"] - f["cwing"], f["pval"] + f["cval"]
    build = r * do
    x = dict(zip(FO, [do, oi / mean(oi, 20), prem, prem - prem.shift(1), prem - mean(prem, 20), f["f2"] / f["s1"] - 1, iv, iv / iv.shift(1) - 1,
                      iv / mean(iv, 20) - 1, iv / r.rolling(20, min_periods=12).std(), pcr, pcr / pcr.shift(1) - 1, pcr / mean(pcr, 20) - 1,
                      f["cdoi"] / tot, f["pdoi"] / tot, (f["pdoi"] - f["cdoi"]) / tot, f["pval"] / money, money / f["fval"], skew, skew.diff(),
                      build, build.rolling(5, min_periods=3).sum(), f["fval"] / raw["turnover"], f["fval"] / mean(f["fval"], 20), oi / oi.shift(5) - 1]))

    dq, dp, av = dl["deliv_qty"] / k, dl["deliv_pct"], raw["turnover"] / raw["volume"]
    rest, rel, cv = (raw["volume"] / k - dq).clip(lower=0), dq / mean(dq, 20), rc / av - 1
    x |= dict(zip(DELIVERY, [dp, dp / mean(dp, 20), rel, mean(dp, 5) - mean(dp, 60), sg * rel, mean(dp, 20), rest / mean(rest, 20), cv, mean(cv, 5),
                             c / (mean(av * k * dq, 20) / mean(dq, 20)) - 1, mean(sg * dq, 5) / mean(dq, 5), mean(sg * dq, 20) / mean(dq, 20),
                             ex * (dp / mean(dp, 20) - 1)]))
    sz, nt = raw["turnover"] / raw["trades"].where(raw["trades"] > 0), raw["trades"].where(raw["trades"] > 0)
    big = sz / mean(sz, 20) - 1
    x |= dict(zip(SIZE, [big, nt / mean(nt, 20), mean(sz, 5) / mean(sz, 60), sg * big, sz, mean(ex * big, 10)]))

    ind, d20 = np.array([industry().get(s, "") for s in cols]), mean(it, 20)
    i1, i5, i20, iday = (_others(v, ok, ind) for v in (ex, e5, e20, d20))
    x |= dict(zip(INDUSTRY, [i1, i5, i20, ex - i1, e5 - i5, e20 - i20, iday, d20 - iday]))
    al = [pd.DataFrame(v, index=c.index, columns=c.columns) for v in _alike(ex.to_numpy(), ok.to_numpy(), [v.to_numpy() for v in (ex, e5, e20, mean(exday, 20))], last_only)]
    x |= dict(zip(ALIKE, [*al, ex - al[0], e5 - al[1], e20 - al[2]]))
    return x, ok, ex, f["foi"].notna()


def news_facts(con: sqlite3.Connection, days: list[str], cols: list[str], upcoming: str | None, move: np.ndarray, base: np.ndarray) -> dict[str, np.ndarray]:
    """Facts known at 09:00 of each day. days[i] or the upcoming day = row i. move: yesterday's rank against the market. base: liquid stocks."""
    every = days + [upcoming] if upcoming else days
    n = pd.read_sql_query("SELECT at, symbol, kind, bad FROM announcements WHERE at>=?", con, params=[days[0]])
    at, col = pd.to_datetime(n["at"]).to_numpy(), n["symbol"].map({s: i for i, s in enumerate(cols)})
    opens = (pd.to_datetime(pd.Series(every)) + pd.Timedelta(hours=9)).to_numpy()
    closed = (pd.to_datetime(pd.Series([days[0], *every[:-1]])) + pd.Timedelta(hours=15, minutes=30)).to_numpy()
    row = np.searchsorted(opens, at)
    use = col.notna().to_numpy() & (row < len(every)) & (row > 0)
    row, col, kind, bad = row[use], col[use].astype(int).to_numpy(), n["kind"].to_numpy()[use], n["bad"].to_numpy()[use] > 0
    night, real = at[use] > closed[row], kind != "routine"

    def put(mask):
        z = np.zeros((len(every), len(cols)), "float32")
        np.add.at(z, (row[mask], col[mask]), 1)
        return z
    has = lambda mask: np.minimum(put(mask), 1)  # noqa: E731
    back = lambda z: np.vstack([np.zeros((1, z.shape[1]), "float32"), z[:-1]])  # noqa: E731
    f = {f"night {k}": has(night & (kind == k)) for k in KINDS}
    f["night bad words"], f["night count"] = has(night & bad), np.log1p(put(night & real))
    f["day news"], f["day results"], f["day orders"] = has(~night & real), has(~night & (kind == "results")), has(~night & (kind == "orders"))
    run = np.cumsum(np.minimum(put(real), 3), 0)
    f["news last 5 days"] = np.log1p(run - np.vstack([np.zeros((5, run.shape[1]), "float32"), run[:-5]])[:len(run)])
    some = has(night & real)
    w = np.maximum(f["day news"], back(some))
    f["yesterday's move with news"], f["yesterday's move without news"] = move * w, move * (1 - w)
    f["move x night news"], f["move x results"] = move * some, move * np.maximum(f["day results"], back(f["night results"]))
    out = {}
    for name in NEWS:
        z = np.where(base, f[name], np.nan)
        cnt = np.isfinite(z).sum(1, keepdims=True)
        out[name] = np.nan_to_num(z - np.nansum(z, 1, keepdims=True) / np.maximum(cnt, 1))
    return out


def table(con: sqlite3.Connection, p: dict, rank: pd.DataFrame, upcoming: str | None = None, last_only: bool = False):
    """(facts {name: rows x stocks}, futures-and-options stocks, plain values). Row i is known before days[i] opens; with `upcoming`
    there is one more row for that day. Ranks go from -0.5 to 0.5 among the 300 most traded; 0 = unknown."""
    if last_only:                                                                # the live day needs only the newest sessions
        p, rank = {k: v.iloc[-PRICE_DAYS:] for k, v in p.items()}, rank.iloc[-PRICE_DAYS:]
    x, ok, ex, fo = price_facts(con, p, rank, last_only)
    days, n = list(rank.index), len(rank) + bool(upcoming)

    def known(v, none):                                                          # a value of day i-1 belongs to row i
        return np.vstack([np.full((1, v.shape[1]), none, v.dtype), v])[:n]
    ranks = lambda v: known(np.nan_to_num(v.replace([np.inf, -np.inf], np.nan).where(ok).rank(axis=1, pct=True).to_numpy("float32") - 0.5), 0)  # noqa: E731
    out = {name: ranks(x[name]) for name in NAMES[:-len(NEWS)]}
    base = known(ok.to_numpy(), False)
    out |= news_facts(con, days, list(rank.columns), upcoming, ranks(ex), base)
    return out, known(fo.to_numpy(), False), {k: v.iloc[-1] for k, v in x.items()}
