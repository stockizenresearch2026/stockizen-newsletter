"""Live pre-market snapshot, run at ~7:45 IST just before the 8:00 send.

Writes issues/<DATE>/premarket.json:
  futures  - S&P 500 / Nasdaq 100 / Dow futures: last, change vs US prior close,
             change since Nifty's last close (15:30 IST), time of quote (IST)
  asia     - Nikkei, Kospi, Hang Seng, ASX 200 live (or "not open yet")
  macro    - Brent, USD/INR, gold live
  model    - implied Nifty open: OLS fitted every run on ~2 years of history
             gap% = a + b1 * (S&P fut move since Nifty close) + b2 * (Nikkei move by 7:45 IST)
             with R^2 and the typical error, so the range is honest
  gift     - GIFT Nifty cross-check, read from gift.json (written by the
             research step) and accepted only if it is fresh and plausible
  opening  - verdict: Gap-up / Flat / Gap-down, implied open and range

Usage: python scripts/fetch_premarket.py --date 2026-11-30 [--asof "2026-11-30 07:45"]
"""
import argparse
import json
import pathlib
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import yfinance as yf

ROOT = pathlib.Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))
FUT = [("ES=F", "S&P 500 futures"), ("NQ=F", "Nasdaq 100 futures"), ("YM=F", "Dow futures")]
ASIA = [("^N225", "Nikkei 225"), ("^KS11", "Kospi"), ("^HSI", "Hang Seng"), ("^AXJO", "ASX 200")]
MACRO = [("BZ=F", "Brent crude", "$"), ("USDINR=X", "USD/INR", "₹"), ("GC=F", "Gold", "$")]
FLAT_BAND = 0.25          # |implied gap| below this % = "Flat"
VERDICTS = [(0.75, "Strong gap-up"), (0.30, "Gap-up"), (0.10, "Mildly positive open"),
            (-0.10, "Flat open"), (-0.30, "Mildly negative open"), (-0.75, "Gap-down"), (-99, "Sharp gap-down")]
CARRY_RATE = 0.065        # annual cost of carry used to strip GIFT Nifty's futures premium


