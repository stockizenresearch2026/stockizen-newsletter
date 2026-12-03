"""F&O positioning from NSE's public participant-wise open interest files.

Source (public archive, one CSV per trading day):
  https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_DDMMYYYY.csv
Collects the last 6 available sessions before the issue date and computes, per
participant (Client, DII, FII, Pro): index-futures long/short, long %, net and
day change; index-option call/put net; stock-futures long %.
Output: issues/<DATE>/fno.json
Usage:  python scripts/fetch_fno.py --date YYYY-MM-DD
"""
import argparse, csv, io, json, pathlib, sys
from datetime import date, datetime, timedelta

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{d}.csv"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124 Safari/537.36"}
COLS = ["fut_idx_long", "fut_idx_short", "fut_stk_long", "fut_stk_short",
        "opt_idx_call_long", "opt_idx_put_long", "opt_idx_call_short", "opt_idx_put_short",
        "opt_stk_call_long", "opt_stk_put_long", "opt_stk_call_short", "opt_stk_put_short",
        "total_long", "total_short"]


def fetch_day(d):
    try:
        r = requests.get(URL.format(d=d.strftime("%d%m%Y")), headers=UA, timeout=20)
        if r.status_code != 200 or "Client Type" not in r.text:
            return None
    except requests.RequestException:
        return None
    rows = {}
    for row in csv.reader(io.StringIO(r.text)):
        if row and row[0].strip() in ("Client", "DII", "FII", "Pro"):
            rows[row[0].strip()] = dict(zip(COLS, (int(float(x)) for x in row[1:15])))
    return rows or None


def summarise(p):
    fl, fs = p["fut_idx_long"], p["fut_idx_short"]
    sl, ss = p["fut_stk_long"], p["fut_stk_short"]
    return {"idx_fut_long": fl, "idx_fut_short": fs, "idx_fut_net": fl - fs,
            "idx_fut_long_pct": round(fl / (fl + fs) * 100, 1) if fl + fs else None,
            "idx_call_net": p["opt_idx_call_long"] - p["opt_idx_call_short"],
            "idx_put_net": p["opt_idx_put_long"] - p["opt_idx_put_short"],
            "stk_fut_long_pct": round(sl / (sl + ss) * 100, 1) if sl + ss else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    issue_day = date.fromisoformat(a.date)
    days, d = [], issue_day - timedelta(days=1)
    while len(days) < 6 and (issue_day - d).days <= 14:
        if d.weekday() < 5:
            rows = fetch_day(d)
            if rows:
                days.append((d, rows))
        d -= timedelta(days=1)
    if len(days) < 2:
        print("F&O participant data unavailable - section will be skipped")
        (ROOT / "issues" / a.date / "fno.json").write_text(json.dumps({"unavailable": True}))
        return

    latest_d, latest = days[0]
    prev = days[1][1]
    out = {"as_of": latest_d.isoformat(), "as_of_label": latest_d.strftime("%a %d %b %Y"),
           "source": "NSE participant-wise open interest (contracts)", "participants": {}}
    for who in ("FII", "DII", "Pro", "Client"):
        cur, old = summarise(latest[who]), summarise(prev[who])
        cur["idx_fut_net_chg"] = cur["idx_fut_net"] - old["idx_fut_net"]
        cur["idx_fut_long_chg"] = latest[who]["fut_idx_long"] - prev[who]["fut_idx_long"]
        cur["idx_fut_short_chg"] = latest[who]["fut_idx_short"] - prev[who]["fut_idx_short"]
        out["participants"][who] = cur
    out["fii_history"] = [{"date": dd.strftime("%d %b"),
                           "idx_fut_long_pct": summarise(rr["FII"])["idx_fut_long_pct"],
                           "idx_fut_net": summarise(rr["FII"])["idx_fut_net"]}
                          for dd, rr in reversed(days)]
    dest = ROOT / "issues" / a.date
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "fno.json").write_text(json.dumps(out, indent=2))
    f = out["participants"]["FII"]
    print(f"fno.json: as of {out['as_of']}, FII index futures long {f['idx_fut_long_pct']}%, "
          f"net {f['idx_fut_net']:+,} ({f['idx_fut_net_chg']:+,} d/d)")


if __name__ == "__main__":
    main()
