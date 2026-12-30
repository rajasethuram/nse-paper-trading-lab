p="/home/user/nse-paper-trading-lab/tradelab/momentum_book.py"; s=open(p).read()
def rep(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a[:90]); s=s.replace(a,b)
rep('''"""Momentum paper book: the one rule that passed the 7-year test (tradelab/research_edge.py).

Rule (research_edge 'mom12', adopted 27 Dec 2026):
  - universe: the 200 most traded stocks (125-day average turnover), price >= Rs 20, a year of history
  - score: 12-month return skipping the last month, on split/bonus-adjusted prices
  - hold the top 20, equal money each
''','''"""Momentum paper book: the swing trades of the lab.

Main book since 30 Dec 2026, `rule = "own"` (tradelab/own_strength.py, research/swing_own_strength_2026-12-30.md):
  - universe: the 200 most traded stocks (125-day average turnover), price >= Rs 20, a year of history
  - score: how much a stock rose in a year on its own, beyond its usual share of the market's move, compared with how much that part swings
  - hold the top 20, equal money each; a stock that stays is only traded when it is more than a quarter away from its equal part
  - brakes: the money in stocks is 25% / yearly swing of these 20 (at most all of it) and half of that while Nifty closes below its 200-day
    average; looked at every 5 sessions, changed by 20 points or more. In 20 years the worst fall was 44% instead of 79%
Before that day, and still in the calm trial, `rule = "plain"` (research_edge 'mom12', adopted 27 Dec 2026):
  - score: 12-month return skipping the last month, on split/bonus-adjusted prices; names that stay in the top 20 are kept as they are
Both rules:
''')
rep('''    day: 0.6 to 0.9 points a year better in both test periods (research/buy_at_the_close_2026-12-29.md)
  - names that stay in the top 20 are kept as they are (no extra trading)
Paper only. Evidence, not a promise: the 7-year test had drops of about 40% along the way.

Calm version (trial from 28 Dec 2026, research/momentum_calm_2026-12-28.md): the same rule, but the wildest third of the 200
''','''    day: 0.6 to 0.9 points a year better in both test periods (research/buy_at_the_close_2026-12-29.md)
Paper only. Evidence, not a promise.

Calm version (trial from 28 Dec 2026, research/momentum_calm_2026-12-28.md): the plain rule, but the wildest third of the 200
''')
rep('''CALM = 10                                 # halves from 10 up belong to the calm version''','''CRASH = 0.85                              # the average price of a real crash day is at least 15% below the close before
CALM = 10                                 # halves from 10 up belong to the calm version''')
rep('''         "calm_capital": 0, "calm_keep": 0.67}
    c.update(settings().get("momentum_book", {}))
    return c
''','''         "calm_capital": 0, "calm_keep": 0.67, "rule": "own", "rule_from": "2026-12-30", "swing_target": 25, "weak_share": 0.5, "check": 5,
         "step": 0.2, "band": 0.25}
    c.update(settings().get("momentum_book", {}))
    return c


def own_rule(half: int, d: str) -> bool:
    """The main book follows the own-strength rule from rule_from on (earlier days stay as they were); the calm trial keeps the plain rule."""
    c = cfg()
    return half < CALM and c.get("rule") == "own" and d >= c.get("rule_from", "")
''')
rep('''    """The last close we can trust: a sudden unexplained jump is ignored until CONFIRM sessions have confirmed it."""
    bars = con.execute("SELECT date, close FROM daily_bars WHERE symbol=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 8",
                       (symbol, d)).fetchall()[::-1]''','''    """The last close we can trust: a sudden unexplained jump is ignored until CONFIRM sessions have confirmed it. A real crash counts at once."""
    bars = con.execute("SELECT date, open, close, turnover, volume FROM daily_bars WHERE symbol=? AND date<=? AND close>0 ORDER BY date DESC LIMIT 8",
                       (symbol, d)).fetchall()[::-1]''')
