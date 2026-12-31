"""The one website of the paper test. Every day stands in it, and the daily jobs fill it: nothing is copied by hand.

  scripts/cloud.sh site-morning             before the open: today's trades with their reasons, and what the companies said since the last close
                                            (--skip AAA: AAA is suspended today, the next one of the list takes its place)
  scripts/cloud.sh site-live                after the open and right after the close: the same trades at NSE's live prices
  scripts/cloud.sh site-evening             after 16:35: the official books, where money was lost, the next swing orders and a check of every repair
  scripts/cloud.sh site-note --file X.json  what a program cannot write: {"day": "2026-12-30", "head": "...", "news": {"SUZLON": "..."},
                                            "swing": ["why the swing book won or lost, what changes"], "why": {...}, "learn": {...}, "learned": ["..."],
                                            "chart": {...}, "tests": {"passed": 225, "failed": 0}}
  scripts/cloud.sh site-build               only write both files again

The figures stand in one private file outside the repository (~/tradelab-cloud/site/records.json, one line for each day), because the repository is
public. The page (tradelab/web/site.html) holds none. Both files are published together as one private page that always keeps its address.
Paper trading only: nothing here places an order.
"""
from __future__ import annotations

import calendar
import base64
import json
import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path

from . import autopsy, charges, checks, cloud_day, config, day_brain, live_day, momentum_book, story
from .data import bhavcopy
from .market import is_trading_day, next_trading_day, now, previous_trading_day

CAPITAL, SWING_CAPITAL = 100_000, 2_000_000
GOAL = [13, 20]                                    # the owner's goal: 13 of 20 days end in profit
TEST = {"avg": 260, "good": 13.0, "months": 95}    # both halves together on Rs 1 lakh, 2022 to 2026: Rs a day, good days of 20, % of months in profit
HERE = Path(__file__).resolve().parent
PAGE, IDEAS = HERE / "web" / "site.html", HERE.parent / "research" / "ideas_log.md"
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
HOW = {"flat_by": "fixed time", "day_end": "fixed time", "stop": "3% stop-loss", "stopped": "3% stop-loss", "bought back at day end": "fixed time",
       "keep_profit": "profit kept", live_day.KEPT: "profit kept", "stop_gap": "3% stop-loss",
       "rule_switched_off": "its old rule is switched off", "time": "time limit", "target": "target reached", "breakeven": "stop at the buying price"}
INDUSTRIES = {"Auto": "cars", "Bank": "banks", "Capital Markets": "stock exchanges and brokers", "Cement": "cement", "Chemicals": "chemicals", "Consumer Durables": "household goods", "FMCG": "daily goods",
              "Healthcare Index": "health care", "IT": "IT", "India Defence": "defence", "India Tourism": "travel", "Insurance": "insurers", "Media": "media", "Metal": "metals", "NBFC": "lenders",
              "Oil & Gas": "oil and gas", "PSU Bank": "state banks", "Pharma": "medicines", "Power": "power", "Realty": "property", "Telecommunications": "telecom"}


# ------------------------------------------------------------------ the records

def file() -> Path:
    p = config.ROOT / "site"
    p.mkdir(parents=True, exist_ok=True)
    return p / "records.json"


def load(text: str | None = None) -> dict:
    """{"now": what we hold and how the checks went, "old": the older swing trades, "days": {"2026-12-29": everything of that day}}"""
    rows = json.loads(text) if text is not None else json.loads(file().read_text()) if file().exists() else []
    return {"now": next((r for r in rows if r["k"] == "now"), {"k": "now"}), "old": [r for r in rows if r["k"] == "old"], "past": [r for r in rows if r["k"] == "past"],
            "days": {r["day"]: r for r in rows if r["k"] == "day"}}


def save(data: dict) -> list[str]:
    """Write records.json (a line for each record) and index.html. The first save of a day keeps a copy of what stood there before."""
    chain(data)
    data["now"] |= {"updated": now().strftime("%Y-%m-%dT%H:%M"), "goal": GOAL, "test": TEST}
    rows = [data["now"], *data["old"], *data.get("past", []), *(data["days"][d] for d in sorted(data["days"])), *repairs(), *ideas(), *built(), *words(), tables()]
    f = file()
    if f.exists() and not (keep := f.with_name(f"before-{now():%Y-%m-%d}.json")).exists():
        shutil.copy(f, keep)
    f.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str) for r in rows) + "\n]\n")
    page = f.with_name("index.html")
    page.write_text(dark())
    page.with_name("more.html").write_text(PAGE.read_text())
    return [str(page), str(f)]


