"""Read and write market data in the local database."""
from __future__ import annotations

import sqlite3
from datetime import date

import pandas as pd

DAILY_COLS = ["symbol", "date", "series", "open", "high", "low", "close", "prev_close",
              "volume", "turnover", "trades", "isin"]
FO_COLS = ["date", "ticker", "instrument", "underlying", "expiry", "strike", "option_type",
           "open", "high", "low", "close", "settle", "underlying_price", "oi", "chg_oi",
           "volume", "turnover", "lot"]


def _upsert(con: sqlite3.Connection, table: str, cols: list[str], df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = df.reindex(columns=cols).astype(object).where(pd.notna(df.reindex(columns=cols)), None)
    sql = f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    con.executemany(sql, rows.itertuples(index=False, name=None))
    return len(rows)


def save_daily(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    return _upsert(con, "daily_bars", DAILY_COLS, df)


def save_fo(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    return _upsert(con, "fo_bars", FO_COLS, df)


FO_SUMMARY_COLS = ["date", "underlying", "kind", "spot", "near_expiry", "days_to_expiry", "fut_close",
                   "fut_next_close", "fut_oi", "fut_chg_oi", "basis_pct", "call_oi", "put_oi", "pcr", "max_pain",
                   "atm_strike", "atm_iv", "lot"]


def save_delivery(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    return _upsert(con, "delivery", ["symbol", "date", "deliv_qty", "deliv_pct"], df)


def save_fo_summary(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    return _upsert(con, "fo_summary", FO_SUMMARY_COLS, df)


def prune_fo_detail(con: sqlite3.Connection, keep_days: int = 30) -> None:
    """Strike-level rows are big (~40k a day); keep the last `keep_days` sessions, summaries stay forever."""
    dates = [r[0] for r in con.execute("SELECT DISTINCT date FROM fo_bars ORDER BY date DESC")]
    if len(dates) > keep_days:
        con.execute("DELETE FROM fo_bars WHERE date < ?", (dates[keep_days - 1],))


def save_index(con: sqlite3.Connection, df: pd.DataFrame) -> int:
    return _upsert(con, "index_bars", ["name", "date", "open", "high", "low", "close", "prev_close"], df)


def save_intraday(con: sqlite3.Connection, symbol: str, bars: list[dict], source: str) -> int:
    con.executemany(
        "INSERT OR REPLACE INTO intraday_bars(symbol, ts, open, high, low, close, volume, source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(symbol, int(b["time"] // 1000 if b["time"] > 1e11 else b["time"]), b["open"], b["high"],
          b["low"], b["close"], int(b.get("volume") or 0), source) for b in bars])
    return len(bars)


def daily_dates(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT date FROM daily_bars ORDER BY date")]


def latest_date(con: sqlite3.Connection) -> str | None:
    r = con.execute("SELECT MAX(date) FROM daily_bars").fetchone()
    return r[0]


def daily_panel(con: sqlite3.Connection, start: str, end: str | None = None,
                series: tuple[str, ...] = ("EQ", "BE", "BZ")) -> pd.DataFrame:
    """All symbols' daily bars between start and end (inclusive), sorted by symbol and date."""
    end = end or "9999-12-31"
    q = (f"SELECT * FROM daily_bars WHERE date BETWEEN ? AND ? AND series IN ({','.join('?' * len(series))}) "
         "ORDER BY symbol, date")
    return pd.read_sql_query(q, con, params=[start, end, *series])


def daily_history(con: sqlite3.Connection, symbol: str, n: int = 400) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT * FROM daily_bars WHERE symbol=? ORDER BY date DESC LIMIT ?", con, params=[symbol, n])
    return df.iloc[::-1].reset_index(drop=True)


def index_history(con: sqlite3.Connection, name: str, n: int = 400) -> pd.DataFrame:
    df = pd.read_sql_query(
        "SELECT * FROM index_bars WHERE name=? ORDER BY date DESC LIMIT ?", con, params=[name, n])
    return df.iloc[::-1].reset_index(drop=True)


def intraday_day(con: sqlite3.Connection, symbol: str, d: date) -> pd.DataFrame:
    """1-minute bars for one session. ts is IST clock time stored as epoch seconds (NSE chart style)."""
    start = int(pd.Timestamp(d.isoformat()).timestamp())
    df = pd.read_sql_query(
        "SELECT * FROM intraday_bars WHERE symbol=? AND ts BETWEEN ? AND ? ORDER BY ts",
        con, params=[symbol, start, start + 86399])
    if not df.empty:
        df["dt"] = pd.to_datetime(df["ts"], unit="s")  # naive, reads as IST clock time
    return df


def fo_lot_sizes(con: sqlite3.Connection, d: str | None = None) -> dict[str, int]:
    d = d or con.execute("SELECT MAX(date) FROM fo_bars").fetchone()[0]
    if not d:
        return {}
    rows = con.execute("SELECT underlying, MAX(lot) FROM fo_bars WHERE date=? AND lot>0 GROUP BY underlying", (d,))
    return {r[0]: int(r[1]) for r in rows}


def fo_underlyings(con: sqlite3.Connection) -> set[str]:
    """Stocks with F&O contracts = closing-auction (CAS) stocks for square-off timing."""
    d = con.execute("SELECT MAX(date) FROM fo_bars").fetchone()[0]
    if not d:
        return set()
    return {r[0] for r in con.execute(
        "SELECT DISTINCT underlying FROM fo_bars WHERE date=? AND instrument IN ('STF','FUTSTK')", (d,))}


def adjust(df: pd.DataFrame) -> pd.DataFrame:
    """Split/bonus-adjust one symbol's bars by chaining NSE close/prev_close, anchored to the latest close.

    Adds ret (daily return). Volume is scaled inversely so traded value is unchanged.
    """
    if df.empty:
        return df.assign(ret=pd.Series(dtype=float))
    d = df.sort_values("date").reset_index(drop=True).copy()
    ret = (d["close"] / d["prev_close"] - 1).where(d["prev_close"] > 0)
    adj = (1 + ret.fillna(0)).cumprod()
    adj = adj / adj.iloc[-1] * d["close"].iloc[-1]
    k = adj / d["close"]
    for c in ("open", "high", "low"):
        d[c] = d[c] * k
    d["close"] = adj
    if "volume" in d:
        d["volume"] = d["volume"] / k
    d["ret"] = ret
    return d


def adjusted_history(con: sqlite3.Connection, symbol: str, n: int = 1500) -> pd.DataFrame:
    from .corp_actions import factors, fix_prev_close
    df = daily_history(con, symbol, n)
    return adjust(fix_prev_close(df, factors(con, [symbol])))
