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
    blob = _fetch(url, _cache("deliv", d, "csv"))
    if not blob[:6].upper().startswith(b"SYMBOL"):
        raise NotPublished(f"{url} returned unexpected content")
    return parse_delivery(pd.read_csv(io.BytesIO(blob), dtype=str), d)


def load_index_close(d: date) -> pd.DataFrame:
    url = INDEX_CLOSE_URL.format(ddmmyyyy=f"{d:%d%m%Y}")
    blob = _fetch(url, _cache("idx", d, "csv"))
    return parse_index_close(pd.read_csv(io.BytesIO(blob), dtype=str), d)