def dark() -> str:
    """The lab's own website (web/index.html) for the free host: online.js answers instead of the server."""
    x, web = (HERE / "web" / "index.html").read_text(), HERE / "web"
    icon = "data:image/svg+xml;base64," + base64.b64encode((web / "icon.svg").read_bytes()).decode()
    for a, b in (('<link rel="manifest" href="/manifest.json">\n', '<meta name="robots" content="noindex,nofollow">\n'), ('href="/icon.svg" type', f'href="{icon}" type'), ('<link rel="apple-touch-icon" href="/icon.svg">\n', ""),
                 ('<script src="/vendor/lightweight-charts.js"></script>', '<script src="charts.js"></script>\n<script>\n' + (web / "online.js").read_text() + "</script>")):
        if x.count(a) != 1:
            raise ValueError(f"web/index.html changed: {a}")
        x = x.replace(a, b)
    return x


def take_over(data: dict, got: dict[str, dict]) -> int:
    """What the phone and the Mac handed over (handover.py): their practice trades from before the test, each one once, and how often their calls were right."""
    known, trades, calls, ideas = {(r["s"], r["bought"]) for r in data["old"]}, {}, {}, {}
    for x in got.values():
        for t in x["trades"]:
            day, k = t["entry_time"][:10], (t["symbol"], t["entry_time"][:16], t["direction"])
            if (t["symbol"], day) in known and t["style"] == "swing" or k in trades and not t["exit_time"]:
                continue                                                                      # the swing trades are here already; a finished trade counts more than its open copy
            why, end = t["exit_reason"] or "", t["exit_time"] or ""
            trades[k] = {"k": "past", "style": "swing" if t["style"] == "swing" else "day", "day": day, "at": t["entry_time"][11:16], "s": t["symbol"], "short": t["direction"] == "SHORT", "q": t["qty"],
                         "px": round(t["entry_price"], 2), "out": round(t["exit_price"], 2) if t["exit_price"] else None, "to": end[:16], "net": round(t["net_pnl"], 2) if t["net_pnl"] is not None else None,
                         "why": {"stop": "stop-loss", "stopped": "stop-loss"}.get(why) or HOW.get(why) or why.replace("_", " "),
                         **{name: v for name, v in (("stop", t.get("stop")), ("by", t.get("setup")), ("path", t.get("path") or trades.get(k, {}).get("path"))) if v}}
        calls |= {d: {"k": "past", "style": "calls", "day": d, "of": n, "right": right} for d, n, right in x["calls"]}
        ideas |= {d: {"k": "past", "style": "ideas", "day": d} | i for d, i in x.get("ideas", {}).items() if i["n"] > ideas.get(d, {}).get("n", 0)}
    data["past"] = [*(trades[k] for k in sorted(trades, key=lambda k: k[1])), *(calls[d] for d in sorted(calls)), *(ideas[d] for d in sorted(ideas))]
    data["now"]["devices"] = sorted(got)
    return len(trades)


def day_of(data: dict, d: date | str) -> dict:
    return data["days"].setdefault(str(d)[:10], {"k": "day", "day": str(d)[:10]})


def chain(data: dict) -> float:
    """What Rs 1 lakh became: every day half of it earned what the day trades earned, half what the money at work in the swing book
    earned. The interest of the swing money that only waits is left out."""
    money = float(CAPITAL)
    for d in sorted(data["days"]):
        x = data["days"][d]
        if x.get("state") not in ("first", "official") or "net" not in x or not x.get("swing"):
            continue
        was, s = money, x["swing"]
        money *= 1 + (x["net"] / CAPITAL + (s["gain"] - s.get("interest", 0)) / (s["before"] * s.get("work", 1))) / 2
        x["money"], x["earned"] = round(money, 2), round(money - was, 2)
    return round(money, 2)


def score(data: dict) -> dict:
    """The figures of the whole paper test."""
    done = [x for _, x in sorted(data["days"].items()) if "earned" in x]
    exp = [x["plan"]["expected"] for x in done if (x.get("plan") or {}).get("expected")]
    return {"money": done[-1]["money"] if done else CAPITAL, "good_days": sum(x["earned"] > 0 for x in done), "days": len(done),
            "day_trades": round(sum(x["net"] for x in done)), "expected": round(sum(exp)), "swing": round(sum(x["swing"]["gain"] for x in done)),
            "old_swing": round(sum(r.get("pnl") or 0 for r in data["old"]))}


# ------------------------------------------------------------------ what the program itself knows (public texts of the repository)

def _day(text: str) -> str:
    """'28 Dec', '12 to 15 Dec' or '29 Dec 2026' as a date."""
    m = re.search(r"(\d+) ([A-Z][a-z]{2})[a-z]*(?: (\d{4}))?$", text.strip())
    return f"{m[3] or 2026}-{MONTHS[m[2]]:02d}-{int(m[1]):02d}" if m else ""


def repairs() -> list[dict]:
    return [{"k": "fix", "what": r[0], "was": r[1], "now": r[2], "day": _day(r[3]) if len(r) > 3 else ""} for r in story.FOUND_WRONG]


def built() -> list[dict]:
    return [{"k": "built", "day": _day(r[0]), "what": r[1], "text": r[2]} for r in story.BUILT]


