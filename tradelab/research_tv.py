"""TradingView-style 'technical rating' (a vote of oscillators + moving averages) on DAILY candles, tested as a
swing filter. Rules follow TradingView's published Technical Ratings logic, simplified where noted.
Rating = (buy votes - sell votes) / votes, from -1 (strong sell) to +1 (strong buy); >0.5 strong buy, >0.1 buy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _rsi(c, n):
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def votes(g: pd.DataFrame) -> pd.DataFrame:
    """Per-row oscillator and MA votes (+1 buy, -1 sell, 0 neutral) and the rating."""
    c, h, l, v = g["close"], g["high"], g["low"], g["volume"].astype(float)
    o = {}
    r = _rsi(c, 14); o["rsi"] = np.where((r < 30) & (r > r.shift()), 1, np.where((r > 70) & (r < r.shift()), -1, 0))
    k = 100 * (c - l.rolling(14).min()) / (h.rolling(14).max() - l.rolling(14).min())
    k = k.rolling(3).mean(); dd = k.rolling(3).mean()
    o["stoch"] = np.where((k < 20) & (k > dd), 1, np.where((k > 80) & (k < dd), -1, 0))
    tp = (h + l + c) / 3; cci = (tp - tp.rolling(20).mean()) / (0.015 * tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True))
    o["cci"] = np.where((cci < -100) & (cci > cci.shift()), 1, np.where((cci > 100) & (cci < cci.shift()), -1, 0))
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    upm, dnm = h.diff(), -l.diff()
    pdi = 100 * pd.Series(np.where((upm > dnm) & (upm > 0), upm, 0), index=g.index).ewm(alpha=1 / 14, adjust=False).mean() / atr
    mdi = 100 * pd.Series(np.where((dnm > upm) & (dnm > 0), dnm, 0), index=g.index).ewm(alpha=1 / 14, adjust=False).mean() / atr
    adx = (100 * (pdi - mdi).abs() / (pdi + mdi)).ewm(alpha=1 / 14, adjust=False).mean()
    o["adx"] = np.where((adx > 20) & (pdi > mdi) & (adx > adx.shift()), 1, np.where((adx > 20) & (pdi < mdi) & (adx > adx.shift()), -1, 0))
    mp = (h + l) / 2; ao = mp.rolling(5).mean() - mp.rolling(34).mean()
    o["ao"] = np.where((ao > 0) & (ao > ao.shift()), 1, np.where((ao < 0) & (ao < ao.shift()), -1, 0))
    mom = c - c.shift(10); o["mom"] = np.where(mom > mom.shift(), 1, np.where(mom < mom.shift(), -1, 0))
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean(); sig = macd.ewm(span=9, adjust=False).mean()
    o["macd"] = np.where(macd > sig, 1, np.where(macd < sig, -1, 0))
    srsi = (r - r.rolling(14).min()) / (r.rolling(14).max() - r.rolling(14).min()) * 100
    sk = srsi.rolling(3).mean(); sd = sk.rolling(3).mean()
    o["stochrsi"] = np.where((sk < 20) & (sk > sd), 1, np.where((sk > 80) & (sk < sd), -1, 0))
    wr = -100 * (h.rolling(14).max() - c) / (h.rolling(14).max() - l.rolling(14).min())
    o["willr"] = np.where((wr < -80) & (wr > wr.shift()), 1, np.where((wr > -20) & (wr < wr.shift()), -1, 0))
    e13 = c.ewm(span=13, adjust=False).mean(); bbp = (h - e13) + (l - e13)
    o["bbp"] = np.where((bbp > 0) & (bbp > bbp.shift()), 1, np.where((bbp < 0) & (bbp < bbp.shift()), -1, 0))
    bp = c - pd.concat([l, c.shift()], axis=1).min(axis=1)
    avg = lambda n: bp.rolling(n).sum() / tr.rolling(n).sum()  # noqa: E731
    uo = 100 * (4 * avg(7) + 2 * avg(14) + avg(28)) / 7
    o["uo"] = np.where(uo < 30, 1, np.where(uo > 70, -1, 0))
    m = {}
    for n in (10, 20, 30, 50, 100, 200):
        for kind, ma in (("ema", c.ewm(span=n, adjust=False).mean()), ("sma", c.rolling(n).mean())):
            m[f"{kind}{n}"] = np.where(c > ma, 1, np.where(c < ma, -1, 0))
    vw = (c * v).rolling(20).sum() / v.rolling(20).sum(); m["vwma20"] = np.where(c > vw, 1, -1)
    wma = lambda s, n: s.rolling(n).apply(lambda x: np.dot(x, np.arange(1, n + 1)) / np.arange(1, n + 1).sum(), raw=True)  # noqa: E731
    hull = wma(2 * wma(c, 4) - wma(c, 9), 3); m["hull9"] = np.where(c > hull, 1, -1)
    base = (h.rolling(26).max() + l.rolling(26).min()) / 2; m["ichi"] = np.where(c > base, 1, np.where(c < base, -1, 0))
    O, M = pd.DataFrame(o, index=g.index), pd.DataFrame(m, index=g.index)
    out = pd.DataFrame({"date": g["date"], "osc": O.mean(axis=1), "ma": M.mean(axis=1)})
    out["rating"] = (out["osc"] + out["ma"]) / 2            # TradingView averages the two groups
    return out
