"""Forward-looking blocks for the email, built by code from data so every number is real.

game_plan(): if/then scenarios on the index levels, with the base case picked from the bias.
cues():      overnight moves translated into what they mean for India today.
timeline():  today's clock (pre-open, open, events, expiry, close, flow data) + coming up.
"""
import re
from datetime import datetime


def _f(v):
    return f"{v:,.0f}"


def open_note(t, open_est):
    """Where the implied open lands versus today's levels, and what that means first."""
    o = open_est
    if o >= t["r1"]:
        return f"Implied open {_f(o)} is above R1 {_f(t['r1'])}: watch whether the gap holds or gets sold in the first 15 minutes."
    if o >= t["pivot"]:
        return f"Implied open {_f(o)} is above the pivot {_f(t['pivot'])}: R1 {_f(t['r1'])} is the first test."
    if o >= t["s1"]:
        return f"Implied open {_f(o)} is between S1 {_f(t['s1'])} and the pivot {_f(t['pivot'])}: reclaiming {_f(t['pivot'])} is the first test."
    return f"Implied open {_f(o)} is below S1 {_f(t['s1'])}: watch whether buyers defend S2 {_f(t['s2'])}."


def game_plan(t, bias, opts=None, open_est=None):
    opts = opts or {}
    cw, pb = opts.get("call_wall"), opts.get("put_base")
    up_next = f"room towards R1 {_f(t['r1'])}; a close above it opens R2 {_f(t['r2'])}"
    if cw and t["r1"] < float(cw) <= t["r2"] * 1.01:
        up_next += f", with the {_f(float(cw))} call wall as the cap"
    down_next = f"S2 {_f(t['s2'])} comes next"
    if pb and float(pb) < t["s1"]:
        down_next += f"; the {_f(float(pb))} put base is the big floor"
    sc = [
        {"kind": "up", "if": f"Holds above pivot {_f(t['pivot'])}", "then": up_next[0].upper() + up_next[1:] + "."},
        {"kind": "range", "if": f"Stuck between S1 {_f(t['s1'])} and R1 {_f(t['r1'])}",
         "then": "Range-bound session: supply tends to show up near R1 and demand near S1."},
        {"kind": "down", "if": f"Breaks below S1 {_f(t['s1'])}", "then": down_next[0].upper() + down_next[1:] + "."},
    ]
    if open_est is not None:          # live data decides: where Nifty is set to open
        base = "up" if open_est >= t["pivot"] else ("down" if open_est < t["s1"] else "range")
    else:
        base = "up" if bias in ("Positive", "Mildly positive") else ("down" if bias in ("Negative", "Cautious") else "range")
    for s in sc:
        s["base"] = s["kind"] == base
    return sc


def base_line(t, plan):
    """One-sentence base case, written by code from the live call so it can never contradict it."""
    k = next((s["kind"] for s in plan if s["base"]), "range")
    if k == "up":
        return (f"Base case: buyers in control while Nifty holds the {_f(t['pivot'])} pivot; "
                f"R1 {_f(t['r1'])} is the test, and a slip back below {_f(t['pivot'])} weakens the case.")
    if k == "down":
        return (f"Base case: pressure below S1 {_f(t['s1'])}; see whether S2 {_f(t['s2'])} holds "
                f"before reading any bounce.")
    return (f"Base case: a range between {_f(t['s1'])} and {_f(t['r1'])} until Nifty reclaims the "
            f"{_f(t['pivot'])} pivot; respect {_f(t['s1'])} if it breaks.")


# (name in data, threshold, unit, text if up, text if down)
CUE_RULES = [
    ("S&P 500 Fut", 0.4, "%", "Supports a positive open for Nifty",
     "Points to a soft open for Nifty"),
    ("Brent Crude", 1.5, "%", "Costlier oil: pressure on OMCs, paints, airlines and the rupee",
     "Cheaper oil eases India's import bill: helps OMCs, paints, tyres, airlines"),
    ("USD/INR", 0.3, "%", "Weaker rupee: helps IT and pharma exporters, hurts importers",
     "Stronger rupee: helps importers and oil marketers, a mild drag on IT"),
    ("US 10Y Yield", 5, "bps", "Higher US yields can slow foreign buying in India",
     "Lower US yields support foreign inflows into India"),
    ("Gold", 1.5, "%", "Gold-loan financiers and jewellers in focus",
     "Softer gold: watch gold-loan financiers"),
    ("Copper", 2.0, "%", "Metal stocks in focus on firmer copper",
     "Weaker copper can weigh on metal stocks"),
    ("Dollar Index", 0.5, "%", "Stronger dollar is a headwind for emerging-market flows",
     "Softer dollar helps emerging-market flows"),
]


LIVE_MAP = {"ES=F": "S&P 500 Fut", "BZ=F": "Brent Crude", "USDINR=X": "USD/INR", "GC=F": "Gold"}