def words() -> list[dict]:
    """The plan, the general lessons and the short questions."""
    return ([{"k": "plan", "state": a, "text": b} for a, b in story.PLAN] + [{"k": "lesson", "what": a, "why": b, "now": c} for a, b, c in story.LEARNED]
            + [{"k": "quiz", **{x: q[x] for x in ("q", "options", "answer", "why")}} for q in story.QUIZ])


def tables() -> dict:
    """The results of the test years, from the files the tests wrote themselves. Swing in per cent a year, day trades in rupees a day on Rs 1 lakh."""
    read = lambda n: json.loads((IDEAS.parent / f"{n}.json").read_text())  # noqa: E731
    swing, day, broken = read("own_strength"), read("day_brain"), read("break_tests")
    runs, gold = [day["runs"][k] for k in ("as traded", "fills 0.1% worse")], swing["with_gold_and_overnight_fund"]
    return {"k": "years", "swing": [[y, new, nifty] for y, _, new, nifty in swing["years"]], "falls": [[what, new, nifty] for what, _, new, nifty in swing["falls"]],
            "gold": [gold["a_year_pct"], gold["worst_fall_pct"], gold["half_years_in_profit_pct"]], "day": [[y, *(round(r["by_year"][y]) for r in runs)] for y in runs[0]["by_year"]],
            "day_all": [round(r["avg_day"]) for r in runs], "won_days": round(runs[0]["green_days_pct"]), "broken": [[x["name"], x["ok"], x["of"]] for x in broken["system"]]}