rep('''        odd = odd + 1 if abs(b["close"] / good - 1) > JUMP else 0
''','''        odd = odd + 1 if abs(b["close"] / good - 1) > JUMP and not crashed(b, good) else 0
''')
rep('''def _last_close(con, symbol: str, d: str):''','''def crashed(b, before: float) -> bool:
    """A fall that really happened during the day (Satyam 2009, Yes Bank 2020): it opened near the old price, and the shares changed hands
    at an average far below it. A split opens at the new price; a misprinted close does not touch the average."""
    return bool(b["open"] and b["volume"] and b["turnover"] and b["open"] > 0.8 * before and b["turnover"] / b["volume"] < CRASH * before
                and b["close"] < before)


def _last_close(con, symbol: str, d: str):''')
rep('''def picks(con: sqlite3.Connection, d: str, top: int | None = None, universe: int | None = None,
          calm: bool = False) -> list[dict]:
    """Today's top momentum names, using only data up to d's close. calm: leave out the wildest third first."""
''','''def picks(con: sqlite3.Connection, d: str, top: int | None = None, universe: int | None = None,
          calm: bool = False, own: bool = False) -> list[dict]:
    """Today's top names, using only data up to d's close. calm: leave out the wildest third first. own: the own-strength rule."""
''')
rep('''    sc = scores("mom12", k, growth, ret, liq).dropna().nlargest(top)
''','''    if own:
        x = ret[liq].iloc[k - own_strength.YEAR + 1:k + 1].fillna(0).to_numpy()
        value, alone = own_strength.score(x)
        t = pd.DataFrame({"score": value, "own": alone * 25000, "year": (growth.iloc[k][liq] / growth.iloc[k - 252][liq] - 1).to_numpy() * 100}, index=liq)
        t = t.dropna().sort_values("score", ascending=False, kind="stable").head(top)
        return [{"rank": i + 1, "symbol": s, "own_pct": round(float(r["own"]), 1), "year_pct": round(float(r["year"]), 1), "close": float(cls.iloc[k][s])}
                for i, (s, r) in enumerate(t.iterrows())]
    sc = scores("mom12", k, growth, ret, liq).dropna().nlargest(top)
''')
rep('''def _nav(con, half: int, d: str, cash: float) -> tuple[float, float]:''','''def brake(con, d: str, symbols: list[str]) -> dict:
    """How much of the money may be in these stocks at d's close: less when they swing wildly together, half of that in a weak market."""
    from .momentum import _panel
    c = cfg()
    days = [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars WHERE date<=? ORDER BY date DESC LIMIT ?", (d, own_strength.SWING_DAYS))][::-1]
    df = _panel(con, days[0])
    df = df[(df["date"] <= d) & df["symbol"].isin(symbols)]
    x = df.pivot(index="date", columns="symbol", values="ret").reindex(index=days, columns=symbols).fillna(0).to_numpy()
    swing, weak = own_strength.swing(x), weak_market(con, d)
    return {"share": round(own_strength.share(swing, weak, c["swing_target"] / 100, c["weak_share"]), 3), "swing_pct": round(swing * 100, 1), "weak": weak}


def _state(con) -> dict:
    """Own-strength halves: the share of money in stocks, the list it belongs to and when it was last looked at."""
    return json.loads(kv_get(con, "mom_share") or "{}")


def _because(b: dict) -> str:
    return (f"these stocks swing {b['swing_pct']:.0f}% a year" if b["share"] < 1 and b["swing_pct"] > cfg()["swing_target"] else "calm stocks") \\
        + (", Nifty is below its 200-day average" if b["weak"] else "")


def _nav(con, half: int, d: str, cash: float) -> tuple[float, float]:''')
rep('''        con.execute("UPDATE mom_positions SET qty=?, avg_price=? WHERE half=? AND symbol=?",
                    (int(round(p["qty"] / r["factor"])), p["avg_price"] * r["factor"], r["half"], r["symbol"]))
''','''        con.execute("UPDATE mom_positions SET qty=?, avg_price=? WHERE half=? AND symbol=?",
                    (int(round(p["qty"] / r["factor"])), p["avg_price"] * r["factor"], r["half"], r["symbol"]))
        con.execute("UPDATE mom_orders SET qty=CAST(ROUND(qty/?) AS INTEGER) WHERE half=? AND symbol=? AND side='SELL' AND status='pending' AND qty IS NOT NULL "
                    "AND decided_on<?", (r["factor"], r["half"], r["symbol"], r["ex_date"]))
''')
rep('''    buys_left = {}
    for o in pend:
        if o["side"] == "BUY":
            buys_left[o["half"]] = buys_left.get(o["half"], 0) + 1
''','''    buys_left = {}                                            # money still wanted by each half: short cash is shared in proportion
    for o in pend:
        if o["side"] == "BUY":
            buys_left[o["half"]] = buys_left.get(o["half"], 0) + o["target_value"]
''')
rep('''            if o["side"] == "BUY":
                buys_left[o["half"]] -= 1
            continue
''','''            if o["side"] == "BUY":
                buys_left[o["half"]] -= o["target_value"]
            continue
''')
rep('''            px = price * (1 - slip)
            c = ch.fill_charges(PRODUCT, "SELL", px, pos["qty"]).total
            cash[h] += pos["qty"] * px - c
            pnl = pos["qty"] * (px - pos["avg_price"]) - c
            con.execute("DELETE FROM mom_positions WHERE half=? AND symbol=?", (h, o["symbol"]))
            con.execute("UPDATE mom_orders SET status='filled', fill_date=?, fill_price=?, qty=?, charges=?, pnl=? "
                        "WHERE id=?", (d, round(px, 2), pos["qty"], c, round(pnl, 2), o["id"]))
''','''            px = price * (1 - slip)
            n = min(o["qty"], pos["qty"]) if o["qty"] else pos["qty"]            # a number of shares is written only when a part is sold
            c = ch.fill_charges(PRODUCT, "SELL", px, n).total
            cash[h] += n * px - c
            pnl = n * (px - pos["avg_price"]) - c
            if n == pos["qty"]:
                con.execute("DELETE FROM mom_positions WHERE half=? AND symbol=?", (h, o["symbol"]))
            else:
                con.execute("UPDATE mom_positions SET qty=qty-? WHERE half=? AND symbol=?", (n, h, o["symbol"]))
            con.execute("UPDATE mom_orders SET status='filled', fill_date=?, fill_price=?, qty=?, charges=?, pnl=? "
                        "WHERE id=?", (d, round(px, 2), n, c, round(pnl, 2), o["id"]))
''')
rep('''            n = max(buys_left.get(h, 1), 1)
            value = min(o["target_value"], cash[h] / n)
            qty = math.floor(value / (px * 1.0015))
            buys_left[h] = n - 1
''','''            value = min(o["target_value"], cash[h] * o["target_value"] / max(buys_left[h], o["target_value"]))
            qty = math.floor(value / (px * 1.0015))
            buys_left[h] -= o["target_value"]
''')
rep('''    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    if str(half) in last:
        return _sessions(con, last[str(half)], d) >= c["cycle"]
''','''    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    if str(half) in last:
        if own_rule(half, d) and last[str(half)] < c.get("rule_from", ""):       # the list still comes from the old rule: decide anew at once
            return True
        return _sessions(con, last[str(half)], d) >= c["cycle"]
''')
rep('''    c = cfg()
    held = {r["symbol"] for r in con.execute("SELECT symbol FROM mom_positions WHERE half=?", (half,))}
    want = [p["symbol"] for p in top]
    why = {p["symbol"]: f"rank {p['rank']}: {p['mom_12_1_pct']:+.0f}% in the year to last month" for p in top}
    _, nav = _nav(con, half, d, cash)
    sells, buys = sorted(held - set(want)), [s for s in want if s not in held]
''','''    c, own = cfg(), own_rule(half, d)
    held = {r["symbol"]: r["qty"] for r in con.execute("SELECT symbol, qty FROM mom_positions WHERE half=?", (half,))}
    want = [p["symbol"] for p in top]
    why = {p["symbol"]: f"rank {p['rank']}: " + (f"rose {p['own_pct']:+.0f}% in a year on its own, beyond the market's move" if own else
                                                f"{p['mom_12_1_pct']:+.0f}% in the year to last month") for p in top}
    _, nav = _nav(con, half, d, cash)
    b = brake(con, d, want) if own else {"share": 1.0}
    each = round(nav * b["share"] / c["top"], 2)
    sells, buys = sorted(set(held) - set(want)), [s for s in want if s not in held]
''')
rep('''                    "VALUES (?,?,?,'BUY',?,'pending',?)", (d, half, s, round(nav / c["top"], 2), why[s]))
    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    last[str(half)] = d
    kv_set(con, "mom_last_decision", json.dumps(last))
    return {"half": half, "sell": sells, "buy": buys, "keep": sorted(held & set(want))}
''','''                    "VALUES (?,?,?,'BUY',?,'pending',?)", (d, half, s, each, why[s]))
    last = json.loads(kv_get(con, "mom_last_decision") or "{}")
    last[str(half)] = d
    kv_set(con, "mom_last_decision", json.dumps(last))
    out = {"half": half, "sell": sells, "buy": buys, "keep": sorted(set(held) & set(want))}
    if own:
        out["sized"] = [s for s in want if s in held and _resize(con, half, d, s, held[s], each, c["band"], "back to an equal part")]
        state = _state(con)
        state[str(half)] = b | {"looked": d, "names": want}
        kv_set(con, "mom_share", json.dumps(state))
        out["share"] = b["share"]
    return out


def _resize(con, half: int, d: str, symbol: str, qty: int, goal: float, band: float, note: str) -> bool:
    """Queue the part that is too much (sold at the open) or missing (bought at the close), unless the stock is near enough to its goal."""
    price = _last_close(con, symbol, d)
    value = qty * price if price else 0
    if not value or goal <= 0 or abs(value / goal - 1) <= band:
        return False
    if value > goal:
        n = math.floor(qty * (1 - goal / value))
        if n < 1:
            return False
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, qty, status, note) VALUES (?,?,?,'SELL',?,'pending',?)",
                    (d, half, symbol, n, note))
    else:
        con.execute("INSERT OR IGNORE INTO mom_orders(decided_on, half, symbol, side, target_value, status, note) VALUES (?,?,?,'BUY',?,'pending',?)",
                    (d, half, symbol, round(goal - value, 2), note))
    return True


def _look(con, half: int, d: str, cash: float) -> dict | None:
    """Between two decisions: is the share of money in stocks still right? Changed only when it moves by `step` or more, all stocks alike."""
    c, state = cfg(), _state(con)
    s = state.get(str(half))
    if not s or not own_rule(half, d) or _sessions(con, s["looked"], d) < c["check"]:
        return None
    b = brake(con, d, s["names"])
    s["looked"] = d
    if abs(b["share"] - s["share"]) < c["step"]:
        kv_set(con, "mom_share", json.dumps(state))
        return None
    busy = {r[0] for r in con.execute("SELECT symbol FROM mom_orders WHERE half=? AND status='pending'", (half,))}
    held = [r for r in con.execute("SELECT symbol, qty FROM mom_positions WHERE half=?", (half,)) if r["symbol"] not in busy]
    value = {r["symbol"]: r["qty"] * (_last_close(con, r["symbol"], d) or 0) for r in held}
    _, nav = _nav(con, half, d, cash)
    now_in = sum(value.values())
    factor = nav * b["share"] * len(held) / c["top"] / now_in if now_in else 1
    note = f"money in stocks {s['share'] * 100:.0f}% -> {b['share'] * 100:.0f}%: {_because(b)}"
    sized = [r["symbol"] for r in held if _resize(con, half, d, r["symbol"], r["qty"], value[r["symbol"]] * factor, 0, note)]
    state[str(half)] = s | b
    kv_set(con, "mom_share", json.dumps(state))
    return {"half": half, "share": b["share"], "why": note, "sized": sized}
''')
rep('''        waiting = con.execute("SELECT 1 FROM mom_orders WHERE half=? AND symbol=? AND side='SELL' AND status='pending'",
                              (half, p["symbol"])).fetchone()
        if close < ref * (1 - c["stop_pct"] / 100) and not waiting:
''','''        waiting = con.execute("SELECT id, qty FROM mom_orders WHERE half=? AND symbol=? AND side='SELL' AND status='pending' ORDER BY qty IS NOT NULL",
                              (half, p["symbol"])).fetchone()
        if close < ref * (1 - c["stop_pct"] / 100) and waiting and waiting["qty"]:        # only a part was to be sold: now all of it
            con.execute("UPDATE mom_orders SET qty=NULL, note=? WHERE id=?", (f"stop-loss: fell {c['stop_pct']:g}%", waiting["id"]))
            out.append(p["symbol"])
        elif close < ref * (1 - c["stop_pct"] / 100) and not waiting:
''')
rep('''    out["stops"] = [s for h in _halves() if not _due(con, h, ds) for s in _stops(con, h, ds)]
    tops: dict = {}
    for h in _halves():
        if _due(con, h, ds):
            calm = h >= CALM
            if not tops:
                _year_of_splits(con, d)
            if calm not in tops:
                tops[calm] = picks(con, ds, calm=calm)
''','''    out["stops"] = [s for h in _halves() if not _due(con, h, ds) for s in _stops(con, h, ds)]
    looked = [_look(con, h, ds, cash[h]) for h in _halves() if not _due(con, h, ds)]
    out["brake"] = [x for x in looked if x]
    tops: dict = {}
    for h in _halves():
        if _due(con, h, ds):
            calm = h >= CALM
            if not tops:
                _year_of_splits(con, d)
            if calm not in tops:
                tops[calm] = picks(con, ds, calm=calm, own=own_rule(h, ds))
''')
rep('''    return {"next_in_sessions": nxt, "capital": capital,''','''    state = {h: {k: x.get(k) for k in ("share", "swing_pct", "weak", "looked")} for h, x in _state(con).items()} if book == "main" else {}
    return {"next_in_sessions": nxt, "brake": state, "rule": "own" if book == "main" and c.get("rule") == "own" else "plain", "capital": capital,''')
rep('''from . import charges as ch
from .config import settings
''','''from . import charges as ch, own_strength
from .config import settings
''')
open(p,"w").write(s)
p="/home/user/nse-paper-trading-lab/tradelab/momentum.py"; s=open(p).read()
rep('''    q = ("SELECT symbol, date, open, close, prev_close, turnover FROM daily_bars WHERE series='EQ' "''','''    q = ("SELECT symbol, date, open, close, prev_close, turnover, volume FROM daily_bars WHERE series='EQ' "''')
rep('''    df.loc[df["ret"].abs() > 0.4, "ret"] = 0.0          # unexplained jumps are data errors, not returns
    return df
''','''    crash = (df["ret"] < -0.4) & (df["open"] > 0.8 * df["prev_close"]) & (df["turnover"] < 0.85 * df["prev_close"] * df["volume"])   # momentum_book.crashed
    df.loc[(df["ret"].abs() > 0.4) & ~crash, "ret"] = 0.0          # other unexplained jumps are splits or data errors, not returns
    return df.drop(columns="volume")
''')
open(p,"w").write(s)
