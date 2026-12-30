"""The market side of the website: what goes up and down now, every stock with its chart and its figures, company news, what big traders bet on.

  market.json          every start of the server: all stocks at their newest price, indices, industries, news since the last close
  bets.json            evening and morning: futures and options, foreign and Indian funds, big single deals
  stocks.json          every evening: name, industry, value and longer figures of every stock that trades; sales and profit of the companies we have to do with
  c-00 to c-31.json    every evening: the daily prices of one year, for every stock that trades at least Rs 1 crore a day

Everything comes from NSE's public files. The website keeps these files locked like the records, because NSE's prices must not be handed on.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from pathlib import Path
from time import monotonic

import numpy as np
import pandas as pd

from . import config, fno
from .data import big_players, bhavcopy, nse_results
from .data.corp_actions import factors, fix_prev_close
from .data.nse_http import shared
from .market import previous_trading_day

API, ARCHIVE = "https://www.nseindia.com/api/", "https://nsearchives.nseindia.com/content/"
BHAV = "https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/"
BUCKETS, SHOWN_DAYS, ENOUGH = 32, 250, 1e7                     # a chart needs Rs 1 crore of trading a day
INDICES = {"NIFTY 50": "Nifty 50", "NIFTY BANK": "Bank Nifty", "NIFTY MIDCAP 100": "Middle-sized companies", "NIFTY SMALLCAP 100": "Small companies", "INDIA VIX": "Fear index"}
KINDS = {"NIFTY AUTO": "Cars", "NIFTY PRIVATE BANK": "Private banks", "NIFTY PSU BANK": "State banks", "NIFTY FINANCIAL SERVICES EX-BANK": "Lenders and insurers", "NIFTY CAPITAL MARKETS": "Exchanges and brokers",
         "NIFTY CEMENT": "Cement", "NIFTY CHEMICALS": "Chemicals", "NIFTY CONSUMER DURABLES": "Household goods", "NIFTY FMCG": "Daily goods", "NIFTY HEALTHCARE INDEX": "Health care", "NIFTY PHARMA": "Medicines",
         "NIFTY IT": "Software", "NIFTY INDIA DEFENCE": "Defence", "NIFTY INDIA TOURISM": "Travel", "NIFTY MEDIA": "Media", "NIFTY METAL": "Metals", "NIFTY OIL & GAS": "Oil and gas", "NIFTY ENERGY": "Energy",
         "NIFTY REALTY": "Property", "NIFTY INDIA RAILWAYS PSU": "Railways"}
INDUSTRY = {"Automobile and Auto Components": "Cars", "Capital Goods": "Machines", "Construction Materials": "Cement", "Consumer Durables": "Household goods", "Consumer Services": "Shops and travel",
            "Fast Moving Consumer Goods": "Daily goods", "Financial Services": "Banks and finance", "Healthcare": "Health care", "Information Technology": "Software", "Metals & Mining": "Metals",
            "Media Entertainment & Publication": "Media", "Oil Gas & Consumable Fuels": "Oil and gas", "Realty": "Property", "Telecommunication": "Telecom"}


def file(name: str) -> Path:
    p = config.ROOT / "site"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{name}.json"


def write(name: str, x) -> str:
    file(name).write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":"), default=str))
    return name


# ------------------------------------------------------------------ the market at this moment

def _api(path: str) -> dict:
    return shared().get(API + path, api=True, headers={"Referer": "https://www.nseindia.com/market-data/live-equity-market"}).json()


def snapshot(now: datetime) -> dict:
    """All stocks at NSE's newest price. NSE's own time stands with it, so an old picture is never taken for a new one."""
    every = _api("allIndices")
    at = datetime.strptime(every["timestamp"], "%d-%b-%Y %H:%M")
    rows = {r["index"]: r for r in every["data"]}
    stocks, count = {}, {}
    for side in ("advance", "decline"):
        part = _api(f"live-analysis-{side}")[side]
        count = part["count"]
        for r in part["data"]:
            if r["series"] in ("EQ", "BE") and r["lastPrice"]:
                stocks[r["symbol"]] = [r["lastPrice"], round(r["pchange"], 2), round((r.get("totalTradedValuecsv") or 0) / 1e7, 1)]
    if len(stocks) < 500:
        raise RuntimeError(f"NSE's list of all stocks is not complete: {len(stocks)}")
    line = lambda r, name: [name, r["last"], round(r["percentChange"], 2), int(r.get("advances") or 0), int(r.get("declines") or 0)]  # noqa: E731
    return {"at": at.strftime("%Y-%m-%dT%H:%M"), "open": at.date() == now.date() and "09:15" <= now.strftime("%H:%M") < "15:30", "count": [count["Advances"], count["Declines"], count["Unchange"]],
            "index": [line(rows[k], v) for k, v in INDICES.items() if k in rows], "kinds": sorted((line(rows[k], v) for k, v in KINDS.items() if k in rows), key=lambda x: -x[2]), "s": stocks}


# ------------------------------------------------------------------ what the companies told the exchange

ROUTINE = re.compile(r"trading window|newspaper|shareholders? meeting|investor meet|esop|address|share certificate|book closure|auditor|company sec|statement of dev|takeover reg|loss of|compliance", re.I)
DULL = re.compile(r"insider trading|regulation ?(?:7|29|31|74)\b|commercial paper|debenture|esg rating|reclassif|re-classif|committee|non.?convertible|loss of share|certificate under|duplicate|forfeiture|isin", re.I)
RULE = re.compile(r"^(?:general updates?|updates?)?\W*(?:the )?(?:intimation|disclosures?|update|submission)\b[^-:]{0,40}?reg(?:ulation|\.)?s? ?30.{0,230}?(?:regulations?,? ?2015|\(lodr\)[^-:]{0,25}|company|$)[,)]*(?:,? as amended)?(?:,? ?\(? ?the listing regulations ?\)?| ?\( ?listing regulations ?\))?\W*", re.I)
PLAIN = {"action(s) taken": "An authority took action or passed an order", "action(s) initiated": "An authority took action or passed an order", "pendency of": "A court case or a dispute",
         "credit rating": "Its credit rating was looked at again", "spurt in": "NSE asked why so many shares were traded", "amalgamation": "News about a merger", "acquisition": "It buys a company or a part of one",
         "commencement of": "New production has started", "capacity addition": "New capacity was added", "bagging": "It won an order", "sale or disposal": "It sells a part of its business",
         "price movement": "NSE asked about the price move", "news verification": "NSE asked whether a news report is true", "buyback": "It buys back its own shares", "granting": "News about a licence or an approval"}
WEIGHT = {"deal": 3, "orders": 3, "results": 3, "legal": 3, "payout": 3, "query": 2, "money": 2, "press": 2, "rating": 2, "routine": 2, "people": 1}


def said(text: str, subject: str) -> str:
    """One plain line out of a company's message. Empty if it says nothing."""
    t = re.sub(r"\s+", " ", text or "").strip()
    t = re.split(r"has informed the Exchange(?: about| regarding| that| of)?\b", t, maxsplit=1, flags=re.I)[-1].strip(" '\".:-")
    t = re.sub(r'^(?:a )?press release (?:dated [^"]{0,30}?)?,? ?titled "?', "", t, flags=re.I)
    t = RULE.sub("", t).strip(" '\".:-,)")
    t = re.sub(r"^(?:intimation (?:of|for|regarding)|the details of|update on)\s+", "", t, flags=re.I)
    low, plain = t.lower(), next((v for k, v in PLAIN.items() if subject.lower().startswith(k)), "")
    if len(t) < 15 or low == subject.lower() or low.startswith(("outcome of", "general update", "change in", "regulation", "sebi", "action(s)", "detailed", "disclosure", "intimation", "significant increase")):
        t = plain
    t = t.replace("w.e.f.", "from")
    if len(t) > 150:
        t = t[:150].rsplit(" ", 1)[0].rstrip(" ,;:(") + " …"
    return t[:1].upper() + t[1:]