def ideas() -> list[dict]:
    """The table of research/ideas_log.md."""
    out = []
    for line in IDEAS.read_text().splitlines() if IDEAS.exists() else []:
        c = [re.sub(r",? see \S+\.md", "", x.strip().replace("**", "")) for x in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(c) == 4 and _day(c[0]):
            out.append({"k": "idea", "day": _day(c[0]), "what": c[1], "result": c[2], "used": c[3], "yes": c[3].lower().startswith("yes")})
    return sorted(reversed(out), key=lambda x: x["day"], reverse=True)          # the newest on top


# ------------------------------------------------------------------ the market of a day, in words

def market(con: sqlite3.Connection, d: date) -> str:
    """From NSE's index file, which comes later in the evening than the prices. Empty as long as NSE has not published it."""
    x = {r["name"]: (r["close"], (r["close"] / r["prev_close"] - 1) * 100) for r in bhavcopy.load_index_close(d).to_dict("records") if r["close"] and r["prev_close"]}
    if "Nifty 50" not in x:
        return ""
    up, down = con.execute("SELECT SUM(close>prev_close), SUM(close<prev_close) FROM daily_bars WHERE date=?", (d.isoformat(),)).fetchone()
    pct = lambda v: f"{v:+.1f}%".replace("-", "−") if round(v, 1) else "0%"  # noqa: E731
    kinds = sorted(((v[1], INDUSTRIES[n[6:]]) for n, v in x.items() if n[6:] in INDUSTRIES), reverse=True)
    move = x["Nifty 50"][1]
    out = [f"Nifty 50 {'rose' if move > 0 else 'fell'} {abs(move):.1f}% to {x['Nifty 50'][0]:,.0f}." if round(move, 1) else f"Nifty 50 stood still at {x['Nifty 50'][0]:,.0f}."]
    out += [f"{up:,} shares rose, {down:,} fell."] if up else []
    out += [f"Best: {', '.join(f'{n} {pct(v)}' for v, n in kinds[:2])}. Worst: {', '.join(f'{n} {pct(v)}' for v, n in kinds[:-3:-1])}."] if len(kinds) > 3 else []
    return " ".join(out + ([f"Fear index (India VIX): {x['India VIX'][0]:.1f}."] if "India VIX" in x else []))


def markets(con: sqlite3.Connection, data: dict, upto: str) -> None:
    """Every finished day gets its line about the market, a late file with the next job."""
    for ds, day in data["days"].items():
        if ds <= upto and not day.get("market"):
            try:
                day["market"] = market(con, date.fromisoformat(ds))
            except Exception:  # noqa: BLE001,S110  (not published yet: the next job looks again)
                pass


# ------------------------------------------------------------------ before the open

def morning(con: sqlite3.Connection, data: dict, d: date, skip: list[str] | None = None) -> dict:
    """Today's four day trades and twenty calls with their reasons. The swing orders were written down by the evening before.
    skip: stocks that cannot be traded today (trading is suspended); the next ones of the list take their places."""
    got, day = cloud_day.picks(con, d), day_of(data, d)
    plan = day.setdefault("plan", {})
    markets(con, data, previous_trading_day(d).isoformat())
    if got.get("error"):
        return {"day": d.isoformat(), "error": got["error"], "plan": plan}
    out = sorted({*plan.get("skip", []), *(skip or [])})
    got["picks"] = [x for x in got["picks"] if x[0] not in out]
    st, at, read = got.get("strength") or {}, now().strftime("%H:%M"), {t["s"]: {"news": t["news"]} for t in plan.get("trades", []) if t.get("news")}
    plan |= {"at": at, "in_time": now().date() < d or now().date() == d and at < "09:00", "brain": got.get("brain"), "missing": got.get("missing") or {}, "refused": got.get("refused") or {},
             "strength": st, "expected": st.get("avg_day"), "calls": got.get("calls") or {}, **({"skip": out} if out else {}),
             "trades": [{"s": s, "why": got["why"].get(s, ""), "out": "15:00" if s in got["with_futures"] else "15:10"} | read.get(s, {}) for s, _ in got["picks"][:day_brain.NAMES]]}
    names = [t["s"] for t in plan["trades"]] + [x["s"] for x in plan.get("swing", [])] + [x[0] for x in (day.get("start") or {}).get("held", []) + (day.get("start") or {}).get("old", [])]
    try:
        said = live_day.filings(names, d)
        plan["filed"] = {}
        for x in said:
            plan["filed"].setdefault(x["symbol"], []).append(f"{x['subject']} ({x['time'][:2].lstrip('0')} {x['time'][3:6]}, {x['time'][12:17]})")
    except Exception as exc:  # noqa: BLE001
        said = f"could not be read: {exc!r}"
    return {"day": d.isoformat(), **plan, "spares": [s for s, _ in got["picks"][day_brain.NAMES:]], "filings": said}


# ------------------------------------------------------------------ while the market is open, and right after the close

def _sum(rows: list[dict], what: str, key: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for x in rows:
        if x["do"] == what:
            out[x["s"]] = out.get(x["s"], 0) + (x.get(key) or 0)
    return out


def lists(day: dict) -> dict:
    """What live_day has to follow today: the arguments of live_day.run, from the plan and what was held the evening before."""
    plan, start = day.get("plan") or {}, day.get("start") or {}
    sells, buys = _sum(plan.get("swing", []), "sell", "q"), _sum(plan.get("swing", []), "buy", "money")
    held = {s: (q, px) for s, q, px in start.get("held", [])}
    gone = {x["s"] for x in plan.get("old", [])}
    return {"shorts": [t["s"] for t in plan.get("trades", [])], "longs": [f"{s}:{m:.0f}" for s, m in buys.items()],
            "hold": [(s, int(q - sells.get(s, 0)), px) for s, (q, px) in held.items() if q > sells.get(s, 0)],
            "sell": [(s, int(min(n, held[s][0])), held[s][1]) for s, n in sells.items() if s in held],
            "old": [(s, q, px) for s, q, px in start.get("old", []) if s not in gone], "sell_old": [(s, q, px) for s, q, px in start.get("old", []) if s in gone],
            "up": (plan.get("calls") or {}).get("up", []), "down": (plan.get("calls") or {}).get("down", [])}


def _by_stock(got: dict) -> dict:
    """What each stock of the swing book did to the day, the worst first."""
    by: dict[str, int] = {}
    for t in [*got.get("held", []), *got.get("sold", []), *got.get("swing", [])]:
        by[t["symbol"]] = by.get(t["symbol"], 0) + (t.get("result") or 0)
    return {"by": sorted(([s, r] for s, r in by.items() if r), key=lambda x: x[1])} if any(by.values()) else {}


def _at_work(data: dict, d: str, interest: float) -> dict:
    """How much of the swing book took risk that day, and what the rest earned by waiting."""
    work = momentum_book.size_on(sorted(k for k, x in data["days"].items() if k < d and x.get("state") == "official"))
    return {"work": work, "interest": round(interest)} if work < 1 else {}


def live(data: dict, d: date) -> dict:
    """The day so far. Before the close it is only shown, from the close on it counts until the evening's official books replace it."""
    day = day_of(data, d)
    if not (day.get("plan") or {}).get("trades") and not day.get("start"):
        return {"day": d.isoformat(), "error": "no plan was written for this day"}
    got = live_day.run(d=d, **lists(day))
    if "day_trades" not in got or day.get("state") == "official":
        return got
    before = (day.get("start") or {}).get("nav") or SWING_CAPITAL
    gain = got["swing_result"] + got["held_result"] + got["sold_result"]
    waits = sum(t.get("result") or 0 for t in got.get("held", []) if t["symbol"] == momentum_book.cfg().get("idle"))
    day |= {"state": "first" if d < now().date() or got["time"] >= "15:41" else "live", "seen": got["time"], "net": got["day_trades_net"], "nifty": got["nifty_from_open_pct"],
            "trades": [{"s": t["symbol"], "q": t.get("qty"), "open": t.get("opening_price"), "sold": t.get("sold"), "p0916": t.get("price_0916"), "back": t.get("price"),
                        "at": t.get("time"), "how": HOW.get(t["status"], t["status"]), "net": t.get("net"), "path": t.get("path", [])} for t in got["day_trades"]],
            "swing": {"before": before, "gain": gain, "nav": before + gain} | _at_work(data, d.isoformat(), waits) | _by_stock(got), "old_gain": got["old_swing_result"],
            "sold_old": [{"s": t["symbol"], "q": t["qty"], "px": t.get("sold")} for t in got["old_swing"] if "sold" in t]} | ({"stay": got["stay"]} if got.get("stay") else {})
    if got.get("calls"):
        day["calls"] = [{"s": c["symbol"], "c": c["call"], "m": c.get("move_pct"), "ok": c.get("hit")} for c in got["calls"]["list"]]
    s = day["swing"]
    got["on_1_lakh"] = round((day["net"] / CAPITAL + (gain - s.get("interest", 0)) / (before * s.get("work", 1))) / 2 * CAPITAL)
    save_first = chain(data)
    return got | {"rs_1_lakh_is_now": save_first, "score": score(data), "expected_day_trades": (day.get("plan") or {}).get("expected")}


# ------------------------------------------------------------------ the evening: NSE's official file

def _note(text: str | None) -> str:
    """An order's note in plain words."""
    t = text or ""
    if m := re.match(r"rank (\d+): (.*)", t):
        return f"Number {m[1]} of 200: {m[2]}"
    if m := re.match(r"money in stocks (\d+)% -> (\d+)%: (.*)", t):
        return f"{'Less' if int(m[2]) < int(m[1]) else 'More'} money in stocks ({m[2]}%): {m[3]}"
    return {"no longer in the list": "No longer among the best 20", "back to an equal part": "Back to an equal part"}.get(t, t[:1].upper() + t[1:])


def _loss(kind: str, x: dict, why: str = "") -> dict:
    says = "" if x["net"] >= 0 else "; ".join([why or x.get("why") or "", *x.get("warnings", [])]).strip("; ")
    out = {"b": kind, "s": x["symbol"], "net": round(x["net"]), "p": [round(x["parts"][k]) for k in autopsy.PARTS], "why": says[:1].upper() + says[1:]}
    return out | {k: round(x[k]) for k in ("too_big", "late_1_min") if x.get(k)}


def _joined(rows: list[dict]) -> list[dict]:
    """A stock bought in several steps and sold on one day gives one line."""
    out: dict[str, dict] = {}
    for x in rows:
        y = out.setdefault(x["symbol"], {"symbol": x["symbol"], "net": 0.0, "parts": dict.fromkeys(autopsy.PARTS, 0.0), "how": x["how"], "warnings": x.get("warnings", [])})
        y["net"] += x["net"]
        y["parts"] = {k: y["parts"][k] + x["parts"][k] for k in autopsy.PARTS}
    for y in out.values():
        y["why"] = autopsy.SAYS[min(y["parts"], key=y["parts"].get)] if y["net"] < 0 else ""
    return list(out.values())


def book(con: sqlite3.Connection, data: dict, out: dict) -> dict:
    """One evening of cloud_day.run into the records: that day, what we hold now and the next day's orders."""
    d, day = out["upto"], day_of(data, out["upto"])
    trades, w, main = out["day_trades"][-1], out["where_money_went"], out["momentum"]["main"]
    was = day.get("state")
    day |= {"state": "official", "late": day.get("late", not (day.get("plan") or {}).get("trades")), "net": round(trades["net"], 2), "crowd": trades.get("crowd_trap_net"), "trades": [
        {"s": t["symbol"], "q": t["qty"], "sold": t["sold"], "p0916": t["price_0916"], "back": t["bought"], "at": t["time"], "how": HOW.get(t["why"], t["why"]), "net": round(t["net"] or 0, 2)}
        for t in trades["trades"]]} | ({"stay": trades["stay"]} if trades.get("stay") else {})
    wrong = {(x["symbol"], x["call"]): x["why"] for x in (out.get("wrong") or {}).get("list", [])}
    calls = out["calls"][-1]
    if calls.get("calls"):
        day["calls"] = [{"s": c["symbol"], "c": c["call"], "m": c["move_pct"], "ok": bool(c["hit"]), "why": wrong.get((c["symbol"], c["call"]), "")} for c in calls["calls"]]
        day["risers"] = calls.get("all_stocks_up_pct")
    navs = {b: [r[0] for r in con.execute(f"SELECT SUM(nav) FROM mom_nav WHERE {momentum_book.BOOKS[b]} AND date<=? GROUP BY date ORDER BY date DESC LIMIT 2", (d,))] for b in ("main", "calm")}
    before = navs["main"][1] if len(navs["main"]) > 1 else SWING_CAPITAL
    calm = navs["calm"] + [SWING_CAPITAL] if len(navs["calm"]) == 1 else navs["calm"] or [0, 0]
    by = {k: v for k, v in (day.get("swing") or {}).items() if k == "by"} if was in ("first", "official") else {}                  # worked out at the closing prices
    day["swing"] = by | _at_work(data, d, main.get("interest", {}).get(d, 0)) | {"before": round(before), "nav": round(navs["main"][0]), "gain": round(navs["main"][0] - before), "calm": round(calm[0]), "calm_gain": round(calm[0] - calm[1])}
    done: dict[tuple, dict] = {}
    for o in (o for o in main["orders"] if o["status"] == "filled" and o["fill_date"] == d):                       # both halves traded the same stock: one line
        x = done.setdefault((o["side"], o["symbol"]), {"do": o["side"].lower(), "s": o["symbol"], "q": 0, "px": 0.0, "pnl": o["pnl"] and 0.0, "why": _note(o["note"])})
        x["px"], x["q"], x["pnl"] = (x["px"] * x["q"] + o["fill_price"] * o["qty"]) / (x["q"] + o["qty"]), x["q"] + o["qty"], x["pnl"] if o["pnl"] is None else (x["pnl"] or 0) + o["pnl"]
    day["orders"] = [x | {"px": round(x["px"], 2)} for x in done.values()]
    rows = [_loss("day", x, wrong.get((x["symbol"], "SHORT"), "")) for x in w.get("day trades", {}).get("list", [])]
    rows += [_loss("swing", x) for x in _joined([x for x in w.get("swing", {}).get("list", []) if x.get("to") == d and x["symbol"] != momentum_book.cfg().get("idle")])]
    rows += [_loss("old", x) for x in w.get("older swing", {}).get("list", []) if x.get("to") == d]
    if any(c.get("ok") is None for c in day.get("chart", {}).get("calls", [])):
        _chart(con, day)
    for name, kind in (("swing", "swing"), ("swing, calm", "calm")):
        if t := w.get(name, {}).get("today"):
            cause = min(t["parts"], key=t["parts"].get)
            worst = ", ".join(f"{x['symbol']} {x['net']:+,.0f}" for x in t.get("worst", []))
            rows.append(_loss(kind, {"symbol": "all stocks, this day", "net": t["net"], "parts": t["parts"], "why": f"{autopsy.SAYS[cause]}. Worst: {worst}"}) | {"all": True})
    said = {(x["b"], x["s"]): x for x in day.get("loss", [])}                           # texts written by hand stay when the evening is worked out again
    day["loss"] = [x | {k: v for k, v in said.get((x["b"], x["s"]), {}).items() if k in ("say", "learn")} for x in rows]
    day["alerts"] = out.get("momentum_alerts") or {}
    _older(data, day, out.get("old_swing") or [])
    _now(con, data, out)
    _next(data, out)
    return day


def paths(con: sqlite3.Connection, data: dict) -> None:
    """The prices of each day trade every five minutes, for the picture of the day. NSE deletes them after about 20 days, so they are kept here."""
    for ds, day in data["days"].items():
        for t in (t for t in day.get("trades", []) if t.get("sold") and t.get("at") and not t.get("path")):
            first = calendar.timegm(date.fromisoformat(ds).timetuple())
            rows = [((ts - first) // 60, o, 0, 0, c) for ts, o, c in con.execute("SELECT ts, open, close FROM intraday_bars WHERE symbol=? AND ts>=? AND ts<? ORDER BY ts", (t["s"], first + 33300, first + 55800))]
            if rows:
                t["path"] = live_day.path(rows, int(t["at"][:2]) * 60 + int(t["at"][3:5]))
    for day in data["days"].values():
        if day.get("state") == "official" and (x := early(day)):
            day["early"] = x


LEAVE_AT = (1000, 1500, 2000)                # rupees on 1 lakh; the user asked on 31 December 2026 why we do not leave with a profit


def early(day: dict) -> dict:
    """What the day trades would have brought had we left all of them as soon as they stood at +1,000, 1,500 or 2,000 rupees together. Only watched:
    on 735 past days it earned less, or no more, than waiting until 15:00 (research/ideas_log.md, 31 December 2026). In steps of 5 minutes.
    What the live rule day_brain.keep_profit did stands in day["stay"]."""
    rows = [t for t in day.get("trades", []) if t.get("path") and t.get("net") is not None]
    if not rows or len(rows) < len([t for t in day["trades"] if t.get("sold")]):
        return {}
    slip, run = 1 + charges.slippage_pct("equity_intraday") / 100, []
    for i in range(max(len(t["path"]) for t in rows)):
        run.append(sum(t["net"] if i >= len(t["path"]) - 1 else (t["sold"] - t["path"][i] * slip) * t["q"]
                       - charges.round_trip("equity_intraday", t["sold"], t["path"][i] * slip, t["q"], "SHORT").total for t in rows))
    end, top = sum(t["net"] for t in rows), max(range(len(run)), key=lambda i: run[i])
    return {"best": round(run[top]), "at": f"{(560 + 5 * top) // 60:02d}:{(560 + 5 * top) % 60:02d}",
            "left": {str(x): round(next((v for v in run if v >= x), end)) for x in LEAVE_AT}}


def _chart(con: sqlite3.Connection, day: dict) -> None:
    """The older chart calls: Rs 1 lakh each from the close before to this close, Rs 250 of costs."""
    for c in day["chart"]["calls"]:
        r = con.execute("SELECT close, prev_close FROM daily_bars WHERE symbol=? AND date=?", (c["s"], day["day"])).fetchone()
        if r and r[1]:
            move = r[0] / r[1] - 1
            c |= {"close": r[0], "m": round(move * 100, 2), "ok": move > 0 if c["c"] == "UP" else move < 0, "pnl": round((move if c["c"] == "UP" else -move) * CAPITAL - 250)}
    day["chart"]["net"] = sum(c.get("pnl") or 0 for c in day["chart"]["calls"])


def _older(data: dict, day: dict, rows: list[dict]) -> None:
    mine = {(r["s"], r["bought"]): r for r in data["old"]}
    for x in rows:
        r = mine.get((x["symbol"], x["bought"]))
        if r:
            r |= {"state": "sold" if x["status"] == "closed" else "open", "px": round(x["price"], 2), "sold": x["sold_on"], "pnl": round(x["pnl"]), "why": HOW.get(x["why"], x["why"] or "")}
    day["sold_old"] = [{"s": x["symbol"], "q": x["qty"], "px": round(x["price"], 2), "pnl": round(x["pnl"])} for x in rows if x["sold_on"] == day["day"]]
    if rows:
        day["old_total"] = sum(r.get("pnl") or 0 for r in data["old"])


def _now(con: sqlite3.Connection, data: dict, out: dict) -> None:
    why = {r[0]: _note(r[1]) for r in con.execute("SELECT symbol, note FROM mom_orders WHERE half<10 AND side='BUY' AND status='filled' AND note LIKE 'rank%' ORDER BY id")}
    held: dict[str, dict] = {}
    for p in out["momentum"]["main"]["positions"]:                                     # a stock held by both halves of the book is one line
        x = held.setdefault(p["symbol"], {"s": p["symbol"], "q": 0, "paid": 0.0, "on": p["opened"], "now": p["close"] or p["avg_price"], "pnl": 0.0, "why": why.get(p["symbol"], ""),
                                          "fund": p.get("fund")})
        x["q"], x["paid"], x["pnl"], x["on"] = x["q"] + p["qty"], x["paid"] + p["qty"] * p["avg_price"], x["pnl"] + p["pnl"], min(x["on"], p["opened"])
    every = [{k: v for k, v in x.items() if k != "paid"} | {"buy": round(x["paid"] / x["q"], 2), "pnl": round(x["pnl"])} for x in held.values()]
    rows = [{k: v for k, v in x.items() if k != "fund"} for x in every if not x["fund"]]
    main, calm = (out["momentum"][b] for b in ("main", "calm"))
    data["now"] |= {"day": out["upto"], "held": sorted(rows, key=lambda x: -x["pnl"]), "funds": sorted((x for x in every if x["fund"]), key=lambda x: x["fund"], reverse=True), "nav": round(main["nav"]["nav"]), "work": momentum_book.at_work(0, out["upto"]), "cash": round(main["nav"]["cash"]), "realised": round(main["realised"]),
                    "calm": {"nav": round(calm["nav"]["nav"]) if calm["nav"] else None, "held": sorted(p["symbol"] for p in calm["positions"])},
                    "brake": [{k: b.get(k) for k in ("share", "swing_pct", "weak")} for b in (main.get("brake") or {}).values()]}


def _next(data: dict, out: dict) -> None:
    """The next session: its swing orders and what we hold before it."""
    mine = data["now"]["held"] + data["now"].get("funds", [])
    day, held = day_of(data, out["next_day"]), {x["s"]: x["q"] for x in mine}
    each: dict[tuple, int] = {(p["half"], p["symbol"]): p["qty"] for p in out["momentum"]["main"]["positions"]}
    todo: dict[tuple, dict] = {}
    for o in out["momentum"]["main"]["orders"]:
        if o["status"] == "pending":                                                                                # an order of both halves is one line
            s, what = o["symbol"], o["side"].lower()
            x = todo.setdefault((what, s), {"do": what, "s": s, **({"q": 0, "of": held.get(s, 0)} if what == "sell" else {"money": 0}), "why": _note(o["note"])})
            if what == "sell":
                x["q"] += o["qty"] or each.get((o["half"], s), 0)
            else:
                x["money"] += round(o["target_value"])
    old = [r for r in data["old"] if r["state"] == "open"]
    plan = day.setdefault("plan", {})
    plan["swing"] = sorted(todo.values(), key=lambda x: (x["do"] == "buy", x["s"]))
    plan["old"] = [{"s": r["s"], "q": r["q"], "why": r.get("end") or "its old rule is switched off"} for r in old if (r.get("feed") or {}).get("sell_on") == out["next_day"]]
    day["start"] = {"nav": data["now"]["nav"], "calm": data["now"]["calm"]["nav"], "held": [[x["s"], x["q"], x["now"]] for x in mine],
                    "old": [[r["s"], r["q"], r["px"]] for r in old]}


def evening(con: sqlite3.Connection, data: dict, upto: date) -> dict:
    """Every session whose official books are still missing, the oldest first, each worked out by itself."""
    done, waiting = [], []
    for d in cloud_day.sessions(upto):
        ds = d.isoformat()
        if data["days"].get(ds, {}).get("state") == "official" and d != upto:
            continue
        was = data["days"].get(ds, {})
        plan, stood = was.get("plan") or {}, [t["s"] for t in was.get("trades", [])]                   # a day booked again keeps its trades
        feed = [r["feed"] for r in data["old"] if r.get("feed") and r["bought"] <= ds]
        cloud_day.start_clean(con)
        out = cloud_day.run(con, d, [d], feed or None, {"short": [t["s"] for t in plan.get("trades", [])] or stood, **{k: (plan.get("calls") or {}).get(k, []) for k in ("up", "down")}}, look_up=d == upto)
        if ds in out.get("not_published", []) or out.get("error") or not out["day_trades"]:
            waiting.append(ds)
            continue
        book(con, data, out)
        done.append(ds)
        paths(con, data)
    chain(data)
    markets(con, data, done[-1] if done else "")
    if not done:
        return {"booked": [], "not_published": waiting}
    day = data["days"][done[-1]]
    data["now"]["checks"], data["now"]["checked"] = checks.run(con, data, done[-1]), now().strftime("%Y-%m-%dT%H:%M")
    n = day_of(data, next_trading_day(date.fromisoformat(done[-1])))
    return {"booked": done, "not_published": waiting, "score": score(data), "earned_on_1_lakh": day.get("earned"), "day_trades": day["trades"], "net": day["net"],
            "expected": (day.get("plan") or {}).get("expected"), "swing": day["swing"], "orders_today": day["orders"], "sold_old": day["sold_old"], "alerts": day["alerts"], "loss": day["loss"],
            "wrong_calls": [c for c in day.get("calls", []) if c["ok"] is False], "calls_right": f"{sum(bool(c['ok']) for c in day.get('calls', []))} of {len(day.get('calls', []))}",
            "tomorrow": {"day": n["day"], "swing": n["plan"].get("swing", []), "old": n["plan"].get("old", [])}, "brake": data["now"]["brake"],
            "checks_failed": [c for c in data["now"]["checks"] if c["ok"] is False], "checks_passed": sum(c["ok"] is True for c in data["now"]["checks"])}


# ------------------------------------------------------------------ words

def note(data: dict, x: dict) -> dict:
    """Texts for one day. Lists are added to (the same text only once), a text replaces the one before, an empty text takes it away."""
    if x.get("tests"):
        data["now"]["tests"] = x["tests"] | {"at": now().strftime("%Y-%m-%dT%H:%M")}
        new = checks.tests(data["now"])
        data["now"]["checks"] = [c for c in data["now"].get("checks", []) if c["what"] != new["what"]] + [new]
    if not x.get("day"):
        return {"tests": data["now"].get("tests")}
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", x["day"]):
        raise SystemExit("day must look like 2026-12-30")
    day, unknown = day_of(data, x["day"]), []
    for k, field in (("head", "head"), ("chart", "chart"), ("swing", "swing_say")):
        if k in x:
            day[field] = x[k]
    for t in x.get("learned", []):
        if t not in day.setdefault("learned", []):
            day["learned"].append(t)
    plan = day.get("plan") or {}
    for s, t in (x.get("news") or {}).items():
        rows = [r for part in ("trades", "swing", "old") for r in plan.get(part, []) if r["s"] == s]
        for r in rows:
            r["news"] = t
        if not rows:
            plan.setdefault("held_news", {})[s] = t
            day["plan"] = plan
    for key, field in (("why", "say"), ("learn", "learn")):
        for s, t in (x.get(key) or {}).items():
            rows = [r for r in day.get("loss", []) if r["s"] == s]
            for r in rows:
                r[field] = t
            for r in [r for r in day.get("calls") or [] if key == "why" and r["s"] == s and not r["ok"]]:
                r["why"] = t
                rows.append(r)
            unknown += [] if rows else [f"{key}: {s}"]
    return {"day": x["day"], "not_found": unknown}


def main(step: str, day: date | None = None, text_file: str | None = None, skip: list[str] | None = None) -> None:
    from . import engine
    from .db import session
    data, t = load(), now()
    if step == "note":
        x = json.loads(Path(text_file).read_text())                        # one day, or a list of days
        out = {"notes": [note(data, y) for y in (x if isinstance(x, list) else [x])]}
    elif step == "build":
        out = {"score": score(data)}
    else:
        engine.refresh_holidays()
        today = day or t.date()
        if step == "morning":
            today = day or (today if is_trading_day(today) and t.strftime("%H:%M") < "15:30" else next_trading_day(today))
            with session() as con:
                out = morning(con, data, today, skip)
        elif step == "live":
            out = live(data, today) if is_trading_day(today) else {"day": today.isoformat(), "trading_day": False}
        elif step == "evening":
            with session() as con:
                out = evening(con, data, day or (today if t.strftime("%H:%M") >= cloud_day.PUBLISHED and is_trading_day(today) else previous_trading_day(today)))
        else:
            raise SystemExit("site-morning, site-live, site-evening, site-note or site-build")
    print(json.dumps(out | {"files": save(data)}, indent=1, default=str, ensure_ascii=False))
