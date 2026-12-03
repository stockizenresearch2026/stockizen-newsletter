"""Collect Indian + global market data, compute index technicals, a rules-based
market view, and draw index charts.  Output: issues/<DATE>/data.json + charts.

Usage:  python scripts/fetch_market.py [--date YYYY-MM-DD]
Data:   Yahoo Finance via yfinance (free, NSE quotes ~15 min delayed).
"""
import argparse, json, math, os, pathlib, sys, warnings
from datetime import datetime, timedelta, timezone

import pandas as pd
import yaml
import yfinance as yf

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))
sys.path.insert(0, str(ROOT / "scripts"))
from charts import draw_index_chart  # noqa: E402


def now_ist():
    return datetime.now(IST)


def session_status(t):
    if t.weekday() >= 5:
        return "closed"
    hm = t.hour * 60 + t.minute
    if hm < 9 * 60:
        return "pre-open"
    if hm < 9 * 60 + 15:
        return "pre-open session"
    if hm <= 15 * 60 + 30:
        return "live"
    return "closed"


def rnd(x, n=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), n)


CUTOFF = None   # last allowed bar date (YYYY-MM-DD): the session BEFORE the issue date


def download(symbols, period):
    df = yf.download(symbols, period=period, interval="1d", progress=False,
                     auto_adjust=False, group_by="ticker", threads=True)
    out = {}
    for s in symbols:
        try:
            sub = df[s] if len(symbols) > 1 else df
            sub = sub.dropna(subset=["Close"])
            if CUTOFF:   # never include the issue day's own (partial) bar, or anything later
                sub = sub[sub.index.strftime("%Y-%m-%d") <= CUTOFF]
            if len(sub):
                out[s] = sub
        except KeyError:
            pass
    return out


def quote(name, sym, hist, unit=""):
    """Last close vs previous close from daily history."""
    if sym not in hist or len(hist[sym]) < 2:
        return {"name": name, "symbol": sym, "last": None, "change": None,
                "change_pct": None, "as_of": None, "unit": unit}
    h = hist[sym]
    last, prev = h["Close"].iloc[-1], h["Close"].iloc[-2]
    return {"name": name, "symbol": sym, "unit": unit,
            "last": rnd(last), "prev_close": rnd(prev),
            "change": rnd(last - prev), "change_pct": rnd((last / prev - 1) * 100),
            "day_high": rnd(h["High"].iloc[-1]), "day_low": rnd(h["Low"].iloc[-1]),
            "as_of": h.index[-1].strftime("%Y-%m-%d"),
            "last6": [rnd(x) for x in h["Close"].tail(6)]}