def news(day: date, until: datetime) -> list[list]:
    """[symbol, time, text, address of the paper, weight], the newest first: everything since the close before this day."""
    from .day_facts import kind_of
    since, out, seen = datetime.combine(previous_trading_day(day), time(15, 30)), [], set()
    rows = shared().get(f"{API}corporate-announcements?index=equities&from_date={since:%d-%m-%Y}&to_date={until:%d-%m-%Y}", api=True,
                        headers={"Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"}).json()
    for x in rows:
        subject, text = x.get("desc") or "", x.get("attchmntText") or ""
        if ROUTINE.search(subject) or DULL.search(text):
            continue
        at, words = datetime.strptime(x["an_dt"], "%d-%b-%Y %H:%M:%S"), said(text, subject)
        if at < since or not words or (x["symbol"], words) in seen:
            continue
        seen.add((x["symbol"], words))
        kind, bad = kind_of(subject, text)
        paper = x.get("attchmntFile") or ""
        weight = 2 if words in PLAIN.values() else WEIGHT.get(kind, 2) + bad          # a line that says little stands behind the others
        out.append([x["symbol"], at.strftime("%Y-%m-%dT%H:%M"), words, paper if paper.startswith("https://") else "", weight])
    return sorted(out, key=lambda x: x[1], reverse=True)


