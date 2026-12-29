"""Daily end-of-day data from NSE's public archive — the same Bhavcopy files stockmcp serves.

CM (cash market) and FO (futures & options) use NSE's UDiFF format; older CM days fall back to the
legacy cmDDMONYYYYbhav.csv files.
Index closes come from the ind_close_all file. Files are cached under data/cache/bhav/.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date

import pandas as pd

from ..config import path, settings
from .nse_http import shared

LEGACY_CM_URL = ("https://nsearchives.nseindia.com/content/historical/EQUITIES/{yyyy}/{mon}/"
                 "cm{dd}{mon}{yyyy}bhav.csv.zip")  # old format, used before UDiFF files exist (pre-2024)
LEGACY_CM_COLS = {
    "SYMBOL": "symbol", "SERIES": "series", "ISIN": "isin", "OPEN": "open", "HIGH": "high", "LOW": "low",
    "CLOSE": "close", "PREVCLOSE": "prev_close", "TOTTRDQTY": "volume", "TOTTRDVAL": "turnover",
    "TOTALTRADES": "trades",
}
LEGACY_FO_URL = ("https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{yyyy}/{mon}/"
                 "fo{dd}{mon}{yyyy}bhav.csv.zip")
DELIVERY_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
BAND_URL = "https://nsearchives.nseindia.com/content/equities/sec_list_{ddmmyyyy}.csv"          # both hold for the next session
WATCH_URL = "https://nsearchives.nseindia.com/content/cm/REG_IND{ddmmyy}.csv"
FIRST_BAND, FIRST_WATCH = date(2020, 1, 1), date(2024, 1, 20)                                    # older ones are not in the archive
WATCH_LISTS = {"GSM": "GSM", "(Long Term ASM)": "long-term ASM", "(Short Term ASM)": "short-term ASM", "ESM": "ESM", "Unsolicited_SMS": "SMS tips"}
LEGACY_FO_TYPES = {"OPTSTK": "STO", "OPTIDX": "IDO", "FUTSTK": "STF", "FUTIDX": "IDF"}
INDEX_CLOSE_URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{ddmmyyyy}.csv"

CM_COLS = {
    "TckrSymb": "symbol", "SctySrs": "series", "ISIN": "isin",
    "OpnPric": "open", "HghPric": "high", "LwPric": "low", "ClsPric": "close",
    "PrvsClsgPric": "prev_close", "TtlTradgVol": "volume", "TtlTrfVal": "turnover",
    "TtlNbOfTxsExctd": "trades",
}
FO_COLS = {
    "TckrSymb": "underlying", "FinInstrmNm": "ticker", "FinInstrmTp": "instrument",
    "XpryDt": "expiry", "StrkPric": "strike", "OptnTp": "option_type",
    "OpnPric": "open", "HghPric": "high", "LwPric": "low", "ClsPric": "close",
    "SttlmPric": "settle", "UndrlygPric": "underlying_price", "OpnIntrst": "oi",
    "ChngInOpnIntrst": "chg_oi", "TtlTradgVol": "volume", "TtlTrfVal": "turnover",
    "NewBrdLotQty": "lot",
}
EQUITY_SERIES = {"EQ", "BE", "BZ", "SM", "ST"}


class NotPublished(Exception):
    """The file for this date is not on NSE (holiday, or not yet published)."""


def _cache(kind: str, d: date, suffix: str) -> "Path":  # noqa: F821
    p = path("cache_dir") / "bhav" / f"{kind}_{d:%Y%m%d}.{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _fetch(url: str, cache_file) -> bytes:
    if cache_file.exists() and cache_file.stat().st_size > 0:
        return cache_file.read_bytes()
    r = shared().get(url, headers={"Referer": "https://www.nseindia.com/"})
    if r.status_code == 404:
        raise NotPublished(url)
    r.raise_for_status()
    if r.content[:2] != b"PK" and url.endswith(".zip"):
        raise NotPublished(f"{url} returned non-zip content")
    cache_file.write_bytes(r.content)
    return r.content


def _fetch_csv(url: str, cache_file, starts: bytes) -> bytes:
    """As _fetch, but a page that is not the file is not kept, so the next try asks again."""
    blob = _fetch(url, cache_file)
    if not blob[:40].strip().upper().startswith(starts.upper()):
        cache_file.unlink(missing_ok=True)
        raise NotPublished(f"{url} returned unexpected content")
    return blob


def _read_zip_csv(blob: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(name) as fh:
            return pd.read_csv(fh, dtype=str)


def parse_cm(df: pd.DataFrame, d: date) -> pd.DataFrame:
    df = df.rename(columns=lambda c: c.strip())
    missing = [c for c in CM_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"CM bhavcopy columns missing: {missing}")
    out = df[list(CM_COLS)].rename(columns=CM_COLS)
    out = out[out["series"].str.strip().isin(EQUITY_SERIES)].copy()
    for c in ("open", "high", "low", "close", "prev_close", "turnover"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
    for c in ("volume", "trades"):
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0).astype("int64")
    out["symbol"] = out["symbol"].str.strip()
    out["series"] = out["series"].str.strip()
    out["date"] = d.isoformat()
    return out.dropna(subset=["close"])


def parse_cm_legacy(df: pd.DataFrame, d: date) -> pd.DataFrame:
    """Old cmDDMONYYYYbhav.csv format -> same columns as parse_cm."""
    df = df.rename(columns=lambda c: c.strip())
    missing = [c for c in LEGACY_CM_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"legacy CM bhavcopy columns missing: {missing}")
    inv = {v: k for k, v in CM_COLS.items()}
    return parse_cm(df[list(LEGACY_CM_COLS)].rename(columns=LEGACY_CM_COLS).rename(columns=inv), d)


def parse_fo(df: pd.DataFrame, d: date) -> pd.DataFrame:
    df = df.rename(columns=lambda c: c.strip())
    missing = [c for c in FO_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"FO bhavcopy columns missing: {missing}")
    out = df[list(FO_COLS)].rename(columns=FO_COLS).copy()
    for c in ("strike", "open", "high", "low", "close", "settle", "underlying_price", "turnover"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
    for c in ("oi", "chg_oi", "volume", "lot"):
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0).astype("int64")
    out["option_type"] = out["option_type"].fillna("").str.strip()
    out["ticker"] = out["ticker"].str.strip()
    out["date"] = d.isoformat()
    return out


def parse_index_close(df: pd.DataFrame, d: date) -> pd.DataFrame:
    df = df.rename(columns=lambda c: c.strip())
    m = {"Index Name": "name", "Open Index Value": "open", "High Index Value": "high",
         "Low Index Value": "low", "Closing Index Value": "close", "Points Change": "chg"}
    out = df[[c for c in m if c in df.columns]].rename(columns=m).copy()
    for c in ("open", "high", "low", "close", "chg"):
        if c in out:
            out[c] = pd.to_numeric(out[c].replace("-", None), errors="coerce")
    out["prev_close"] = out["close"] - out.get("chg", 0)
    out["date"] = d.isoformat()
    return out.drop(columns=["chg"], errors="ignore").dropna(subset=["close"])


def load_cm(d: date) -> pd.DataFrame:
    url = settings()["data"]["bhavcopy_cm_url"].format(yyyymmdd=f"{d:%Y%m%d}")
    try:
        return parse_cm(_read_zip_csv(_fetch(url, _cache("cm", d, "zip"))), d)
    except NotPublished:
        if d >= date(2024, 7, 1):
            raise
    mon = f"{d:%b}".upper()
    url = LEGACY_CM_URL.format(yyyy=d.year, mon=mon, dd=f"{d:%d}")
    return parse_cm_legacy(_read_zip_csv(_fetch(url, _cache("cmold", d, "zip"))), d)


def parse_fo_legacy(df: pd.DataFrame, d: date) -> pd.DataFrame:
    """Old foDDMONYYYYbhav.csv -> same columns as parse_fo (no lot size, no underlying price)."""
    df = df.rename(columns=lambda c: c.strip())
    out = pd.DataFrame({
        "underlying": df["SYMBOL"].str.strip(),
        "instrument": df["INSTRUMENT"].str.strip().map(LEGACY_FO_TYPES),
        "expiry": pd.to_datetime(df["EXPIRY_DT"].str.strip(), format="%d-%b-%Y").dt.strftime("%Y-%m-%d"),
        "strike": pd.to_numeric(df["STRIKE_PR"], errors="coerce"),
        "option_type": df["OPTION_TYP"].str.strip().replace("XX", ""),
    })
    for src, dst in (("OPEN", "open"), ("HIGH", "high"), ("LOW", "low"), ("CLOSE", "close"), ("SETTLE_PR", "settle")):
        out[dst] = pd.to_numeric(df[src], errors="coerce")
    for src, dst in (("OPEN_INT", "oi"), ("CHG_IN_OI", "chg_oi"), ("CONTRACTS", "volume")):
        out[dst] = pd.to_numeric(df[src], errors="coerce").fillna(0).astype("int64")
    out["turnover"] = pd.to_numeric(df["VAL_INLAKH"], errors="coerce") * 1e5
    out["underlying_price"] = float("nan")
    out["lot"] = 0
    out = out[out["instrument"].notna()].copy()
    strike = out["strike"].map(lambda x: "" if pd.isna(x) or x == 0 else f"{x:g}")
    out["ticker"] = out["underlying"] + out["expiry"].str.replace("-", "") + strike + out["option_type"].where(
        out["option_type"] != "", "FUT")
    out["date"] = d.isoformat()
    return out


def load_fo(d: date) -> pd.DataFrame:
    url = settings()["data"]["bhavcopy_fo_url"].format(yyyymmdd=f"{d:%Y%m%d}")
    try:
        return parse_fo(_read_zip_csv(_fetch(url, _cache("fo", d, "zip"))), d)
    except NotPublished:
        if d >= date(2024, 7, 1):
            raise
    mon = f"{d:%b}".upper()
    url = LEGACY_FO_URL.format(yyyy=d.year, mon=mon, dd=f"{d:%d}")
    return parse_fo_legacy(_read_zip_csv(_fetch(url, _cache("foold", d, "zip"))), d)


def parse_delivery(df: pd.DataFrame, d: date) -> pd.DataFrame:
    """sec_bhavdata_full: delivery quantity and % per symbol (EQ series only)."""
    df = df.rename(columns=lambda c: c.strip())
    df = df[df["SERIES"].str.strip() == "EQ"]
    out = pd.DataFrame({"symbol": df["SYMBOL"].str.strip(),
                        "deliv_qty": pd.to_numeric(df["DELIV_QTY"].str.strip(), errors="coerce"),
                        "deliv_pct": pd.to_numeric(df["DELIV_PER"].str.strip(), errors="coerce")})
    out["date"] = d.isoformat()
    return out.dropna(subset=["deliv_pct"])


def load_delivery(d: date) -> pd.DataFrame:
    url = DELIVERY_URL.format(ddmmyyyy=f"{d:%d%m%Y}")
    return parse_delivery(pd.read_csv(io.BytesIO(_fetch_csv(url, _cache("deliv", d, "csv"), b"SYMBOL")), dtype=str), d)


def parse_limits(band: pd.DataFrame, watch: pd.DataFrame | None, d: date) -> pd.DataFrame:
    """date, symbol, band (how far the price may move in a day, in %; 0 = delivery only) and watch (NSE's watch lists with the stage, e.g.
    "long-term ASM 1"). Stocks with a band of 20% or none, and on no list, are left out."""
    band = band.rename(columns=str.strip)
    name, series = band["Symbol"].str.strip(), band["Series"].str.strip()
    eq = pd.Series(pd.to_numeric(band["Band"], errors="coerce").to_numpy(), index=name)[(series == "EQ").to_numpy()]      # "No Band" becomes empty
    b = {**dict.fromkeys(set(name[series.isin(["BE", "BZ"])]) - set(eq.index), 0.0), **eq[eq < 20].to_dict()}
    w: dict[str, list[str]] = {}
    if watch is not None:
        watch = watch[watch["Series"].str.strip() == "EQ"]
        for part, label in WATCH_LISTS.items():
            x = watch[next(c for c in watch.columns if c.strip() == part or c.strip().endswith(part))].str.strip()
            for s, stage in zip(watch["Symbol"].str.strip(), x):
                if isinstance(stage, str) and stage not in ("", "100"):                                                  # 100 = not on this list
                    w.setdefault(s, []).append(f"{label} {stage}")
    keys = sorted({*b, *w})
    return pd.DataFrame({"date": d.isoformat(), "symbol": keys, "band": [b.get(k) for k in keys], "watch": [", ".join(w.get(k, [])) for k in keys]})


def load_limits(d: date) -> pd.DataFrame:
    """Price bands (published about 18:00) and watch lists (19:00 to 20:00) that hold from the session after d."""
    if d < FIRST_BAND:
        raise NotPublished(f"no price bands before {FIRST_BAND}")
    read = lambda url, kind, starts: pd.read_csv(io.BytesIO(_fetch_csv(url, _cache(kind, d, "csv"), starts)), dtype=str, encoding="latin-1")  # noqa: E731
    return parse_limits(read(BAND_URL.format(ddmmyyyy=f"{d:%d%m%Y}"), "band", b"Symbol"),
                        read(WATCH_URL.format(ddmmyy=f"{d:%d%m%y}"), "watch", b"ScripCode") if d >= FIRST_WATCH else None, d)


def load_index_close(d: date) -> pd.DataFrame:
    url = INDEX_CLOSE_URL.format(ddmmyyyy=f"{d:%d%m%Y}")
    blob = _fetch(url, _cache("idx", d, "csv"))
    return parse_index_close(pd.read_csv(io.BytesIO(blob), dtype=str), d)
