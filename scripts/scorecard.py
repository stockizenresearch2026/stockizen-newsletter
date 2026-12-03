"""Opening-call scorecard: how did our previous calls do against the actual Nifty open?

Reads every earlier issue's premarket.json (the call we sent) and today's data.json
(Nifty daily OHLC, which holds each past session's open and close). A call is a HIT
when it lands in the same bucket as the actual gap:
  up    = gap >= +0.10%
  flat  = between -0.10% and +0.10%
  down  = gap <= -0.10%
Every call is counted, good or bad. Nothing is edited after the fact.

Only the INDEX opening estimate is scored. It is not a stock recommendation, and the
scorecard must never be used in advertising (SEBI advertisement code on past performance).
"""
import json
import pathlib
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
BAND = 0.10


def bucket(g):
    return "up" if g >= BAND else ("down" if g <= -BAND else "flat")


def build(issue_date, data, window=20):
    rows = data["index_view"]["NIFTY"].get("ohlc", [])
    year = int(issue_date[:4])
    # map "27 Nov" style labels to ISO dates, with the previous session's close
    sess = {}
    for i in range(1, len(rows)):
        try:
            d = datetime.strptime(f"{rows[i]['t']} {year}", "%d %b %Y").date()
            if d.isoformat() > issue_date:
                d = d.replace(year=year - 1)
        except ValueError:
            continue
        sess[d.isoformat()] = {"open": rows[i]["o"], "prev_close": rows[i - 1]["c"]}
    calls = []
    for f in sorted((ROOT / "issues").glob("*/premarket.json")):
        dt = f.parent.name
        if dt >= issue_date or dt not in sess:
            continue
        oc = json.loads(f.read_text()).get("opening") or {}
        if oc.get("gap_pct") is None:
            continue
        s = sess[dt]
        actual = (s["open"] / s["prev_close"] - 1) * 100
        calls.append({"date": dt, "called": oc["gap_pct"], "verdict": oc.get("verdict", ""),
                      "est": oc.get("open_est"), "open": round(s["open"]), "actual": round(actual, 2),
                      "hit": bucket(oc["gap_pct"]) == bucket(actual),
                      "miss_pts": round(s["open"] - oc["open_est"]) if oc.get("open_est") else None})
    recent = calls[-window:]
    out = {"calls": recent, "last": recent[-1] if recent else None,
           "hits": sum(c["hit"] for c in recent), "n": len(recent)}
    return out