def live(now: datetime) -> dict:
    """market.json"""
    x = snapshot(now)
    try:
        x["news"] = news(date.fromisoformat(x["at"][:10]), now.replace(tzinfo=None))
    except Exception as e:  # noqa: BLE001  (prices without news are better than nothing)
        x |= {"news": [], "missing": f"company news: {e}"[:300]}
    write("market", x)
    return x


def brief(x: dict) -> dict:
    """The three figures the first page shows."""
    n = x["index"][0]
    return {"at": x["at"], "open": x["open"], "nifty": n[1], "pct": n[2], "up": x["count"][0], "down": x["count"][1]}


# ------------------------------------------------------------------ every stock: name, industry, longer figures

def _lists() -> tuple[dict, dict]:
    """Company names and NSE's own industries."""
    read = lambda p, enc="utf-8": list(csv.DictReader(io.StringIO(shared().get(ARCHIVE + p).content.decode(enc, "replace"))))  # noqa: E731
    names = {r["SYMBOL"].strip(): r["NAME OF COMPANY"].strip() for r in read("equities/EQUITY_L.csv")}
    try:
        names |= {r["Symbol"].strip(): r["Underlying Asset"].strip() + " fund" for r in read("equities/eq_etfseclist.csv", "latin-1") if r["Symbol"].strip() not in names}
    except Exception:  # noqa: BLE001,S110  (only the names of funds)
        pass
    kinds = {r["Symbol"].strip(): INDUSTRY.get(r["Industry"].strip(), r["Industry"].strip()) for r in read("indices/ind_niftytotalmarket_list.csv")}
    short = lambda n: re.sub(r"\s+(?:Limited|Ltd\.?)$", "", re.sub(r"\s+", " ", n), flags=re.I)  # noqa: E731
    return {s: short(n) for s, n in names.items()}, kinds


def bucket(symbol: str) -> int:
    """In which of the 32 files the prices of a stock stand. The page works it out the same way."""
    return sum(map(ord, symbol)) % BUCKETS


