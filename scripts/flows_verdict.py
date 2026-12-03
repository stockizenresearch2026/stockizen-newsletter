"""Rules-based FII/DII flows verdict (index-level education, not advice).

Combines cash-market provisional flows (key_stocks.json "flows", from the
research step) with F&O positioning (fno.json). Every point is listed so the
reader can see how the verdict was reached. Writes the verdict into fno.json.
Usage: python scripts/flows_verdict.py --date YYYY-MM-DD
"""
import argparse, json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

LABELS = [(3, "Bullish flows", "#0a8a4a"), (1, "Mildly bullish flows", "#3a9d5d"),
          (0, "Mixed flows", "#6b6b6b"), (-3, "Cautious flows", "#d98a00"),
          (-99, "Bearish flows", "#d1342f")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    fno_f, ks_f = issue / "fno.json", issue / "key_stocks.json"
    fno = json.loads(fno_f.read_text()) if fno_f.exists() else {"unavailable": True}
    ks = json.loads(ks_f.read_text()) if ks_f.exists() else {}
    cash = {} if ks.get("unavailable") else (ks.get("flows") or {})

    signals = []
    def add(pts, text):
        signals.append({"points": pts, "text": text})

    if cash.get("fii_net_cr") is not None:
        v = cash["fii_net_cr"]
        pts = (2 if v >= 1500 else 1) if v > 0 else (-2 if v <= -1500 else -1)
        add(pts, f"FII cash {'buying' if v > 0 else 'selling'} ₹{abs(v):,.2f} cr")
    if cash.get("dii_net_cr") is not None:
        v = cash["dii_net_cr"]
        add(1 if v > 0 else -1, f"DII cash {'buying' if v > 0 else 'selling'} ₹{abs(v):,.2f} cr")
    if not fno.get("unavailable"):
        f = fno["participants"]["FII"]
        lp = f["idx_fut_long_pct"]
        pts = -2 if lp < 30 else -1 if lp < 45 else 0 if lp <= 55 else 1 if lp <= 70 else 2
        add(pts, f"FII index futures {lp}% long")
        chg = f["idx_fut_net_chg"]
        if abs(chg) >= 2000:
            add(1 if chg > 0 else -1,
                f"FIIs {'added longs / covered shorts' if chg > 0 else 'added shorts / cut longs'} "
                f"in index futures ({chg:+,} contracts)")
        cn, pn = f["idx_call_net"], f["idx_put_net"]
        if cn < 0 and pn > 0:
            add(-1, "FIIs net short index calls and net long index puts (hedged stance)")
        elif cn > 0 and pn < 0:
            add(1, "FIIs net long index calls and net short index puts")

    score = sum(s["points"] for s in signals)
    label, color = next((l, c) for th, l, c in LABELS if score >= th)
    # one-line read, fully derived from the signals above
    cash_dir = "buy" if (cash.get("fii_net_cr") or 0) > 0 else "sell"
    fut = fno.get("participants", {}).get("FII", {}) if not fno.get("unavailable") else {}
    if fut:
        fut_dir = "short-heavy" if fut["idx_fut_long_pct"] < 45 else ("long-heavy" if fut["idx_fut_long_pct"] > 55 else "balanced")
        headline = f"FIIs {cash_dir} in cash, index futures {fut_dir} ({fut['idx_fut_long_pct']}% long)"
    else:
        headline = f"FIIs {cash_dir} in cash; F&O data not available today"

    fno["verdict"] = {"score": score, "label": label, "color": color,
                      "headline": headline, "signals": signals}
    fno_f.write_text(json.dumps(fno, indent=2, ensure_ascii=False))
    print(f"Flows verdict: {label} ({score:+d}) - {headline}")


if __name__ == "__main__":
    main()
