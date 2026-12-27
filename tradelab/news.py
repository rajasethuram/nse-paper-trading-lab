"""Morning news scan (07:00): overnight headlines, expert tips and company filings -> today's watch list.

Sources (public, read once a morning - personal use; full article text is read for analysis only, never stored
or republished: only the score, target and one short matching sentence are kept):
  - Economic Times markets / stocks RSS, Mint markets RSS (fresh; Moneycontrol RSS stopped updating in 2024)
  - NSE corporate announcements filed since the last close (all companies)
  - NSE pre-open (09:00-09:08): indicative opening price and gap per F&O stock (run after 09:08)

Each stock gets a score: +1 per bullish headline/tip/filing, -1 per bearish one. Expert tips are kept
separately. Every evening the scan is checked against what the stock actually did that day, per source,
so we learn whose tips work - most published tips are close to a coin flip, so nothing is trusted blindly.
Paper trading only.
"""
from __future__ import annotations

import html
import json
import re
import sqlite3
from datetime import date, datetime, timedelta

import httpx

from .config import path
from .db import log

FEEDS = {
    "ET stocks": "https://economictimes.indiatimes.com/markets/stocks/news/rssfeeds/2146842.cms",
    "ET markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "Mint markets": "https://www.livemint.com/rss/markets",
}
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130 Safari/537.36"}
EQUITY_LIST = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
PREOPEN = "https://www.nseindia.com/api/market-data-pre-open?key=FO"

BULL = r"\b(buy|accumulate|outperform|overweight|upgrade[sd]?|target (?:raised|hiked)|bags?|wins?|secures?|order|" \
       r"beats?|surges?|jumps?|soars?|rall(?:y|ies)|record high|approval|approves|stake (?:buy|hike)|bonus|" \
       r"buyback|top gainers?|strong (?:results|growth)|profit (?:rises|jumps|up))\b"
BEAR = r"\b(sell|reduce|underperform|underweight|downgrade[sd]?|target cut|cuts? target|misses?|falls?|" \
       r"plunges?|slumps?|tanks?|crash(?:es)?|penalty|probe|raid|resigns?|resignation|default|pledge|" \
       r"top losers?|weak (?:results|growth)|profit (?:falls|drops|down)|loss widens)\b"
TIP = r"\b(stocks? to (?:buy|sell)|buy or sell|recommends?|target price|top picks?|technical picks?)\b"
ALIASES = {"airtel": "BHARTIARTL", "bharti airtel": "BHARTIARTL", "sbi": "SBIN", "state bank": "SBIN",
           "l&t": "LT", "larsen": "LT", "hul": "HINDUNILVR", "ril": "RELIANCE", "reliance industries": "RELIANCE",
           "infosys": "INFY", "m&m": "M&M", "mahindra & mahindra": "M&M", "tcs": "TCS", "hdfc bank": "HDFCBANK",
           "icici bank": "ICICIBANK", "axis bank": "AXISBANK", "kotak": "KOTAKBANK", "zomato": "ETERNAL",
           "eternal": "ETERNAL", "paytm": "PAYTM", "nykaa": "NYKAA", "bajaj finance": "BAJFINANCE",
           "maruti": "MARUTI", "ongc": "ONGC", "ntpc": "NTPC", "coal india": "COALINDIA", "itc": "ITC",
           "wipro": "WIPRO", "hcl tech": "HCLTECH", "tech mahindra": "TECHM", "sun pharma": "SUNPHARMA",
           "tata steel": "TATASTEEL", "jsw steel": "JSWSTEEL", "adani ports": "ADANIPORTS", "titan": "TITAN",
           "asian paints": "ASIANPAINT", "ultratech": "ULTRACEMCO", "bel": "BEL", "hal": "HAL", "irfc": "IRFC",
           "indigo": "INDIGO", "interglobe": "INDIGO", "vedanta": "VEDL", "hindalco": "HINDALCO"}
SCHEMA = """CREATE TABLE IF NOT EXISTS morning_news (
  session_date TEXT NOT NULL, symbol TEXT NOT NULL, score REAL, mentions INTEGER, tips TEXT, headlines TEXT,
  filings TEXT, gap_pct REAL, ref_close REAL, close REAL, ret_pct REAL, hit INTEGER, created_at TEXT,
  PRIMARY KEY (session_date, symbol))"""


# ------------------------------------------------------------------ sources