def _table(con: sqlite3.Connection) -> pd.DataFrame:
    """A year of daily prices of every stock, corrected for splits and bonuses, the newest price as it is."""
    first = con.execute("SELECT MIN(date) FROM (SELECT DISTINCT date FROM daily_bars ORDER BY date DESC LIMIT ?)", (SHOWN_DAYS + 5,)).fetchone()[0]
    d = pd.read_sql_query("SELECT symbol, date, open, high, low, close, prev_close, volume, turnover FROM daily_bars WHERE date>=? AND series IN ('EQ','BE') AND close>0", con, params=[first])
    d = fix_prev_close(d.drop_duplicates(["symbol", "date"]).sort_values(["symbol", "date"]).reset_index(drop=True), factors(con))
    grow = (d["close"] / d["prev_close"]).where(d["prev_close"] > 0).fillna(1)
    level = grow.groupby(d["symbol"]).cumprod()
    fair = level / level.groupby(d["symbol"]).transform("last") * d.groupby("symbol")["close"].transform("last")
    k = fair / d["close"]
    return d.assign(open=d["open"] * k, high=d["high"] * k, low=d["low"] * k, close=fair, volume=d["volume"] / k)


def _back(x: np.ndarray, n: int) -> float | None:
    return round(float(x[-1 - n]), 2) if len(x) > n else None


def _worth(day: str) -> dict:
    """What each company is worth on the market, in crore rupees: NSE's own list of the day."""
    try:
        z = zipfile.ZipFile(io.BytesIO(shared().get(f"{BHAV}PR{date.fromisoformat(day):%d%m%y}.zip").content))
        rows = csv.reader(io.StringIO(z.read(next(n for n in z.namelist() if n.lower().startswith("mcap"))).decode("latin-1")))
        return {r[1].strip(): round(float(r[9]) / 1e7) for r in rows if len(r) > 9 and r[9].strip().replace(".", "", 1).isdigit()}
    except Exception:  # noqa: BLE001  (one figure less on the stock's page)
        return {}


def named(x) -> list[str]:
    """Every stock the records speak of: held, traded, or called up or down."""
    if isinstance(x, dict):
        return ([x["s"]] if isinstance(x.get("s"), str) else []) + [s for v in x.values() for s in named(v)]
    return [s for v in x for s in named(v)] if isinstance(x, list) else []


def firms(mine: list[str], old: dict, today: date) -> dict:
    """[quarter, sales, profit] in crore, newest first, from the companies' own filings: only for stocks we have to do with.
    A new stock is looked up at once. After that each stock is asked once a week, as soon as its next quarter can be there.
    NSE answers slowly, so after a minute the rest waits for the next evening."""
    until = monotonic() + 60

    def due(s: str) -> bool:
        return s not in old or (sum(map(ord, s)) % 5 == today.weekday() and (not old[s] or (today - date.fromisoformat(old[s][0][0])).days > 100))

    def get(s: str) -> list | None:
        if monotonic() > until:
            return None
        try:
            return [[q["quarter"], *(None if q[k] is None else round(q[k], 1 if abs(q[k]) < 100 else None) for k in ("revenue_cr", "profit_cr"))] for q in nse_results.quarterly(s) if q["profit_cr"] is not None]
        except Exception:  # noqa: BLE001  (the next evening asks again)
            return []

    ask = [s for s in mine if due(s)]
    with ThreadPoolExecutor(6) as pool:
        got = {s: q for s, q in zip(ask, pool.map(get, ask)) if q is not None}
    return {s: got.get(s) or old.get(s) or [] for s in dict.fromkeys([*old, *got])}