def cues(d, limit=5, pre=None):
    q = {x["name"]: dict(x) for grp in d["global"].values() for x in grp}
    q.update({x["name"]: x for x in d["india"]})
    live_asia = []
    for x in (pre or {}).get("futures", []) + (pre or {}).get("macro", []):
        name = LIVE_MAP.get(x["symbol"])
        mv = x.get("since_nifty_close_pct") if x["symbol"] == "ES=F" else x.get("chg_pct")
        if name and mv is not None:
            q[name] = {**q.get(name, {}), "name": name, "change_pct": mv, "live": True}
    for x in (pre or {}).get("asia", []):
        if x.get("live") and x.get("chg_pct") is not None:
            live_asia.append(x["chg_pct"])
    out = []
    for name, th, unit, up_t, dn_t in CUE_RULES:
        x = q.get(name)
        if not x or x.get("change_pct") is None:
            continue
        mv = x["change"] * 100 if unit == "bps" else x["change_pct"]
        if abs(mv) < th:
            continue
        label = "S&P 500 futures" if name == "S&P 500 Fut" \
            else ("Brent crude" if name == "Brent Crude" else name)
        move = f"{mv:+.0f} bps" if unit == "bps" else f"{mv:+.2f}%"
        out.append({"cue": label, "move": move, "up": mv >= 0, "impact": up_t if mv >= 0 else dn_t,
                    "good": (mv >= 0) != (name in ("Brent Crude", "USD/INR", "US 10Y Yield", "Dollar Index"))})
    asia = live_asia or [q[n]["change_pct"] for n in ("Nikkei 225", "Hang Seng", "Kospi") if n in q and q[n]["change_pct"] is not None]
    if asia and abs(sum(asia) / len(asia)) >= (0.4 if live_asia else 0.75):
        a = sum(asia) / len(asia)
        out.insert(1, {"cue": "Asia (live now)" if live_asia else "Asia (last close)", "move": f"{a:+.2f}%", "up": a >= 0, "good": a >= 0,
                       "impact": "Regional risk appetite is firm" if a >= 0 else "Regional mood is weak"})
    vix = q.get("INDIA VIX")
    if vix and vix.get("last"):
        v = vix["last"]
        txt = ("Expect wider intraday swings than usual" if v >= 15
               else ("Calm conditions: tighter intraday ranges likely" if v < 12 else "Normal volatility expected"))
        out.append({"cue": "India VIX", "move": f"{v:.1f}", "up": vix["change_pct"] >= 0, "good": v < 15,
                    "impact": txt, "level": True})
    return out[:limit + 1]


def _day(s, year):
    m = re.match(r"^(?:[A-Za-z]{3}\s+)?(\d{1,2})\s+([A-Za-z]{3})", s or "")
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {year}", "%d %b %Y").date()
    except ValueError:
        return None


def timeline(calendar, issue_date, opts=None):
    today = datetime.strptime(issue_date, "%Y-%m-%d").date()
    opts = opts or {}
    rows = []
    later = []
    for e in calendar or []:
        dd = _day(e.get("day", ""), today.year)
        if dd == today:
            rows.append({"time": "Today", "event": e["event"], "hot": True})
        elif dd is None or dd > today:
            later.append(e)
    from datetime import timedelta
    later = [e for e in later if (_day(e.get("day", ""), today.year) or today + timedelta(days=1)) <= today + timedelta(days=7)]
    return rows, later


# ---------------- expiry day ----------------
EXPIRIES = [("NIFTY", "Nifty", 1, "NSE"), ("SENSEX", "Sensex", 3, "BSE")]   # weekday: Tue=1, Thu=3


def expiry_today(issue_date, holidays):
    """Which weekly expiries fall on this date. A holiday on the usual day moves it to the previous trading day."""
    from datetime import date, timedelta
    d = date.fromisoformat(issue_date)
    out = []
    for key, name, wd, exch in EXPIRIES:
        e = d + timedelta(days=(wd - d.weekday()) % 7)          # this week's usual expiry day
        while e.weekday() >= 5 or e.isoformat() in holidays:
            e -= timedelta(days=1)
        if e == d:
            out.append((key, name, exch))
    return out