def expiry_after(d):
    """Last Tuesday of d's month, or of next month if already past (NSE monthly expiry)."""
    import calendar
    for k in range(2):
        y, m = (d.year + (d.month + k - 1) // 12, (d.month + k - 1) % 12 + 1)
        last = max(w for w in range(1, calendar.monthrange(y, m)[1] + 1)
                   if datetime(y, m, w).weekday() == 1)
        e = datetime(y, m, last).date()
        if e >= d:
            return e
    return d


def last_at(series, t):
    s = series[series.index <= t]
    return (float(s.iloc[-1]), s.index[-1]) if len(s) else (None, None)


def intraday(sym, period="10d", interval="5m"):
    h = yf.Ticker(sym).history(period=period, interval=interval)
    if h.empty:
        return None
    h.index = h.index.tz_convert("UTC")
    return h["Close"]


def prev_close(sym):
    d = yf.Ticker(sym).history(period="10d")
    if len(d) < 2:
        return None, None
    d.index = d.index.tz_localize(None) if d.index.tz is None else d.index.tz_convert("UTC")
    return d


def fit_model(asof_utc):
    """Fit the gap model on history. Returns dict with coefficients and fit quality."""
    n = yf.Ticker("^NSEI").history(period="2y")
    es = yf.Ticker("ES=F").history(period="730d", interval="1h")["Close"]
    nk_h = yf.Ticker("^N225").history(period="730d", interval="1h")["Close"]
    nk_d = yf.Ticker("^N225").history(period="2y")["Close"]
    es.index, nk_h.index = es.index.tz_convert("UTC"), nk_h.index.tz_convert("UTC")
    nk_d.index = nk_d.index.tz_convert("Asia/Tokyo").date
    rows = []
    dates = list(n.index)
    snap = asof_utc.time()                         # same clock time as today's snapshot
    for i in range(1, len(dates)):
        d0, d1 = dates[i - 1], dates[i]
        close0, open1 = n["Close"].iloc[i - 1], n["Open"].iloc[i]
        if not close0 or not open1 or abs(open1 / close0 - 1) > 0.05:
            continue
        t_close = pd.Timestamp(d0.date(), tz="UTC") + pd.Timedelta(hours=10)    # 15:30 IST
        t_snap = pd.Timestamp(datetime.combine(d1.date(), snap), tz="UTC")
        e0, _ = last_at(es, t_close)
        e1, t_e1 = last_at(es, t_snap)
        if e0 is None or e1 is None or (t_snap - t_e1) > pd.Timedelta(hours=72):
            continue
        # Nikkei move by snapshot time vs its previous close (0 if it has not traded yet today)
        k1, t_k1 = last_at(nk_h, t_snap)
        prev = [v for dd, v in nk_d.items() if dd < d1.date()]
        nk_mv = 0.0
        if k1 is not None and prev and t_k1.date() == d1.date():
            nk_mv = k1 / prev[-1] - 1
        rows.append((open1 / close0 - 1, e1 / e0 - 1, nk_mv))
    a = np.array(rows)
    if len(a) < 60:
        return None
    y, X = a[:, 0], np.column_stack([np.ones(len(a)), a[:, 1], a[:, 2]])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ beta
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    resid = float(np.std(y - pred))
    hit = float(np.mean(np.sign(pred) == np.sign(y)))
    return {"a": float(beta[0]), "b_us": float(beta[1]), "b_nikkei": float(beta[2]), "r2": float(r2),
            "err_pct": resid * 100, "direction_hit": hit, "n": int(len(a))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--asof", help="IST time to treat as 'now' (default: actual now)")
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    data = json.loads((issue / "data.json").read_text())
    nifty_close = data["index_view"]["NIFTY"]["close"]
    nifty_date = data["index_view"]["NIFTY"]["as_of"]           # e.g. 2026-11-27
    now = (datetime.strptime(a.asof, "%Y-%m-%d %H:%M").replace(tzinfo=IST) if a.asof
           else datetime.now(IST)).astimezone(timezone.utc)
    t_nclose = pd.Timestamp(f"{nifty_date} 10:00", tz="UTC")
    ist = lambda t: t.tz_convert(IST).strftime("%a %d %b, %H:%M IST")

    out = {"generated_at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"), "futures": [], "asia": [], "macro": []}

    for sym, name in FUT:
        s = intraday(sym)
        if s is None:
            continue
        last, t = last_at(s, pd.Timestamp(now))
        d = yf.Ticker(sym).history(period="10d")
        d.index = d.index.tz_convert("UTC")
        settle = d["Close"][d.index < t.normalize()].iloc[-1] if len(d) > 1 else None
        base, _ = last_at(s, t_nclose)
        age_h = (pd.Timestamp(now) - t).total_seconds() / 3600
        out["futures"].append({"symbol": sym, "name": name, "last": round(last, 2), "as_of": ist(t), "stale": age_h > 6,
                               "chg_pct": round((last / settle - 1) * 100, 2) if settle else None,
                               "since_nifty_close_pct": round((last / base - 1) * 100, 2) if base else None})

    today_local = now.astimezone(IST).date()
    for sym, name in ASIA:
        s = intraday(sym)
        d = yf.Ticker(sym).history(period="10d")
        if s is None or d.empty:
            continue
        last, t = last_at(s, pd.Timestamp(now))
        live = t is not None and t.tz_convert(IST).date() == today_local and (pd.Timestamp(now) - t) < pd.Timedelta(minutes=45)
        dl = d.copy(); dl.index = dl.index.tz_convert("UTC")
        prev = dl["Close"][dl.index.date < t.date()].iloc[-1] if live else None
        out["asia"].append({"symbol": sym, "name": name, "live": bool(live), "last": round(last, 2),
                            "as_of": ist(t), "chg_pct": round((last / prev - 1) * 100, 2) if live and prev else None})

    for sym, name, unit in MACRO:
        s = intraday(sym)
        if s is None:
            continue
        last, t = last_at(s, pd.Timestamp(now))
        d = yf.Ticker(sym).history(period="10d"); d.index = d.index.tz_convert("UTC")
        prev = d["Close"][d.index < t.normalize()].iloc[-1] if len(d) > 1 else None
        out["macro"].append({"symbol": sym, "name": name, "unit": unit, "last": round(last, 2), "as_of": ist(t),
                             "chg_pct": round((last / prev - 1) * 100, 2) if prev else None})

    # ---- implied open from the fitted model ----
    m = fit_model(now)
    es = next((f for f in out["futures"] if f["symbol"] == "ES=F"), None)
    nk = next((x for x in out["asia"] if x["symbol"] == "^N225"), None)
    us_mv = (es or {}).get("since_nifty_close_pct") or 0.0
    nk_mv = nk["chg_pct"] if nk and nk["live"] and nk["chg_pct"] is not None else 0.0
    opening = {}
    if m:
        gap = (m["a"] + m["b_us"] * us_mv / 100 + m["b_nikkei"] * nk_mv / 100) * 100
        lo, hi = gap - m["err_pct"], gap + m["err_pct"]
        opening = {"model_gap_pct": round(gap, 2), "implied_open": round(nifty_close * (1 + gap / 100)),
                   "range": [round(nifty_close * (1 + lo / 100)), round(nifty_close * (1 + hi / 100))],
                   "inputs": {"us_fut_since_close_pct": us_mv, "nikkei_pct": nk_mv, "nikkei_live": bool(nk and nk["live"])}}
        out["model"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}

    # ---- GIFT Nifty cross-check (from the research step) ----
    # GIFT Nifty is a futures contract, so it normally trades ABOVE spot by the cost of
    # carry to its expiry (last Tuesday of the month). Strip that out before reading a gap.
    gf = issue / "gift.json"
    gift = json.loads(gf.read_text()) if gf.exists() else {}
    if gift.get("value"):
        v = float(gift["value"])
        now_ist = now.astimezone(IST)
        try:
            ts = datetime.fromisoformat(gift.get("as_of_iso", "")).astimezone(IST)
        except ValueError:
            ts = None
        exp = expiry_after(now_ist.date())
        days = max(1, (exp - now_ist.date()).days)
        carry = CARRY_RATE * days / 365 * 100
        prem = (v / nifty_close - 1) * 100
        adj = prem - carry
        fresh = ts is not None and ts.date() == now_ist.date() and timedelta(0) <= now_ist - ts <= timedelta(minutes=120)
        sane = abs(adj) < 3 and ("model_gap_pct" not in opening or abs(adj - opening["model_gap_pct"]) < 1.5)
        out["gift"] = {"value": v, "as_of": ts.strftime("%H:%M IST") if ts else gift.get("as_of_iso", ""),
                       "source": gift.get("source", ""), "premium_pct": round(prem, 2),
                       "carry_pct": round(carry, 2), "adj_gap_pct": round(adj, 2),
                       "accepted": bool(fresh and sane),
                       "reason": "" if fresh and sane else ("not from this morning" if not fresh else "implausible vs model")}
        if fresh and sane:
            opening["gift_gap_pct"] = round(adj, 2)

    # final call: GIFT Nifty when we have it (it is the traded market), the model otherwise
    use = opening.get("gift_gap_pct", opening.get("model_gap_pct"))
    if use is not None:
        opening["basis"] = "GIFT Nifty" if "gift_gap_pct" in opening else "US futures + Asia model"
        opening["gap_pct"] = use
        opening["verdict"] = next(lab for th, lab in VERDICTS if use >= th)
        opening["open_est"] = round(nifty_close * (1 + use / 100))
        if "gift_gap_pct" in opening and "model_gap_pct" in opening:
            opening["agree"] = (opening["gift_gap_pct"] >= 0) == (opening["model_gap_pct"] >= 0) or \
                abs(opening["gift_gap_pct"] - opening["model_gap_pct"]) < FLAT_BAND
    opening["nifty_close"] = nifty_close
    if es and es.get("stale") and "gift_gap_pct" not in opening:
        opening["stale_note"] = f"US futures last traded {es['as_of']} (US holiday or data gap): this call uses the last available prices."
    out["opening"] = opening
    out["snapshot_ist"] = now.astimezone(IST).strftime("%H:%M IST, %a %d %b")
    (issue / "premarket.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps({"opening": opening, "model": out.get("model")}, indent=1))


if __name__ == "__main__":
    main()