def stocks(con: sqlite3.Connection, records: dict | None = None, before: dict | None = None) -> list[str]:
    """stocks.json and the 32 price files. records: the website's records, before: the stocks.json of the last evening."""
    d = _table(con)
    last = d["date"].max()
    names, kinds = _lists()
    share = dict(con.execute("SELECT symbol, AVG(deliv_pct) FROM delivery WHERE date>=(SELECT MIN(date) FROM (SELECT DISTINCT date FROM delivery ORDER BY date DESC LIMIT 20)) GROUP BY symbol"))
    order, every, bars = sorted(set(kinds.values())), {}, [{} for _ in range(BUCKETS)]
    days = sorted(d["date"].unique())[-SHOWN_DAYS:]
    recent = days[-21:]
    for s, g in d.groupby("symbol", sort=True):
        if g["date"].iloc[-1] < recent[-5]:                              # no trade for a week: gone or suspended
            continue
        c, h, low, money = g["close"].to_numpy(), g["high"].to_numpy(), g["low"].to_numpy(), g["turnover"][g["date"] >= recent[0]].mean()
        swing = np.abs(np.diff(c[-21:]) / c[-21:-1]).mean() * 100 if len(c) > 10 else None
        every[s] = [names.get(s, ""), order.index(kinds[s]) if s in kinds else -1, round(float(money or 0) / 1e7, 1), round(float(c[-1]), 2), _back(c, 1), _back(c, 5), _back(c, 21), _back(c, 63),
                    _back(c, min(len(c) - 1, 249)) if len(c) >= 200 else None, round(float(h.max()), 2), round(float(low.min()), 2), round(float(c[-50:].mean()), 2) if len(c) >= 50 else None,
                    round(float(c[-200:].mean()), 2) if len(c) >= 200 else None, round(share[s]) if share.get(s) else None, round(float(swing), 1) if swing else None]
        if money and money >= ENOUGH:
            bars[bucket(s)][s] = _packed(g[g["date"] >= days[0]], days)
    worth = _worth(last)
    for s, row in every.items():
        row.append(worth.get(s))
    companies = [s for s in dict.fromkeys(named(records or {})) if s in worth and s in every]
    write("stocks", {"day": last, "kinds": order, "s": every, "firms": firms(companies, (before or {}).get("firms", {}), date.fromisoformat(last))})
    return ["stocks", *(write(f"c-{i:02d}", {"days": days, "s": b}) for i, b in enumerate(bars))]


