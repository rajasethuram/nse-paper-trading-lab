"""The paper test runs by itself on a free server of GitHub (.github/workflows/lab.yml): no phone, no laptop, no Claude.

  python -m tradelab online                 do what is due now: the plan before the open, live prices, the official books, tomorrow's plan
  python -m tradelab online --file X.json   add texts to the website (the same as site-note)
  python -m tradelab online --all           build every page again, also those that change only in the evening
  python -m tradelab online-show [--date D] open the newest records of the website and print one day, tomorrow's plan and the server's starts
  python -m tradelab online-link            make the key if there is none, and show the owner's private link

The code is public, the figures are not. They stand on the branch gh-pages in locked files (records.bin, and those of market_pages.py): gzip inside AES-256-GCM. The key is the
repository's secret LAB_KEY (elsewhere: the file online.key next to the data). The owner's private link carries it behind the # sign, and a browser
never sends that part to a server. The server's log is public too, so nothing about trades is ever printed: a fault goes into the locked records and
stands on the website. Paper trading only: nothing here places an order.
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import re
import secrets
import subprocess
import time
import traceback
from datetime import date, datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import cloud_day, config, engine, handover, market_pages, momentum_book, screens, website
from .data import store
from .db import kv_get, kv_set, session
from .market import is_trading_day, next_trading_day, now, previous_trading_day

BRANCH, LOCKED, REF = "gh-pages", "records.bin", "refs/online/page"
SITE = "https://rajasethuram.github.io/nse-paper-trading-lab/"
ALWAYS = {".nojekyll": b"", "robots.txt": b"User-agent: *\nDisallow: /\n"}
REPO = Path(__file__).resolve().parent.parent
PRICES = {"announcements", "big_deals", "corp_actions", "daily_bars", "delivery", "fii_dii", "fo_bars", "fo_facts", "fo_summary", "index_bars", "limits", "participant_oi", "sectors"}    # NSE's public files
PAGES = re.compile(r"(?:records|market|stocks|bets|now|minutes|evening|options|strategies|books|(?:c|page)-\d\d|before-[a-z]{3})\.bin|charts\.js")     # what stays on the branch when a start does not write it again
CHARTS = website.HERE / "web" / "vendor" / "lightweight-charts.standalone.production.js"


# ------------------------------------------------------------------ the lock

def key() -> bytes | None:
    """32 bytes, written as the 43 letters of the private link. The whole link is taken as well."""
    f = config.ROOT / "online.key"
    text = os.environ.get("LAB_KEY", "") or (f.read_text() if f.exists() else "")
    if not text.strip():
        return None
    if not (m := re.search(r"(?:^|k=)([\w-]{43})$", text.strip())):
        raise SystemExit("LAB_KEY is not complete: it has 43 letters, the end of the private link")
    return base64.urlsafe_b64decode(m[1] + "=")


def link() -> str:
    f = config.ROOT / "online.key"
    if key() is None:
        f.write_text(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=") + "\n")
        f.chmod(0o600)
    return f"{SITE}#k={base64.urlsafe_b64encode(key()).decode().rstrip('=')}"


def lock(plain: bytes, k: bytes) -> bytes:
    iv = os.urandom(12)
    return iv + AESGCM(k).encrypt(iv, gzip.compress(plain, 9, mtime=0), None)


def unlock(blob: bytes, k: bytes) -> bytes:
    try:
        return gzip.decompress(AESGCM(k).decrypt(blob[:12], blob[12:], None))
    except InvalidTag:
        raise SystemExit("LAB_KEY does not open the records: it is not the key of the private link") from None


# ------------------------------------------------------------------ the page's branch

def git(*args: str, data: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO), *args], input=data, capture_output=True, check=check)


def fetch() -> tuple[str, bytes | None]:
    """The newest state of the page: its commit and the locked records."""
    git("fetch", "-q", "origin", f"+refs/heads/{BRANCH}:{REF}", *(["--depth=1"] if os.environ.get("GITHUB_ACTIONS") else []))
    head = git("rev-parse", REF).stdout.decode().strip()
    got = git("show", f"{head}:{LOCKED}", check=False)
    return head, got.stdout if got.returncode == 0 else None


def publish(head: str, files: dict[str, bytes], words: str) -> bool:
    """The page's branch is always one single commit: a locked file changes completely each time, so older versions would only pile up.
    Files that are not given stay as they are. False: somebody else changed the page in between."""
    rows = {n: x.split()[2] for x, _, n in (r.partition("\t") for r in git("ls-tree", head).stdout.decode().splitlines()) if PAGES.fullmatch(n)}
    rows |= {n: git("hash-object", "-w", "--stdin", data=b).stdout.decode().strip() for n, b in {**ALWAYS, **files}.items()}
    tree = git("mktree", data="".join(f"100644 blob {h}\t{n}\n" for n, h in sorted(rows.items())).encode()).stdout.decode().strip()
    who = ["-c", "user.name=paper trading lab", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"] if os.environ.get("GITHUB_ACTIONS") else []
    commit = git(*who, "commit-tree", tree, "-m", words).stdout.decode().strip()
    return git("push", "-q", f"--force-with-lease=refs/heads/{BRANCH}:{head}", "origin", f"{commit}:refs/heads/{BRANCH}", check=False).returncode == 0


# ------------------------------------------------------------------ what is due

def due(data: dict, t: datetime) -> list[str]:
    """The jobs of this moment. Each may run any number of times, so a late or a missed start of the server does no harm."""
    d, clock, days = t.date(), t.strftime("%H:%M"), data["days"]
    official = lambda x: (days.get(x.isoformat()) or {}).get("state") == "official"  # noqa: E731
    open_day = is_trading_day(d)
    if open_day and "09:00" <= clock < cloud_day.PUBLISHED:
        return ["live"] if clock >= "09:16" else []
    last = d if open_day and clock >= cloud_day.PUBLISHED else previous_trading_day(d)
    out = [] if official(last) else ["evening"]
    if open_day and clock < "09:00":
        return [*out, "morning"]
    plan = (days.get(next_trading_day(last).isoformat()) or {}).get("plan") or {}
    return out + ([] if plan.get("trades") and not plan.get("missing") else ["tomorrow"])          # NSE's futures and options come later in the evening


def step(name: str, con, data: dict, t: datetime) -> str:
    """One job. Returns what went wrong, or an empty text. A file NSE has not published yet is no fault: the next start looks again."""
    d = t.date()
    try:
        if name == "live":
            return website.live(data, d).get("error", "")
        if name == "evening":
            website.evening(con, data, d if is_trading_day(d) and t.strftime("%H:%M") >= cloud_day.PUBLISHED else previous_trading_day(d))
        elif name == "morning":
            return website.morning(con, data, d).get("error", "")
        else:
            website.morning(con, data, next_trading_day(d))
    except Exception:  # noqa: BLE001
        return traceback.format_exc()[-1500:]
    return ""


def last_time(name: str) -> dict:
    """A file as the website shows it now."""
    got = git("show", f"{REF}:{name}.bin", check=False)
    return json.loads(unlock(got.stdout, key())) if got.returncode == 0 else {}


def market_side(con, data: dict, t: datetime, did: list[str]) -> tuple[list[str], str]:
    """The pages about the whole market: files to publish, and what went wrong. They never stand in the way of the books."""
    names, trouble = [], ""
    try:
        x = market_pages.live(t)
        data["now"]["market"], trouble = market_pages.brief(x), x.get("missing", "")
        names.append("market")
    except Exception:  # noqa: BLE001
        trouble = traceback.format_exc()[-1500:]
    try:
        if did != ["live"] or not data["now"].get("prices"):                                  # during the day nothing of this changes
            names += market_pages.bets(con)
            if (newest := market_pages.newest(con)) != data["now"].get("prices"):
                names += market_pages.stocks(con, {"days": dict(sorted(data["days"].items(), reverse=True)), "now": data["now"], "past": data.get("past")}, last_time("stocks"))
                data["now"]["prices"] = newest
    except Exception:  # noqa: BLE001
        trouble = trouble or traceback.format_exc()[-1500:]
    return names, trouble


OWN = ("trades", "predictions", "mom_positions", "mom_orders", "mom_nav", "log", "kv")          # our own books. The server's database forgets them, so a locked file keeps them


def dark_side(con, data: dict, did: list[str], fresh: bool) -> tuple[list[str], str]:
    """The answers for the dark pages (screens.py). fresh: the prices of a new day are there, so the slow pages are worked out again too."""
    try:
        if con.execute("SELECT 1 FROM mom_nav LIMIT 1").fetchone():
            books = {t: [[c[0] for c in con.execute(f"SELECT * FROM {t} LIMIT 0").description], [list(r) for r in con.execute(f"SELECT * FROM {t}")]] for t in OWN}
            names = [market_pages.write("books", books)]
        else:
            books, names = last_time("books"), []
        near = lambda n: json.loads(market_pages.file(n).read_text()) if market_pages.file(n).exists() else last_time(n)  # noqa: E731
        records = [json.loads(x.rstrip(",")) for x in website.file().read_text().splitlines()[1:-1]]
        files, said = screens.answers(records, near("market"), near("stocks"), books, fresh or did != ["live"])
        for n, x in files.items():
            market_pages.file(n).write_bytes(x)
        print(said if not os.environ.get("GITHUB_ACTIONS") else f"{len(files)} files", flush=True)          # the server's log is public
        return names + list(files), "" if "now" in files else said[-1500:]
    except Exception:  # noqa: BLE001
        return [], traceback.format_exc()[-1500:]


def old_devices(data: dict) -> str:
    """The old practice trades of the phone and the Mac, as soon as they have handed them over. Only the lab's cloud folder can open them."""
    private = config.ROOT / "handover.pem"
    if not private.exists() or len(data["now"].get("devices", [])) == 2:
        return ""
    try:
        got = handover.received(private)
        if set(got) - set(data["now"].get("devices", [])):
            print(f"old practice trades taken over: {website.take_over(data, got)}", flush=True)
        return ""
    except Exception:  # noqa: BLE001
        return traceback.format_exc()[-1500:]


