"""Attach market data to the news Claude picked.

Runs AFTER content.json exists. For every NSE symbol tagged on a news item or a
Key Stocks trigger, it fetches the latest close and % change (shown as a small
price tag next to the item). Symbols that return no
data are removed from content.json (so a wrong tag never shows a blank card).
Output: issues/<DATE>/stocks.json
Usage:  python scripts/enrich_news.py --date YYYY-MM-DD
"""
import argparse, json, pathlib, re, sys, warnings

import yaml
import yfinance as yf

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

SYM_OK = re.compile(r"^[A-Z0-9&\-]{2,20}$")


def rnd(x, n=2):
    return round(float(x), n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    (issue / "charts").mkdir(exist_ok=True)
    c = json.loads((issue / "content.json").read_text())
    cfg = yaml.safe_load((ROOT / "config" / "markets.yaml").read_text())

    # 1. symbols Claude tagged (NSE symbols, e.g. NTPC, LICI, M&M)
    tagged = []
    for sec in ("stock", "sector"):
        for item in c.get("news", {}).get(sec, []):
            syms = [s.strip().upper() for s in item.get("symbols", []) if SYM_OK.match(s.strip().upper())]
            item["symbols"] = syms[:5]
            tagged += syms
    ks_f = issue / "key_stocks.json"
    ks = json.loads(ks_f.read_text()) if ks_f.exists() else {}
    for sec in ("positive_triggers", "negative_triggers", "events"):
        for item in ks.get(sec, []):
            syms = [s.strip().upper() for s in item.get("symbols", []) if SYM_OK.match(s.strip().upper())]
            item["symbols"] = syms[:5]
            tagged += syms
    tagged = sorted(set(tagged))
    sector_syms = {x["name"]: x["symbol"] for x in cfg["sectors"]}

    yahoo = [f"{s}.NS" for s in tagged]
    out = {"stocks": {}, "sectors": {}}
    if yahoo:
        # pin prices to the issue's last session (same as data.json), never a later bar
        cutoff = None
        try:
            cutoff = json.loads((issue / "data.json").read_text())["index_view"]["NIFTY"]["as_of"][:10]
        except Exception:
            pass
        df = yf.download(yahoo, period="3mo", interval="1d", progress=False,
                         group_by="ticker", auto_adjust=False, threads=True)

        def series(ysym):
            try:
                s = (df[ysym] if len(yahoo) > 1 else df)["Close"].dropna()
                if cutoff:
                    s = s[s.index.strftime("%Y-%m-%d") <= cutoff].tail(23)
                return s if len(s) >= 5 else None
            except KeyError:
                return None

        for sym in tagged:
            s = series(f"{sym}.NS")
            if s is None:
                print("  no data for", sym, "- tag removed")
                continue
            out["stocks"][sym] = {"last": rnd(s.iloc[-1]), "change_pct": rnd((s.iloc[-1] / s.iloc[-2] - 1) * 100),
                                  "month_change_pct": rnd((s.iloc[-1] / s.iloc[0] - 1) * 100, 1),
                                  "as_of": s.index[-1].strftime("%Y-%m-%d")}

    # drop tags without data
    for sec in ("stock", "sector"):
        for item in c.get("news", {}).get(sec, []):
            item["symbols"] = [s for s in item.get("symbols", []) if s in out["stocks"]]
    for sec in ("positive_triggers", "negative_triggers", "events"):
        for item in ks.get(sec, []):
            item["symbols"] = [s for s in item.get("symbols", []) if s in out["stocks"]]
    if ks:
        ks_f.write_text(json.dumps(ks, indent=2, ensure_ascii=False))
    (issue / "content.json").write_text(json.dumps(c, indent=2, ensure_ascii=False))
    (issue / "stocks.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"stocks.json: {len(out['stocks'])} stocks priced")


if __name__ == "__main__":
    main()