def _packed(g: pd.DataFrame, days: list[str]) -> list:
    """[step in paise, shares per unit of volume, [number of its first day, days without a trade ...], close, open, high, low, volume].
    A close is the difference to the close before it, the others are differences to prices of their own day: small numbers, small files."""
    step = 1 if g["close"].iloc[-1] < 2000 else 20                       # a high price needs no single paise
    f = lambda col: np.rint(g[col].to_numpy() * 100 / step).astype(int)  # noqa: E731
    c, o, h, low, v = f("close"), f("open"), f("high"), f("low"), np.rint(g["volume"].fillna(0).to_numpy()).astype(int)
    size = 10 ** max(0, len(str(int(v.max() or 1))) - 4)
    at = np.searchsorted(days, g["date"].to_numpy())
    gaps = np.setdiff1d(np.arange(at[0], at[-1] + 1), at)
    return [step, size, [int(at[0]), *map(int, gaps)], *([int(x) for x in y] for y in (np.diff(c, prepend=0), o - c, h - np.maximum(o, c), np.minimum(o, c) - low, v // size))]


# ------------------------------------------------------------------ what big traders do

def _deals(con: sqlite3.Connection) -> list[list]:
    """Who bought or sold for at least Rs 5 crore in single big deals on the newest day. Somebody who bought and sold about the same is no news."""
    try:
        big_players.deals(con)
        con.commit()
    except Exception:  # noqa: BLE001,S110  (the older ones stay)
        pass
    big_players.ensure(con)
    rows = con.execute("SELECT date, symbol, client, SUM(CASE side WHEN 'BUY' THEN qty*price ELSE -qty*price END), SUM(qty*price)/SUM(qty), SUM(qty*price) FROM big_deals WHERE date=(SELECT MAX(date) FROM big_deals) GROUP BY date, symbol, client").fetchall()
    return [[s, who.title(), round(net / 1e7), round(px, 2), d] for d, s, who, net, px, money in sorted(rows, key=lambda r: -abs(r[3])) if abs(net) >= max(5e7, money * .6)][:15]


GROUPS = {"FII": "Foreign funds", "DII": "Indian funds", "Pro": "Brokers' own money", "Client": "Private people"}


def bets(con: sqlite3.Connection) -> list[str]:
    """bets.json: futures and options, funds and big deals. A part whose file NSE has not published yet stays empty."""
    out: dict = {"day": "", "new": {}, "who": [], "cash": []}
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM fo_facts ORDER BY date DESC LIMIT 2")] if con.execute("SELECT 1 FROM sqlite_master WHERE name='fo_facts'").fetchone() else []
    if days:
        rows = con.execute("SELECT f.symbol, f.foi, f.fdoi, b.close, b.prev_close, f.coi, f.poi FROM fo_facts f JOIN daily_bars b ON b.symbol=f.symbol AND b.date=f.date AND b.series='EQ' WHERE f.date=? AND b.prev_close>0", (days[0],)).fetchall()
        what: dict[str, list] = {"up_more": [], "down_more": [], "up_less": [], "down_less": []}
        for s, oi, more, c, p, calls, puts in rows:
            if not oi or not oi - (more or 0) or abs(c / p - 1) > 0.21:
                continue
            grown, move = round(more / (oi - more) * 100, 1), round((c / p - 1) * 100, 2)
            if move and grown:
                what[("up" if move > 0 else "down") + ("_more" if grown > 0 else "_less")].append([s, move, grown, round(puts / calls, 2) if calls else None])
        out |= {"day": days[0], "new": {k: sorted(v, key=lambda x: -abs(x[2]))[:8] for k, v in what.items()}, "sizes": {k: len(v) for k, v in what.items()}}
    for name, get in (("who", _who), ("cash", _cash), ("deals", _deals), ("options", _options)):
        try:
            out[name] = get(con)
        except Exception:  # noqa: BLE001,S110  (not published yet)
            pass
    return [write("bets", out)]


def _options(con: sqlite3.Connection) -> list[list]:
    """Options on the two big indices: puts for each 100 calls, the next day they end, and the price at which their sellers keep the most."""
    d = date.fromisoformat(con.execute("SELECT MAX(date) FROM fo_facts").fetchone()[0])
    x = bhavcopy.load_fo(d)
    out = []
    for code, name in (("NIFTY", "Nifty 50"), ("BANKNIFTY", "Bank Nifty")):
        g = x[(x["underlying"] == code) & x["option_type"].isin(["CE", "PE"]) & (x["expiry"] > d.isoformat())]
        calls, end = g.loc[g["option_type"] == "CE", "oi"].sum(), g["expiry"].min()
        if calls:
            out.append([name, round(g.loc[g["option_type"] == "PE", "oi"].sum() / calls * 100), end, fno.max_pain(g.loc[g["expiry"] == end, ["strike", "option_type", "oi"]]), d.isoformat()])
    return out


def _who(con: sqlite3.Connection) -> list[list]:
    """Who holds how many index futures that win when Nifty rises, and how many that win when it falls."""
    last = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()[0]
    big_players.participant_oi(con, date.fromisoformat(last))
    con.commit()
    rows = con.execute("SELECT client, fut_idx_long, fut_idx_short, date FROM participant_oi WHERE date=(SELECT MAX(date) FROM participant_oi)").fetchall()
    return [[GROUPS[c], up, down, d] for c, up, down, d in sorted(rows, key=lambda r: list(GROUPS).index(r[0]))]


def _cash(con: sqlite3.Connection) -> list[list]:
    """Shares bought and sold that day by foreign and Indian funds, in crore rupees."""
    big_players.fii_dii(con)
    con.commit()
    return [["Foreign funds" if r[1].startswith("FII") else "Indian funds", round(r[2]), r[0]] for r in con.execute("SELECT date, category, net FROM fii_dii ORDER BY date DESC, category DESC LIMIT 10")]


def newest(con: sqlite3.Connection) -> str:
    """The newest day of the prices and of the delivery file: when it changes, the figures of all stocks are worked out again."""
    return " ".join(con.execute(f"SELECT COALESCE(MAX(date), '') FROM {t}").fetchone()[0] for t in ("daily_bars", "delivery"))