def only_prices(con) -> None:
    """What the server keeps until its next start: NSE's public files, no trades and no decisions."""
    for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if table not in PRICES:
            con.execute(f"DELETE FROM {table}")
    con.commit()
    con.execute("VACUUM")


def main(text_file: str | None = None, every: bool = False, again: bool = False) -> None:
    """again: book the last evening once more, after a rule was changed before the next open."""
    k = key()
    if k is None:
        print("No key yet. The owner adds it once: Settings, Secrets and variables, Actions, New repository secret, name LAB_KEY.")
        return
    engine.refresh_holidays()
    if again and is_trading_day(now().date()) and "09:00" <= now().strftime("%H:%M") < cloud_day.PUBLISHED:
        print("The market is open: its orders are fixed until the evening.")
        return
    for _ in range(4):
        head, blob = fetch()
        if blob:
            website.file().write_bytes(unlock(blob, k))
        elif os.environ.get("GITHUB_ACTIONS"):                                             # never start a new history by accident
            print(f"The branch {BRANCH} has no {LOCKED}. Put the records there first: scripts/cloud.sh online")
            return
        data, t, did, trouble, names, files = website.load(), now(), [], "", [], {}
        with session() as con:
            momentum_book._ensure(con)
            before = (store.daily_dates(con) or [""])[-1]
            if data["now"].get("decided"):
                kv_set(con, "mom_decided", data["now"]["decided"])                     # past decisions belong to the records, prices to the database
                con.commit()
            if every:
                data["now"]["prices"] = ""
            for name in ["note"] if text_file else (["evening", *(x for x in due(data, t) if x != "evening")] if again else due(data, t) or (["pages"] if every else [])):
                start, fault = time.time(), ""
                if name == "note":
                    x = json.loads(Path(text_file).read_text())
                    website.note(data, x) if isinstance(x, dict) else [website.note(data, y) for y in x]
                elif name != "pages":
                    fault = step(name, con, data, t)
                    trouble = trouble or fault
                did.append(name)
                print(f"{name}: {'a fault, see the website' if fault else 'done'}, {time.time() - start:.0f} seconds", flush=True)
            if did and not text_file:
                website.paths(con, data)
                names, fault = market_side(con, data, t, did)
                trouble = trouble or fault or old_devices(data)
                print(f"the market pages: {'a fault, see the website' if fault else 'done'}", flush=True)
            data["now"]["decided"] = kv_get(con, "mom_decided") or data["now"].get("decided") or ""
            last = (store.daily_dates(con) or [""])[-1]
        if not did:
            print("Nothing is due now.")
            return
        if did != ["note"]:
            at, where = t.strftime("%Y-%m-%dT%H:%M"), "GitHub" if os.environ.get("GITHUB_ACTIONS") else "Claude"
            starts = [x for x in (data["now"].get("server") or {}).get("starts", []) if x[0][:10] == at[:10]]
            data["now"]["server"] = {"at": at, "did": did, "trouble": trouble, "where": where, "starts": [*starts, [at, where, " + ".join(did)]]}
        was = data["now"].get("updated") or ""
        if blob and was and was[:10] < t.date().isoformat():                               # the first start of a day keeps the records of the day before
            files[f"before-{date.fromisoformat(was[:10]):%a}.bin".lower()] = blob
        page, records = website.save(data)
        mine = Path(records).read_bytes()                                                  # kept here: another command may write the same file before we publish
        if did != ["note"]:
            with session() as con:
                extra, fault = dark_side(con, data, did, every or "stocks" in names)
            names += extra
            print(f"the dark pages: {'a fault, see the website' if fault else 'done'}", flush=True)
            if fault and not trouble:
                data["now"]["server"]["trouble"] = fault
                page, records = website.save(data)
                mine = Path(records).read_bytes()
        files |= {"index.html": Path(page).read_bytes(), "more.html": Path(page).with_name("more.html").read_bytes(), "charts.js": CHARTS.read_bytes(), LOCKED: lock(mine, k)}
        files |= {f"{n}.bin": lock(market_pages.file(n).read_bytes(), k) for n in names}
        if publish(head, files, f"{', '.join(did)}, {t:%d %b %H:%M}"):
            print("The website is updated.")
            break
        print("The website changed in between: once more.")
    if did != ["note"] and did != ["live"]:
        from . import live_feed
        try:
            with session() as con:
                if live_feed.desk(con, k):
                    print("The live server has the newest daily prices.", flush=True)
        except Exception as exc:  # noqa: BLE001  (the page itself is up to date)
            print(f"The live server's base file: a fault ({type(exc).__name__})", flush=True)
    if last != before and os.environ.get("GITHUB_OUTPUT"):
        with session() as con:
            only_prices(con)
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"prices={last}\n")


def show(day: str | None = None) -> dict:
    """The newest records of the website, opened here. Never on the server: its log is public."""
    if os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("not here: this log is public")
    data = website.load(unlock(fetch()[1], key()).decode())                              # not through the file: a start that is running at this moment works with it
    ds = day or max(d for d, x in data["days"].items() if d <= now().date().isoformat())
    nxt = next_trading_day(datetime.fromisoformat(ds).date()).isoformat()
    return {"server": data["now"].get("server"), "score": website.score(data), "checks": data["now"].get("checks"), "brake": data["now"].get("brake"),
            "today": data["days"].get(ds), "next": data["days"].get(nxt)}