def fetch_feeds() -> list[dict]:
    out = []
    for src, url in FEEDS.items():
        try:
            r = httpx.get(url, headers=UA, timeout=20, follow_redirects=True)
            for it in re.findall(r"<item>(.*?)</item>", r.text, re.S):
                g = lambda tag: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>|<[^>]+>", "", (re.search(  # noqa: E731
                    rf"<{tag}>(.*?)</{tag}>", it, re.S) or [None, ""])[1])).strip()
                out.append({"source": src, "title": g("title"), "desc": g("description")[:400], "link": g("link"),
                            "published": g("pubDate")})
        except Exception:  # noqa: BLE001
            continue
    return out


MAX_ARTICLES = 80
fetch_article = None   # tests replace this; None -> _fetch_article
# AI news reading: a Claude cloud task (your Claude plan, no API cost) reads the full articles each weekday at
# 08:15 IST, judges each story (good/bad, how big, new or already known) and saves the scores to this file.
AI_URL = "https://raw.githubusercontent.com/rajasethuram/nse-paper-trading-lab/claude/news-ai/news_ai/{d}.json"


def ai_scores(d: date) -> list[dict]:
    """Today's AI-read news scores, or [] if the cloud task has not written them (keyword scoring is used then)."""
    try:
        r = httpx.get(AI_URL.format(d=d.isoformat()), timeout=15)
        if r.status_code != 200:
            return []
        data = r.json()
        rows = data.get("stocks", []) if isinstance(data, dict) else data
        out = []
        for x in rows:
            sym = str(x.get("symbol", "")).upper().strip()
            sc = float(x.get("score", 0))
            if sym and -3 <= sc <= 3:
                out.append({"symbol": sym, "score": sc, "reason": str(x.get("reason", ""))[:200],
                            "new": bool(x.get("new", True)), "link": str(x.get("link", ""))[:300]})
        return out
    except Exception:  # noqa: BLE001
        return []


def _fetch_article(url: str) -> str:
    """Full article text (JSON-LD articleBody, else <p> paragraphs). Empty on paywall / error."""
    try:
        r = httpx.get(url, headers=UA, timeout=15, follow_redirects=True)
        if r.status_code != 200:
            return ""
        t = r.text
        m = re.search(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.)*)"', t)
        if m:
            body = json.loads(f'"{m.group(1)}"')
        else:
            t = re.sub(r"<(script|style|nav|header|footer|aside)\b.*?</\1>", " ", t, flags=re.S | re.I)
            paras = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
                     for p in re.findall(r"<p[^>]*>(.*?)</p>", t, re.S)]
            # real paragraphs only: menus and link lists are short or have no full stop
            body = " ".join(p for p in paras if len(p) >= 60 and len(p.split()) >= 10 and re.search(r"[.!?]", p))
        return re.sub(r"\s+", " ", html.unescape(body)).strip()[:20000]
    except Exception:  # noqa: BLE001
        return ""


def _sentences(text: str, pats: list[re.Pattern]) -> list[str]:
    """Sentences of the article that name the stock."""
    parts = re.split(r"(?<=[.!?])\s+|(?<=[a-z][.!?])(?=[A-Z])", text)
    out = []
    for x in parts:
        w = x.split()
        if len(x) > 400 or not w or sum(t[:1].isupper() for t in w) / len(w) > 0.6:   # menus: Title Case lists
            continue
        if any(p.search(x) for p in pats):
            out.append(x.strip())
    return out


def _target_near(sentences: list[str], pats: list[re.Pattern], price: float | None) -> dict | None:
    """Target quoted right after the stock's own name ("Sagility: Buy at 45 | Target 49; Websol: ...")."""
    for x in sentences:
        for p in pats:
            m = p.search(x)
            if m:
                seg = x[m.start():]
                tg = _target(re.split(r";|\s\d\]\s", seg[len(m.group(0)):], maxsplit=1)[0], price)
                if tg:
                    return tg
    return None


def _published(s: str) -> datetime | None:
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            pass
    return None


def company_names() -> dict[str, str]:
    """symbol -> company name, from NSE's equity list (cached 7 days)."""
    f = path("cache_dir") / "equity_list.json"
    if f.exists() and (datetime.now().timestamp() - f.stat().st_mtime) < 7 * 86400:
        return json.loads(f.read_text())
    try:
        from .data.nse_http import shared
        r = shared().get(EQUITY_LIST)
        names = {}
        for line in r.text.splitlines()[1:]:
            p = line.split(",")
            if len(p) > 2:
                names[p[0].strip()] = p[1].strip()
        if names:
            f.write_text(json.dumps(names))
        return names
    except Exception:  # noqa: BLE001
        return json.loads(f.read_text()) if f.exists() else {}