def rsi(series, n=14):
    d = series.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def technicals(h):
    c, hi, lo = h["Close"], h["High"], h["Low"]
    tr = pd.concat([hi - lo, (hi - c.shift()).abs(), (lo - c.shift()).abs()], axis=1).max(axis=1)
    last = h.iloc[-1]
    P = (last.High + last.Low + last.Close) / 3          # classic floor pivots
    t = {
        "close": rnd(c.iloc[-1]), "as_of": h.index[-1].strftime("%Y-%m-%d"),
        "change_pct": rnd((c.iloc[-1] / c.iloc[-2] - 1) * 100),
        "dma20": rnd(c.rolling(20).mean().iloc[-1]),
        "dma50": rnd(c.rolling(50).mean().iloc[-1]),
        "dma200": rnd(c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else None,
        "ema10": rnd(c.ewm(span=10, adjust=False).mean().iloc[-1]),
        "ema20": rnd(c.ewm(span=20, adjust=False).mean().iloc[-1]),
        "ema50": rnd(c.ewm(span=50, adjust=False).mean().iloc[-1]),
        "rsi14": rnd(rsi(c).iloc[-1], 1),
        "atr14": rnd(tr.rolling(14).mean().iloc[-1]),
        "pivot": rnd(P), "r1": rnd(2 * P - last.Low), "s1": rnd(2 * P - last.High),
        "r2": rnd(P + (last.High - last.Low)), "s2": rnd(P - (last.High - last.Low)),
        "swing_high_20": rnd(hi.tail(20).max()), "swing_low_20": rnd(lo.tail(20).min()),
        "high_52w": rnd(hi.tail(252).max()), "low_52w": rnd(lo.tail(252).min()),
        "week_change_pct": rnd((c.iloc[-1] / c.iloc[-6] - 1) * 100) if len(c) > 6 else None,
    }
    t["from_52w_high_pct"] = rnd((t["close"] / t["high_52w"] - 1) * 100)
    above20, above50 = t["close"] > t["ema20"], t["close"] > t["ema50"]
    t["structure"] = ("Uptrend" if above20 and above50 and t["ema20"] > t["ema50"]
                      else "Downtrend" if not above20 and not above50 and t["ema20"] < t["ema50"]
                      else "Sideways")
    return t


def live_nifty(sym="^NSEI"):
    """Intraday snapshot (5-min bars). During market hours this is the live-ish
    (~15 min delayed) price; outside hours it returns the last session."""
    try:
        d = yf.Ticker(sym).history(period="1d", interval="5m")
        if d.empty:
            return None
        last_ts = d.index[-1].tz_convert(IST)
        return {"last": rnd(d["Close"].iloc[-1]), "open": rnd(d["Open"].iloc[0]),
                "high": rnd(d["High"].max()), "low": rnd(d["Low"].min()),
                "as_of": last_ts.strftime("%d %b %Y, %I:%M %p IST"),
                "session_date": last_ts.strftime("%Y-%m-%d")}
    except Exception as e:  # never kill the run for the snapshot
        print("live snapshot failed:", e)
        return None


def market_view(tech, glob, vix):
    """Transparent rules-based bias for the index (education, not advice).
    Every point added or removed is listed as a driver."""
    score, drivers = 0, []

    def add(pts, text):
        nonlocal score
        score += pts
        drivers.append({"points": pts, "text": text})

    n = tech["NIFTY"]
    add(1 if n["close"] > n["ema20"] else -1,
        f"Nifty {'above' if n['close'] > n['ema20'] else 'below'} its 20 EMA ({n['ema20']:,.0f})")
    add(1 if n["close"] > n["ema50"] else -1,
        f"Nifty {'above' if n['close'] > n['ema50'] else 'below'} its 50 EMA ({n['ema50']:,.0f})")
    if n["rsi14"] >= 60: add(1, f"RSI(14) {n['rsi14']} shows strong momentum")
    elif n["rsi14"] <= 40: add(-1, f"RSI(14) {n['rsi14']} shows weak momentum")

    g = {q["name"]: q for grp in glob.values() for q in grp}

    def pct(name):
        q = g.get(name)
        return q["change_pct"] if q and q["change_pct"] is not None else None

    sp = pct("S&P 500")
    if sp is not None and abs(sp) >= 0.5:
        add(1 if sp > 0 else -1, f"S&P 500 {sp:+.2f}% overnight")
    fut = pct("S&P 500 Fut")
    if fut is not None and abs(fut) >= 0.4:
        add(1 if fut > 0 else -1, f"US futures {fut:+.2f}%")
    asia = [pct(x) for x in ("Nikkei 225", "Hang Seng", "Kospi") if pct(x) is not None]
    if asia and abs(sum(asia) / len(asia)) >= 0.5:
        a = sum(asia) / len(asia)
        add(1 if a > 0 else -1, f"Asian markets average {a:+.2f}%")
    brent = pct("Brent Crude")
    if brent is not None and abs(brent) >= 2:
        add(-1 if brent > 0 else 1, f"Brent crude {brent:+.2f}% (India imports most of its crude)")
    inr = pct("USD/INR")
    if inr is not None and abs(inr) >= 0.3:
        add(-1 if inr > 0 else 1, f"Rupee {'weaker' if inr > 0 else 'stronger'} ({inr:+.2f}% USD/INR)")
    dxy = pct("Dollar Index")
    if dxy is not None and abs(dxy) >= 0.5:
        add(-1 if dxy > 0 else 1, f"Dollar Index {dxy:+.2f}%")
    if vix and vix.get("change_pct") is not None and abs(vix["change_pct"]) >= 5:
        add(-1 if vix["change_pct"] > 0 else 1, f"India VIX {vix['change_pct']:+.1f}% to {vix['last']}")

    bias = ("Positive" if score >= 4 else "Mildly Positive" if score >= 1 else
            "Neutral" if score == 0 else "Cautious" if score >= -3 else "Negative")
    return {"bias": bias, "score": score, "drivers": drivers}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=now_ist().strftime("%Y-%m-%d"))
    args = ap.parse_args()
    global CUTOFF
    CUTOFF = (datetime.strptime(args.date, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    out_dir = ROOT / "issues" / args.date
    (out_dir / "charts").mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((ROOT / "config" / "markets.yaml").read_text())

    t = now_ist()
    data = {"date": args.date, "generated_at": t.strftime("%d %b %Y, %I:%M %p IST"),
            "generated_date": t.strftime("%Y-%m-%d"),
            "session_status": session_status(t),
            "source_note": "Data: Yahoo Finance. NSE/BSE quotes delayed ~15 min. Global quotes are last available."}

    # --- Indian indices + sectors (short history) ---
    short_syms = [x["symbol"] for x in cfg["india_main"] + cfg["sectors"]]
    short_syms += [x["symbol"] for grp in cfg["global"].values() for x in grp]
    hist = download(sorted(set(short_syms)), "10d")

    data["india"] = [quote(x["name"], x["symbol"], hist) for x in cfg["india_main"]]
    sectors = [quote(x["name"], x["symbol"], hist) for x in cfg["sectors"]]
    data["sectors"] = sorted([s for s in sectors if s["change_pct"] is not None],
                             key=lambda s: s["change_pct"], reverse=True)
    data["global"] = {g: [quote(x["name"], x["symbol"], hist, x.get("unit", "")) for x in items]
                      for g, items in cfg["global"].items()}
    vix = next((q for q in data["india"] if q["name"] == "INDIA VIX"), None)

    # --- Index view: 1y history, technicals, charts ---
    long_hist = download([x["symbol"] for x in cfg["index_view"]], "1y")
    data["index_view"] = {}
    for x in cfg["index_view"]:
        h = long_hist.get(x["symbol"])
        if h is None or len(h) < 60:
            print("not enough history for", x["name"]); continue
        tech = technicals(h)
        chart = out_dir / "charts" / f"{x['key'].lower()}.png"
        draw_index_chart(h, x["name"], tech, chart)
        tech.update({"name": x["name"], "chart": f"charts/{chart.name}"})
        hh = h.copy()
        hh["d20"] = hh["Close"].rolling(20).mean()
        hh["d50"] = hh["Close"].rolling(50).mean()
        for n in (10, 20, 50):                       # EMAs on full history, so early values are settled
            hh[f"e{n}"] = hh["Close"].ewm(span=n, adjust=False).mean()
        hh["rsi"] = rsi(hh["Close"])                  # Wilder RSI(14), the standard setting
        tech["ohlc"] = [{"t": i.strftime("%d %b"), "o": rnd(r.Open), "h": rnd(r.High), "l": rnd(r.Low),
                         "c": rnd(r.Close), "d20": rnd(r.d20), "d50": rnd(r.d50),
                         "e10": rnd(r.e10), "e20": rnd(r.e20), "e50": rnd(r.e50), "rsi": rnd(r.rsi, 1)}
                        for i, r in hh.tail(60).iterrows()]
        data["index_view"][x["key"]] = tech

    data["nifty_live"] = live_nifty()
    if "NIFTY" in data["index_view"]:
        data["market_view"] = market_view(data["index_view"], data["global"], vix)

    missing = [q["name"] for q in data["india"] + sectors + [q for g in data["global"].values() for q in g]
               if q["last"] is None]
    data["missing"] = missing
    (out_dir / "data.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"data.json written for {args.date}. Missing: {missing or 'none'}")
    if "NIFTY" not in data["index_view"]:
        sys.exit("Nifty data unavailable - stopping run")


if __name__ == "__main__":
    main()