def expiry_card(key, name, exch, t, opts, vix, open_est=None):
    """Everything about today's expiry in one card, all numbers from data."""
    ref = open_est or t["close"]
    card = {"key": key, "name": name, "exch": exch, "ref": ref, "rows": [], "scen": []}
    if vix:
        mv = ref * vix / 100 / (365 ** 0.5)                       # India VIX -> one-day 1-sigma move
        card["move"] = round(mv)
        card["range"] = [round(ref - mv), round(ref + mv)]
    cw, pb = opts.get("call_wall"), opts.get("put_base")
    if cw:
        card["rows"].append(("Call wall", float(cw), "res"))
    if pb:
        card["rows"].append(("Put base", float(pb), "sup"))
    card["pcr"] = opts.get("pcr")
    import re as _re
    card["pcr_note"] = _re.sub(r"^\s*(pcr|put-call ratio)\s*", "", opts.get("pcr_note", ""), flags=_re.I)
    if cw and pb:
        card["scen"] = [
            ("up", f"Above {_f(float(cw))}", "Call writers may have to cover: moves can speed up."),
            ("range", f"Between {_f(float(pb))} and {_f(float(cw))}", "Writers defend both walls: price tends to drift and premiums melt."),
            ("down", f"Below {_f(float(pb))}", "Put writers may unwind: the fall can extend quickly."),
        ]
    else:
        card["scen"] = [
            ("up", f"Above R1 {_f(t['r1'])}", "Expiry-day short covering can extend the move."),
            ("range", f"Between S1 {_f(t['s1'])} and R1 {_f(t['r1'])}", "Premiums melt fastest today; ranges often hold."),
            ("down", f"Below S1 {_f(t['s1'])}", "Hedging pressure can extend the fall."),
        ]
    return card


def upcoming_expiries(issue_date, holidays, days=7):
    """Next Nifty (Tue) and Sensex (Thu) weekly expiries within `days`, holiday-adjusted, excluding today."""
    from datetime import date, timedelta
    d0 = date.fromisoformat(issue_date)
    out = []
    for key, name, wd, exch in EXPIRIES:
        e = d0 + timedelta(days=((wd - d0.weekday()) % 7) or 7)
        while e.weekday() >= 5 or e.isoformat() in holidays:
            e -= timedelta(days=1)
        if e <= d0:
            e2 = e + timedelta(days=7)
            while e2.weekday() >= 5 or e2.isoformat() in holidays:
                e2 -= timedelta(days=1)
            e = e2
        if (e - d0).days <= days:
            out.append({"day": e.strftime("%a %-d %b"), "event": f"{name} weekly expiry ({exch})", "_d": e})
    return sorted(out, key=lambda x: x["_d"])


def index_read(t):
    """Three plain lines on an index, all from its own data: trend, momentum, last session."""
    c = t["close"]
    e10, d20, d50 = t.get("ema10", t["dma20"]), t.get("ema20", t["dma20"]), t.get("ema50", t["dma50"])
    if c > d20 and c > d50:
        trend = f"Above its 20 EMA ({_f(d20)}) and 50 EMA ({_f(d50)}): the uptrend is intact"
    elif c < d20 and c < d50:
        trend = f"Below its 20 EMA ({_f(d20)}) and 50 EMA ({_f(d50)}): the trend is down"
    elif c < d20:
        trend = f"Slipped below its 20 EMA ({_f(d20)}) but holds the 50 EMA ({_f(d50)}): short-term weakness in an uptrend"
    else:
        trend = f"Back above its 20 EMA ({_f(d20)}) but under the 50 EMA ({_f(d50)}): a recovery still being tested"
    trend += (f"; it is also {'above' if c > e10 else 'below'} the 10 EMA ({_f(e10)})." )
    r = t["rsi14"]
    mom = (f"RSI(14) {r:.0f}: overbought, so gains may slow." if r >= 70 else
           f"RSI(14) {r:.0f}: strong momentum, not yet overbought." if r >= 55 else
           f"RSI(14) {r:.0f}: neutral momentum." if r > 45 else
           f"RSI(14) {r:.0f}: weak momentum." if r > 30 else f"RSI(14) {r:.0f}: oversold, bounces are possible.")
    last = (t.get("ohlc") or [{}])[-1]
    if last.get("h") and last["h"] > last["l"]:
        pos = (last["c"] - last["l"]) / (last["h"] - last["l"])
        where = ("near the day's high: buyers held control" if pos >= 0.7 else
                 "near the day's low: sellers were active at higher levels" if pos <= 0.3 else "mid-range: no clear winner")
        sess = f"Last session {t['change_pct']:+.2f}%, closed {where}. Typical daily range ~{_f(t['atr14'])} pts."
    else:
        sess = f"Last session {t['change_pct']:+.2f}%. Typical daily range ~{_f(t['atr14'])} pts."
    return [trend, mom, f"Typical daily range ~{_f(t['atr14'])} pts."]


def index_headline(name, t):
    """One-line story headline: trend (EMAs) + momentum (RSI 14). No closing-bell recap."""
    c, d20, d50 = t["close"], t.get("ema20", t["dma20"]), t.get("ema50", t["dma50"])
    trend = ("uptrend intact" if c > d20 and c > d50 else "trend is down" if c < d20 and c < d50
             else "short-term dip in an uptrend" if c < d20 else "recovery being tested")
    r = t["rsi14"]
    mom = ("momentum overbought" if r >= 70 else "momentum strong" if r >= 55 else
           "momentum neutral" if r > 45 else "momentum weak" if r > 30 else "momentum oversold")
    return f"{name}: {trend}, {mom}"