def overnight_filings(since: datetime, until: datetime) -> list[dict]:
    from .data.nse_http import shared
    url = (f"https://www.nseindia.com/api/corporate-announcements?index=equities"
           f"&from_date={since:%d-%m-%Y}&to_date={until:%d-%m-%Y}")
    try:
        r = shared().get(url, api=True, headers={
            "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-announcements"})
        rows = r.json() if r.status_code == 200 else []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for x in rows if isinstance(rows, list) else []:
        try:
            t = datetime.strptime(x.get("an_dt", ""), "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
        if since.replace(tzinfo=None) <= t <= until.replace(tzinfo=None):
            out.append({"symbol": x.get("symbol"), "time": x.get("an_dt"), "subject": x.get("desc") or "",
                        "text": (x.get("attchmntText") or "")[:200]})
    return out


def preopen(key: str = "FO") -> dict[str, dict]:
    """F&O stocks' (key="ALL": every stock's) pre-open indicative price and gap % (valid after 09:08 IST on a trading day)."""
    from .data.nse_http import shared
    try:
        r = shared().get(PREOPEN.replace("key=FO", f"key={key}"), api=True, headers={"Referer": "https://www.nseindia.com/market-data/pre-open-market-cm-and-emerge-market"})
        data = r.json().get("data", []) if r.status_code == 200 else []
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for x in data:
        m = x.get("metadata") or {}
        if m.get("symbol"):
            out[m["symbol"]] = {"iep": m.get("iep") or m.get("lastPrice"), "gap_pct": m.get("pChange"),
                                "prev_close": m.get("previousClose")}
    return out


# ------------------------------------------------------------------ matching

def _matchers(universe: set[str], names: dict[str, str]) -> list[tuple[re.Pattern, str]]:
    pats: dict[str, str] = {}
    exact: list[tuple[re.Pattern, str]] = []
    for sym in universe:
        if len(sym) >= 4 and sym.isalpha():          # symbol must appear in CAPITALS (APOLLO, not "Apollo")
            exact.append((re.compile(rf"(?<![\w&]){re.escape(sym)}(?![\w&])"), sym))
        n = names.get(sym, "")
        n = re.sub(r"\b(limited|ltd\.?|the|india|of|and|corporation|company|co\.?)\b", " ", n, flags=re.I)
        n = re.sub(r"\s+", " ", n).strip().lower()
        if len(n) >= 5:
            pats[n] = sym
    for a, s in ALIASES.items():
        if s in universe:
            pats[a] = s
    return [(re.compile(rf"(?<![\w&]){re.escape(k)}(?![\w&])", re.I), v)
            for k, v in sorted(pats.items(), key=lambda kv: -len(kv[0]))] + exact


def _tone(text: str) -> int:
    b, s = len(re.findall(BULL, text, re.I)), len(re.findall(BEAR, text, re.I))
    return (b > s) - (s > b)


FILING_BULL = r"award|bagging|order|acquisition|bonus|buyback|dividend|allotment of (?:contract|order)"
FILING_BEAR = r"resignation|default|insolvency|penalty|search|raid|fraud|delay"

# Analyst targets written in headlines: "target price of Rs 1,850", "TP ₹420", "sees 23% upside", "could rise 15%".
# Past moves ("shares crashed 52%", "rallied 27%") are NOT targets and are ignored.
TARGET_ABS = re.compile(r"\b(?:target(?:\s+price)?|TP)\b[^0-9₹]{0,25}(?:rs\.?|₹|inr)?\s*([\d,]+(?:\.\d+)?)", re.I)
TARGET_PCT = re.compile(r"(?:\bupside\b[^%\d]{0,15}(?:of\s+|up\s+to\s+)?(\d{1,3}(?:\.\d+)?)\s?%|"
                        r"(\d{1,3}(?:\.\d+)?)\s?%\s+upside|"
                        r"\b(?:sees?|see|could|can|may|likely to|expected to)\b[^%\d.]{0,30}?"
                        r"(?:rise|rising|gain|rally|jump|surge|climb)\w*\s+(?:up\s+to\s+|by\s+)?(\d{1,3}(?:\.\d+)?)\s?%)",
                        re.I)


def _target(text: str, price: float | None) -> dict | None:
    """Analyst target in a headline, as a price. Sanity-checked against the last close."""
    if not price:
        return None
    m = TARGET_ABS.search(text)
    if m:
        try:
            t = float(m.group(1).replace(",", ""))
        except ValueError:
            t = 0
        if 0.5 * price <= t <= 3 * price:
            return {"target": round(t, 2), "upside_pct": round((t / price - 1) * 100, 1), "kind": "price"}
    m = TARGET_PCT.search(text)
    if m:
        pct = float(next(g for g in m.groups() if g))
        if 0 < pct <= 100:
            return {"target": round(price * (1 + pct / 100), 2), "upside_pct": pct,
                    "kind": "up to %" if re.search(r"up\s+to", m.group(0), re.I) else "%"}
    return None


# ------------------------------------------------------------------ scan

def scan(con: sqlite3.Connection, d: date, online: bool = True, items: list[dict] | None = None,
         filings: list[dict] | None = None, gaps: dict | None = None,
         ai: list[dict] | None = None) -> list[dict]:
    """Build today's news watch list. Safe to re-run (updates the rows)."""
    from .data import store
    from .market import IST, previous_trading_day
    con.execute(SCHEMA)
    last = store.latest_date(con)
    start = (date.fromisoformat(last) - timedelta(days=30)).isoformat() if last else d.isoformat()
    liq = {r["symbol"]: r["c"] for r in con.execute(
        "SELECT symbol, AVG(turnover) t, (SELECT close FROM daily_bars b2 WHERE b2.symbol=b.symbol AND b2.series='EQ' "
        "ORDER BY date DESC LIMIT 1) c FROM daily_bars b WHERE date>=? AND series='EQ' "
        "AND (isin IS NULL OR isin NOT LIKE 'INF%') GROUP BY symbol HAVING t >= 5e7", (start,))}
    since = datetime.combine(previous_trading_day(d), datetime.strptime("15:30", "%H:%M").time(), IST)
    until = datetime.now(IST)
    if items is None:
        items = fetch_feeds() if online else []
    if filings is None:
        filings = overnight_filings(since, until) if online else []
    if gaps is None:
        gaps = preopen() if online and until.time() >= datetime.strptime("09:08", "%H:%M").time() \
            and until.date() == d else {}
    match = _matchers(set(liq), company_names() if online else {})
    by_sym: dict[str, list[re.Pattern]] = {}
    for pat, sym in match:
        by_sym.setdefault(sym, []).append(pat)
    getter = fetch_article or (_fetch_article if online else None)
    bodies: dict[str, str] = {}
    found: dict[str, dict] = {}

    def slot(sym):
        return found.setdefault(sym, {"score": 0, "mentions": 0, "tips": [], "headlines": [], "filings": []})

    for it in items:
        pub = _published(it.get("published", ""))
        if pub and pub < since - timedelta(hours=12):
            continue                                         # older than yesterday afternoon
        text = f"{it['title']}. {it['desc']}"
        syms = []
        for pat, sym in match:
            if sym not in syms and pat.search(text):
                syms.append(sym)
        if not syms or len(syms) > 8:                        # market-wide pieces name too many stocks
            continue
        if getter and it.get("link") and it["link"] not in bodies and len(bodies) < MAX_ARTICLES:
            bodies[it["link"]] = getter(it["link"])
        body = bodies.get(it.get("link"), "")
        for sym in syms:
            own = " ".join(_sentences(body, by_sym.get(sym, []))) if body else ""   # what the article says about THIS stock
            tone = _tone(it["title"]) or _tone(own) or _tone(text)
            is_tip = re.search(TIP, f"{text} {own}", re.I) is not None
            f = slot(sym)
            f["mentions"] += 1
            f["score"] += tone
            h = {"source": it["source"], "title": it["title"][:200], "tone": tone, "link": it["link"],
                 "full": bool(body)}
            tg = None
            if tone >= 0:
                tg = _target_near(_sentences(body, by_sym.get(sym, [])), by_sym.get(sym, []), liq.get(sym)) \
                    if own else None                                            # sentence about this stock
                if not tg and len(syms) <= 2:
                    tg = _target(text, liq.get(sym))                           # group lists: no target
            if tg:
                h.update(tg)
            if own:
                h["excerpt"] = own[:200]
            f["headlines"].append(h)
            if is_tip and tone:
                f["tips"].append({"source": it["source"], "side": "BUY" if tone > 0 else "SELL",
                                  "title": it["title"][:160]})
    for fl in filings:
        sym = fl.get("symbol")
        if sym not in liq:
            continue
        tone = 1 if re.search(FILING_BULL, fl["subject"], re.I) else -1 if re.search(FILING_BEAR, fl["subject"], re.I) else 0
        f = slot(sym)
        f["score"] += tone
        f["filings"].append({"time": fl["time"], "subject": fl["subject"][:120], "tone": tone})
    if ai is None:
        ai = ai_scores(d) if online else []
    for a in ai:                                             # AI read the whole article: its judgement wins
        if a["symbol"] not in liq:
            continue
        f = slot(a["symbol"])
        f["score"] = a["score"] if a["new"] else a["score"] / 2   # old, already-known news moves price less
        f["mentions"] = max(f["mentions"], 1)
        f["headlines"].insert(0, {"source": "AI read", "title": a["reason"], "tone": a["score"], "link": a["link"],
                                  "full": True, "new": a["new"]})
    for sym, g in gaps.items():
        if sym in found and g.get("gap_pct") is not None:
            found[sym]["gap_pct"] = float(g["gap_pct"])
    now_s = datetime.now().isoformat(timespec="seconds")
    for sym, f in found.items():
        con.execute("INSERT INTO morning_news(session_date, symbol, score, mentions, tips, headlines, filings, gap_pct,"
                    " ref_close, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(session_date, symbol) DO UPDATE"
                    " SET score=excluded.score, mentions=excluded.mentions, tips=excluded.tips,"
                    " headlines=excluded.headlines, filings=excluded.filings, gap_pct=excluded.gap_pct",
                    (d.isoformat(), sym, f["score"], f["mentions"], json.dumps(f["tips"]), json.dumps(f["headlines"]),
                     json.dumps(f["filings"]), f.get("gap_pct"), liq.get(sym), now_s))
    from .db import kv_set
    kv_set(con, f"news_stats_{d}", json.dumps({"headlines_read": len(items),
                                              "articles_read": sum(1 for v in bodies.values() if v), "sources": sorted({i["source"] for i in items}),
                                              "filings_read": len(filings), "stocks": len(found), "ai_read": len(ai),
                                              "price_date": last}))
    log(con, "info", "news", f"morning scan {d}: {len(items)} headlines, {len(filings)} filings, "
                             f"{len(found)} stocks in the news")
    return today(con, d)


def today(con: sqlite3.Connection, d: date) -> list[dict]:
    con.execute(SCHEMA)
    rows = [dict(r) for r in con.execute("SELECT * FROM morning_news WHERE session_date=? "
                                         "ORDER BY ABS(score) DESC, mentions DESC", (d.isoformat(),))]
    for r in rows:
        for k in ("tips", "headlines", "filings"):
            r[k] = json.loads(r[k] or "[]")
        r["price"] = r["ref_close"]                       # last close before the session
        r["news_read"] = len(r["headlines"]) + len(r["filings"])
        tg = next((h for h in r["headlines"] if h.get("target")), None)
        r["target"] = tg["target"] if tg else None
        r["upside_pct"] = tg["upside_pct"] if tg else None
        r["target_src"] = f"{tg['source']} ({tg['kind']})" if tg else None
        if r["target"] is None and r["price"] and r["score"]:
            atr = _atr14(con, r["symbol"], d)            # no analyst target: ours = 2 x normal daily range
            if atr:
                t = r["price"] + (2 if r["score"] > 0 else -2) * atr
                r["target"], r["upside_pct"] = round(t, 2), round((t / r["price"] - 1) * 100, 1)
                r["target_src"] = "ours: 2x ATR14"
    return rows


def _atr14(con: sqlite3.Connection, symbol: str, d: date) -> float | None:
    b = con.execute("SELECT high, low, prev_close FROM daily_bars WHERE symbol=? AND series='EQ' AND date<? "
                    "ORDER BY date DESC LIMIT 14", (symbol, d.isoformat())).fetchall()
    if len(b) < 5:
        return None
    tr = [max(x["high"] - x["low"], abs(x["high"] - (x["prev_close"] or x["low"])),
              abs(x["low"] - (x["prev_close"] or x["high"]))) for x in b]
    return sum(tr) / len(tr)


def stats(con: sqlite3.Connection, d: date) -> dict:
    from .db import kv_get
    return json.loads(kv_get(con, f"news_stats_{d}") or "{}")


def watch_symbols(con: sqlite3.Connection, d: date, n: int = 20) -> list[str]:
    """Stocks with clear news today (|score| >= 1), strongest first - added to the intraday watchlist."""
    con.execute(SCHEMA)
    return [r["symbol"] for r in con.execute(
        "SELECT symbol FROM morning_news WHERE session_date=? AND ABS(score) >= 1 "
        "ORDER BY ABS(score) DESC, mentions DESC LIMIT ?", (d.isoformat(), n))]


# ------------------------------------------------------------------ learning

def score(con: sqlite3.Connection, d: date) -> int:
    """Evening: did the stocks move the way the news said? (close vs previous close)."""
    con.execute(SCHEMA)
    n = 0
    for r in con.execute("SELECT symbol, score FROM morning_news WHERE session_date=? AND hit IS NULL",
                         (d.isoformat(),)).fetchall():
        b = con.execute("SELECT close, prev_close FROM daily_bars WHERE symbol=? AND date=? AND series='EQ'",
                        (r["symbol"], d.isoformat())).fetchone()
        if not b or not b["prev_close"]:
            continue
        ret = (b["close"] / b["prev_close"] - 1) * 100
        hit = None if r["score"] == 0 else int((ret > 0) == (r["score"] > 0))
        con.execute("UPDATE morning_news SET close=?, ret_pct=?, hit=? WHERE session_date=? AND symbol=?",
                    (b["close"], round(ret, 3), hit if hit is not None else -1, d.isoformat(), r["symbol"]))
        n += 1
    return n


def scorecard(con: sqlite3.Connection) -> list[dict]:
    """Hit rate of bullish/bearish news and of tips, per source."""
    con.execute(SCHEMA)
    agg: dict[str, list[int]] = {}
    for r in con.execute("SELECT score, tips, headlines, ret_pct FROM morning_news WHERE hit IN (0,1)"):
        up = r["ret_pct"] > 0
        for h in json.loads(r["headlines"] or "[]"):
            if h["tone"]:
                agg.setdefault(f"{h['source']} headlines", []).append(int(up == (h["tone"] > 0)))
        for t in json.loads(r["tips"] or "[]"):
            agg.setdefault(f"{t['source']} tips", []).append(int(up == (t["side"] == "BUY")))
        agg.setdefault("combined score", []).append(int(up == (r["score"] > 0)))
    return [{"source": k, "calls": len(v), "hit_rate_pct": round(sum(v) / len(v) * 100, 1)}
            for k, v in sorted(agg.items(), key=lambda kv: -len(kv[1]))]


def write_report(con: sqlite3.Connection, d: date) -> str:
    rows = today(con, d)
    st = stats(con, d)
    md = [f"# Morning news scan — {d}\n", "_Headlines and tips are other people's opinions. We track how often "
          "each source is right before trusting it. Paper trading only._\n"]
    if st:
        md.append(f"Read **{st['headlines_read']} headlines** ({st.get('articles_read', 0)} full articles) from "
                  f"{', '.join(st['sources'])} and "
                  f"**{st['filings_read']} NSE filings**; {st['stocks']} stocks named. Price = last close "
                  f"({st.get('price_date')}). Target = analyst target quoted in the headline, if any.\n")
    md += ["| Stock | Score | News read | Price | Target | Upside % | Gap % | Tips | Filings | Top headline |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows[:40]:
        h0 = r["headlines"][0] if r["headlines"] else None
        up = "" if r["upside_pct"] is None else f"{r['upside_pct']:+.1f}"
        top = f"[{h0['title'][:80].replace('|', '/')}]({h0['link']})" if h0 and h0.get("link") else ""
        md.append(f"| {r['symbol']} | {r['score']:+.0f} | {r['news_read']} | {r['price'] or ''} | "
                  f"{r['target'] or ''}{' ' + r['target_src'] if r['target_src'] else ''} | "
                  f"{up} | "
                  f"{r['gap_pct'] if r['gap_pct'] is not None else ''} | "
                  f"{', '.join(t['side'] + ' (' + t['source'] + ')' for t in r['tips'])} | "
                  f"{'; '.join(f['subject'][:50] for f in r['filings'][:2])} | {top} |")
    sc = scorecard(con)
    if sc:
        md += ["\n## How often each source has been right so far\n", "| Source | Calls | Hit rate |", "| --- | --- | --- |"]
        md += [f"| {x['source']} | {x['calls']} | {x['hit_rate_pct']}% |" for x in sc]
    f = path("reports_dir") / f"news_{d}.md"
    f.write_text("\n".join(md) + "\n")
    return str(f)
