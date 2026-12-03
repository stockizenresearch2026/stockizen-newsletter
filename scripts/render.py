"""Merge data.json (numbers) + content.json (Claude's words) into the email.

Numbers in the email come ONLY from data.json, so the writer cannot invent a
price. Outputs in issues/<DATE>/:
  email.html    for sending (images point to --image-base URL)
  email.txt     plain-text version
  preview.html  same email with images embedded, to open on any device

Usage: python scripts/render.py --date 2026-11-30 \
         --image-base https://<user>.github.io/stockizen-newsletter/issues/2026-11-30/
"""
import argparse
import urllib.parse, base64, json, os, pathlib, re
from datetime import datetime

import yaml
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from today_plan import game_plan, cues, timeline, open_note, base_line, expiry_today, expiry_card, upcoming_expiries, index_read, index_headline  # noqa: E402
from charts import draw_today_chart  # noqa: E402
import scorecard  # noqa: E402
from jinja2 import Environment, FileSystemLoader

ROOT = pathlib.Path(__file__).resolve().parent.parent
BIAS_COLORS = {"Positive": "#0a8f4c", "Mildly Positive": "#3a9d5d", "Neutral": "#6b6b6b",
               "Cautious": "#d98a00", "Negative": "#d1342f"}
EDITIONS = {"pre-open": "Pre-market edition", "pre-open session": "Pre-market edition",
            "live": "Mid-session edition", "closed": "Post-market edition"}


def inr_in(v, nd=0):
    """Indian digit grouping: 129578.87 -> 1,29,579"""
    if v is None:
        return "n/a"
    neg, v = v < 0, abs(v)
    whole, frac = f"{v:.{nd}f}".split(".") if nd else (f"{v:.0f}", "")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    out = (head + "," + tail) if head else tail
    return ("-" if neg else "") + out + (("." + frac) if frac else "")


def inr(v, nd=2):
    if v is None:
        return "n/a"
    return f"{v:,.{nd}f}"


def snapshot(d):
    """Nifty headline numbers: live intraday if the market is open, else last close."""
    q = next(x for x in d["india"] if x["symbol"] == "^NSEI")
    live = d.get("nifty_live") or {}
    if d["session_status"] == "live" and live.get("last"):
        last = live["last"]
        # daily data may already hold today's partial bar
        prev = q["prev_close"] if live.get("session_date") == q["as_of"] else q["last"]
        label = f"Live · {live['as_of']} (delayed)"
        ohl = live
    else:
        last, prev = q["last"], q["prev_close"]
        label = "Last close · " + datetime.strptime(q["as_of"], "%Y-%m-%d").strftime("%d %b %Y")
        ohl = live if live.get("session_date") == q["as_of"] else \
            {"open": None, "high": q.get("day_high"), "low": q.get("day_low")}
    return {"last": last, "change": last - prev, "change_pct": (last / prev - 1) * 100, "label": label,
            "open": ohl.get("open"), "high": ohl.get("high"), "low": ohl.get("low")}


def build_risks(d, c, cap=4):
    """'What could hurt you today': code-built facts first, writer's event risks after."""
    out = []
    for r in d.get("timeline", []):
        out.append({"icon": "📅", "title": "Today", "text": r["event"]})
    for r in (c.get("risks") or [])[:2]:
        out.append({"icon": "⚠️", "title": r.get("title", ""), "text": r.get("text", "")})
    v = (d.get("fno") or {}).get("verdict")
    if v and v["score"] < 0:
        fii = d["fno"]["participants"].get("FII", {})
        out.append({"icon": "💸", "title": f"FIIs are hedged ({v['label']})",
                    "text": f"Only {fii.get('idx_fut_long_pct')}% of their index futures are long: rallies can meet selling."})
    vix = next((q for q in d["india"] if q["name"] == "INDIA VIX"), None)
    if vix and vix["last"] >= 15:
        out.append({"icon": "🌡️", "title": f"India VIX {vix['last']:.1f}", "text": "Wider intraday swings than usual."})
    for q in d.get("cues", []):
        if not q.get("good") and not q.get("level") and not q["cue"].startswith("S&P"):
            out.append({"icon": "🌍", "title": f"{q['cue']} {q['move']}", "text": q["impact"] + "."})
    return out[:cap]


def build_three(d, c):
    """Today in 3 lines: the open, the line in the sand, the main risk."""
    nf = d["index_view"]["NIFTY"]
    oc = (d.get("pre") or {}).get("opening") or {}
    one = (f"{oc['verdict']} seen: Nifty near {oc['open_est']:,.0f} ({oc['gap_pct']:+.2f}%)." if oc.get("verdict")
           else f"Nifty closed at {nf['close']:,.0f}; no live opening call this morning.")
    two = (f"The line: {nf['pivot']:,.0f}. Above it buyers stay in control; "
           f"below {nf['s1']:,.0f}, caution.")
    r = (d.get("risks") or [{}])[0]
    three = f"Main risk: {r.get('title', 'none flagged')}" + (f" ({r['text'].split('.')[0].lower()})" if r.get("text") and r.get("title") == "Today" else "") + "."
    if r.get("title") == "Today":
        three = f"Main risk: {r['text']}"
    return [one, two, three]


def build_subject(d, c):
    """Subject + preheader from live data, so the inbox line always matches the email."""
    oc = (d.get("pre") or {}).get("opening") or {}
    nf = d["index_view"]["NIFTY"]
    risk = (d.get("risks") or [{}])[0]
    if oc.get("verdict"):
        dot = "🟢" if oc["gap_pct"] >= 0.10 else ("🔴" if oc["gap_pct"] <= -0.10 else "⚪")
        subj = f"{dot} {oc['verdict']} · Nifty line {nf['pivot']:,.0f}"
    else:
        subj = f"Nifty line {nf['pivot']:,.0f} · your 8 AM brief"
    exp = d.get("expiry_cards")
    if exp:
        subj += f" · {exp[0]['name']} expiry"
    pre = f"{risk.get('title', '')}: {risk.get('text', '')}".strip(": ")
    if len(pre) > 110:
        pre = pre[:110].rsplit(" ", 1)[0] + "…"
    pre = pre or "Your plan before 9:15."
    return subj, pre


def plain_text(d, c):
    """Plain-text alternative, same order as the HTML (deliverability + accessibility)."""
    nf = d["index_view"]["NIFTY"]
    L = [d["subject"], "Stockizen Research | SEBI Registered Research Analyst INH000017675", ""]
    if c.get("top_news"):
        L += ["TOP NEWS"] + [f"{i}. {t['headline']}: {t['text']}" for i, t in enumerate(c["top_news"][:5], 1)] + [""]
    sc = d.get("score") or {}
    if sc.get("last"):
        x = sc["last"]
        L += ["", f"SCORECARD: yesterday we said {x['verdict'].lower()} (~{x['est']:,}); Nifty opened {x['open']:,} "
                  f"({x['actual']:+.2f}%) {'RIGHT' if x['hit'] else 'WRONG'}. Last {sc['n']}: {sc['hits']}/{sc['n']}."]
    oc = (d.get("pre") or {}).get("opening") or {}
    if oc.get("verdict"):
        L += ["", f"OPENING CALL: {oc['verdict']} ~{oc['open_est']:,} ({oc['gap_pct']:+.2f}%)"]
        L += [f"  {f['name']}: {f['since_nifty_close_pct']:+.2f}% since Nifty close" for f in d["pre"].get("futures", []) if f.get("since_nifty_close_pct") is not None]
    L += ["", "INDEX ANALYSIS (S1 / Pivot / R1)"]
    for k, nm in (("NIFTY", "Nifty"), ("BANKNIFTY", "Bank Nifty"), ("SENSEX", "Sensex")):
        t = d["index_view"].get(k)
        if t:
            L.append(f"  {nm}: {t['s1']:,.0f} / {t['pivot']:,.0f} / {t['r1']:,.0f}")
            L += [f"    - {x}" for x in index_read(t)]
    for e in d.get("expiry_cards", []):
        L.append(f"  {e['name']} weekly expiry today" + (f": expected move +/-{e['move']:,} pts" if e.get("move") else ""))
    L.append("  " + d.get("plan_base", ""))
    if d.get("risks"):
        L += ["", "WHAT COULD HURT YOU TODAY"] + [f"- {r['title']}: {r['text']}" for r in d["risks"]]
    ks = d.get("ks") or {}
    items = [("+", x) for x in ks.get("positive_triggers", [])[:6]] + [("-", x) for x in ks.get("negative_triggers", [])[:4]]
    if items:
        L += ["", "STOCKS IN NEWS (news, not tips)"] + [f"{m} {x['name']} [{x.get('type', '')}]: {x['text']}" for m, x in items]
    if ks.get("events"):
        L += ["EVENTS TODAY"] + [f"- {e['name']}: {e['event']}" for e in ks["events"][:6]]
    for i, ar in enumerate(d.get("articles") or []):
        if i == 0:
            L += ["", "FROM OUR BLOG"]
        L += [f"- {ar['title']}" + (f": {ar['excerpt']}" if ar.get("excerpt") else ""), f"  {ar['url']}"]
    if c.get("note"):
        L += ["", "FROM THE RESEARCH DESK", c["note"], "Transforming Traders. - Team Stockizen Research"]
    L += ["", "Educational commentary only. Not a recommendation to buy, sell or hold any security.",
          "Stockizen Research | SEBI Registered Research Analyst INH000017675 | BSE Enlistment No. BSE/RA/25072024/6309",
          "Registration granted by SEBI, enlistment with BSE (RAASB) and certification from NISM in no way guarantee performance of the intermediary or provide any assurance of returns to investors.",
          "Investment in securities market is subject to market risks. Read all the related documents carefully before investing.",
          "Unsubscribe: {{{RESEND_UNSUBSCRIBE_URL}}}"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--image-base", default="", help="public URL of the issue folder (ends with /)")
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    d = json.loads((issue / "data.json").read_text())
    c = json.loads((issue / "content.json").read_text())
    for sec in ("stock", "sector", "global", "geopolitics", "regulatory"):
        c.setdefault("news", {}).setdefault(sec, [])
    for k in ("five_things", "reading", "articles"):
        c.setdefault(k, [])
    c.setdefault("index_view", {})

    dt = datetime.strptime(a.date, "%Y-%m-%d")
    d["date_label"] = dt.strftime("%a, %d %b %Y")
    gen_date = d.get("generated_date", a.date)
    d["edition_label"] = ("Pre-market edition" if a.date > gen_date
                          else EDITIONS.get(d["session_status"], "Daily edition"))
    d["bias_color"] = BIAS_COLORS.get(d["market_view"]["bias"], "#6b6b6b")
    d["snapshot"] = snapshot(d)
    d["tiles"] = [q for q in d["india"] if q["symbol"] != "^NSEI"][:4]

    # Levels map per index: pivots + (for Nifty) options walls, sorted top to bottom,
    # with distance from the last close worked out here, never typed by the writer
    ks0 = json.loads((issue / "key_stocks.json").read_text()) if (issue / "key_stocks.json").exists() else {}
    opts = {} if ks0.get("unavailable") else ks0.get("options", {})
    d["levels"] = {}
    for key, t in d["index_view"].items():
        rows = [("R2", t["r2"], "res"), ("R1", t["r1"], "res"), ("Pivot", t["pivot"], "piv"),
                ("Last close", t["close"], "close"), ("S1", t["s1"], "sup"), ("S2", t["s2"], "sup")]
        if key == "NIFTY" and opts.get("call_wall"):
            rows.append(("Call wall (options)", float(opts["call_wall"]), "res"))
        if key == "NIFTY" and opts.get("put_base"):
            rows.append(("Put base (options)", float(opts["put_base"]), "sup"))
        rows.sort(key=lambda r: -r[1])
        d["levels"][key] = [{"label": l, "level": v, "kind": k,
                             "dist": (v / t["close"] - 1) * 100} for l, v, k in rows]

    # ---- TODAY blocks (forward-looking, all numbers from code) ----
    pf = issue / "premarket.json"
    pre = json.loads(pf.read_text()) if pf.exists() else {}
    d["pre"] = pre
    op_ = pre.get("opening") or {}
    nifty_open = op_.get("open_est")
    if nifty_open:
        op_["pts"] = nifty_open - d["index_view"]["NIFTY"]["close"]
        op_["color"] = "#0a8a4a" if op_["gap_pct"] >= 0.10 else ("#d1342f" if op_["gap_pct"] <= -0.10 else "#6b6b6b")
        op_["note"] = open_note(d["index_view"]["NIFTY"], nifty_open)
    d["plan"], d["today_charts"] = {}, {}
    gap = (op_.get("gap_pct") or 0) / 100 if nifty_open else None
    d["implied"] = {k: round(t["close"] * (1 + gap)) for k, t in d["index_view"].items()} if gap is not None else {}
    # expiry-day card(s): Nifty on Tuesday (NSE), Sensex on Thursday (BSE), shifted for holidays
    cal = json.loads((ROOT / "config" / "holidays.json").read_text())
    hol = {x for k, v in cal.items() if k.isdigit() for x in v}
    vix = next((q["last"] for q in d["india"] if q["name"] == "INDIA VIX"), None)
    sx_opts = {} if ks0.get("unavailable") else ks0.get("sensex_options", {})
    d["expiry_cards"] = [expiry_card(k, nm, ex, d["index_view"][k], opts if k == "NIFTY" else sx_opts, vix, d["implied"].get(k))
                         for k, nm, ex in expiry_today(a.date, hol) if k in d["index_view"]]
    for key, t in d["index_view"].items():
        d["plan"][key] = game_plan(t, d["market_view"]["bias"], opts if key == "NIFTY" else None,
                                   nifty_open if key == "NIFTY" else None)
        lv = [("R1", t["r1"], "res"), ("Pivot", t["pivot"], "piv"), ("S1", t["s1"], "sup")]
        ow = opts if key == "NIFTY" else (sx_opts if key == "SENSEX" else {})
        if ow.get("call_wall"):
            lv.append(("Call wall", float(ow["call_wall"]), "res"))
        if ow.get("put_base"):
            lv.append(("Put base", float(ow["put_base"]), "sup"))
        if t.get("ohlc"):
            rel = f"charts/{key.lower()}_today.png"
            draw_today_chart(t["ohlc"], t["name"], lv, t["close"], issue / rel)
            d["today_charts"][key] = rel
    d["plan_base"] = base_line(d["index_view"]["NIFTY"], d["plan"]["NIFTY"])
    # index analysis cards: read + walls + expiry tag
    nxt = {e["event"].split(" ")[0]: e["day"] for e in upcoming_expiries(a.date, hol, days=8)}
    today_exp = {e["key"] for e in d["expiry_cards"]}
    d["index_cards"] = []
    for key, nm in (("NIFTY", "Nifty 50"), ("BANKNIFTY", "Bank Nifty"), ("SENSEX", "Sensex")):
        t = d["index_view"].get(key)
        if not t:
            continue
        ow = opts if key == "NIFTY" else (sx_opts if key == "SENSEX" else {})
        tag = None
        if key in today_exp:
            tag = "EXPIRY TODAY"
        elif key in ("NIFTY", "SENSEX"):
            short = "Nifty" if key == "NIFTY" else "Sensex"
            tag = f"Next expiry {nxt[short]}" if short in nxt else None
        d["index_cards"].append({"key": key, "name": nm, "t": t, "read": index_read(t), "walls": ow,
                                 "headline": index_headline(nm, t),
                                 "chart": d["today_charts"].get(key), "tag": tag,
                                 "implied": d["implied"].get(key)})
    d["cues"] = cues(d, pre=pre)
    d["timeline"], d["coming_up"] = timeline(ks0.get("calendar", []), a.date, opts)
    # add next expiries to "Coming up" (skip any the research desk already listed)
    cal_ev = [e for e in ks0.get("calendar", []) if "expiry" not in e.get("event", "").lower()]
    d["coming_up"] = [e for e in d["coming_up"] if "expiry" not in e.get("event", "").lower()]
    ups = [{"day": u["day"], "event": u["event"]} for u in upcoming_expiries(a.date, hol)]
    d["coming_up"] = [e for e in ups + d["coming_up"] if re.match(r"^[A-Za-z]{3}\s+\d", e.get("day", ""))][:4]
    d["_cal"] = ups + cal_ev

    # Markets at a glance (Morning Brew / WSJ Markets A.M. style strip)
    by_name = {q["name"]: q for q in d["india"]}
    by_name.update({q["name"]: q for grp in d["global"].values() for q in grp})
    glance_spec = [("NIFTY 50", "Nifty 50", "", ""), ("SENSEX", "Sensex", "", ""),
                   ("BANK NIFTY", "Bank Nifty", "", ""), ("INDIA VIX", "India VIX", "", ""),
                   ("S&P 500", "S&P 500", "", ""), ("USD/INR", "USD/INR", "₹", ""),
                   ("Brent Crude", "Brent", "$", ""), ("Gold", "Gold", "$", "")]
    def spark(vals):
        vals = [v for v in (vals or []) if v is not None][-5:]
        if len(vals) < 2:
            return ""
        lo, hi = min(vals), max(vals)
        bars = "▁▂▃▄▅▆▇█"
        return "".join(bars[int((v - lo) / (hi - lo) * 7)] if hi > lo else bars[3] for v in vals)

    def tint(p):
        a = abs(p or 0)
        if (p or 0) >= 0:
            return ("#e5f4e4", "#0a8a4a") if a < 0.5 else (("#a8dcb2", "#0b5a32") if a < 1.5 else ("#0a8a4a", "#ffffff"))
        return ("#fbebeb", "#d1342f") if a < 0.5 else (("#f4b4b1", "#7a1512") if a < 1.5 else ("#d1342f", "#ffffff"))

    d["glance"] = []
    for k, label, pre, suf in glance_spec:
        q = by_name.get(k)
        if not q or q["last"] is None:
            continue
        bg, ink = tint(q["change_pct"])
        d["glance"].append({"name": label, "last": q["last"], "change_pct": q["change_pct"],
                            "prefix": pre, "suffix": suf, "spark": spark(q.get("last6")),
                            "tint": bg, "ink": ink})
    short_names = ["Nifty 50", "Bank Nifty", "S&P 500", "Brent", "USD/INR", "Gold"]
    d["glance_short"] = [g for n in short_names for g in d["glance"] if g["name"] == n]
    fut = next((q for grp in d["global"].values() for q in grp if q["name"] == "S&P 500 Fut"), None)
    if fut and fut["last"] is not None:               # pre-market: show futures instead of cash close
        for g in d["glance_short"]:
            if g["name"] == "S&P 500":
                g.update(name="S&P 500 futures", last=fut["last"], change_pct=fut["change_pct"])
    art = c.get("article") or {}
    art_words = sum(len((x.get("p") or "").split()) for x in art.get("sections", []))
    d["article_min"] = max(1, round(art_words / 200))
    d["sector_max"] = max([abs(s["change_pct"]) for s in d["sectors"]] + [0.5])

    # market data for tagged stocks + sector sparklines (from enrich_news.py)
    sf = issue / "stocks.json"
    st = json.loads(sf.read_text()) if sf.exists() else {"stocks": {}, "sectors": {}}
    d["stocks"], d["sector_spark"] = st.get("stocks", {}), st.get("sectors", {})

    ff = issue / "fno.json"
    d["fno"] = json.loads(ff.read_text()) if ff.exists() else {}

    # Key Stocks to Watch research (prompts/key_stocks.md); section hidden if missing
    kf = issue / "key_stocks.json"
    ks = json.loads(kf.read_text()) if kf.exists() else {}
    d["ks"] = {} if ks.get("unavailable") else ks

    # sector news sits under its sector's scoreboard row
    names = {x["name"] for x in d["sectors"]}
    d["sector_news"], d["other_sector_news"] = {}, []
    for item in c["news"].get("sector", []):
        if item.get("sector") in names:
            d["sector_news"].setdefault(item["sector"], []).append(item)
        else:
            d["other_sector_news"].append(item)

    st_cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text())
    comp = yaml.safe_load((ROOT / "config" / "compliance.yaml").read_text())

    # Companies named in this issue -> Regulation 19 conflict check
    named = {}
    for sec in ("positive_triggers", "negative_triggers"):
        for it in d["ks"].get(sec, []):
            for sym in it.get("symbols", []):
                named.setdefault(sym, it["name"])
    for it in c["news"].get("stock", []):
        for sym in it.get("symbols", []):
            named.setdefault(sym, sym)
    cf = comp.get("conflicts", {})
    labels = {"financial_interest": "have a financial interest in",
              "one_percent_or_more": "hold 1% or more of",
              "compensation_last_12m": "received compensation in the past 12 months from",
              "officer_director_employee": "served as officer, director or employee of",
              "managed_public_offer_12m": "managed or co-managed a public offer in the past 12 months for",
              "market_making": "are engaged in market making in"}
    d["conflict_hits"] = [f"Stockizen Research or its associates {txt} {named[s]} ({s})."
                          for key, txt in labels.items() for s in (cf.get(key) or []) if s in named]
    d["named_count"] = len(named)
    d["date_long"] = dt.strftime("%B %d, %Y").replace(" 0", " ")
    d["year"] = dt.year
    read_online = "https://www.stockizenresearch.com"   # email-only: share/calendar point to signup
    q = urllib.parse.quote
    share_txt = f'{c.get("subject", "Stockizen Daily")} | Stockizen Daily'
    share = {"whatsapp": "https://wa.me/?text=" + q(share_txt + " " + read_online),
             "x": "https://twitter.com/intent/tweet?text=" + q(share_txt) + "&url=" + q(read_online),
             "telegram": "https://t.me/share/url?url=" + q(read_online) + "&text=" + q(share_txt),
             "linkedin": "https://www.linkedin.com/sharing/share-offsite/?url=" + q(read_online)}

    # calendar rows with Google Calendar links when the day is a real date ("Mon 30 Nov")
    d["calendar_links"] = []
    for e in d.get("_cal") or d["ks"].get("calendar", []):
        gcal = None
        m = re.match(r"^(?:[A-Za-z]{3}\s+)?(\d{1,2})\s+([A-Za-z]{3})", e.get("day", ""))
        if m:
            try:
                ev = datetime.strptime(f"{m.group(1)} {m.group(2)} {dt.year}", "%d %b %Y")
                if ev < dt.replace(day=1) and dt.month == 12:
                    ev = ev.replace(year=dt.year + 1)
                nxt = ev.toordinal() + 1
                end = datetime.fromordinal(nxt)
                gcal = ("https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + q(e["event"][:90])
                        + "&dates=" + ev.strftime("%Y%m%d") + "/" + end.strftime("%Y%m%d")
                        + "&details=" + q("From Stockizen Daily: " + read_online))
            except ValueError:
                gcal = None
        d["calendar_links"].append({**e, "gcal": gcal})


    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
    env.filters["inr"] = inr
    env.filters["unwatch"] = lambda t: (lambda x: x[:1].upper() + x[1:])(re.sub(r"^\s*watch( for| the)?\s+", lambda m: "the " if m.group(1) == " the" else "", t or "", flags=re.I))
    env.filters["inr0"] = lambda v: inr(v, 0)
    env.filters["inr_in"] = inr_in
    env.filters["add_mark"] = lambda it, m: {**it, "_mark": m}
    env.filters["commafy"] = lambda t: re.sub(r"(\d)(?=(\d{3})+(?!\d))", r"\1,", str(t))
    env.filters["smart"] = lambda v: inr(v, 0) if v is not None and abs(v) >= 1000 else inr(v)
    tpl = env.get_template("email.html.j2")
    # blog articles (Mon/Wed/Fri only; file absent on other days)
    af = issue / "articles.json"
    d["articles"] = json.loads(af.read_text()).get("articles", [])[:2] if af.exists() else []

    # edition number: this issue's position among all issues sent
    d["issue_no"] = len([x for x in (ROOT / "issues").iterdir() if x.is_dir() and x.name <= a.date and (x / "data.json").exists()])
    # ---- markets ticker (Morning Brew style): last close for India, live for the rest ----
    tk = []
    pre_ = d.get("pre") or {}
    g = pre_.get("gift") or {}
    if g.get("accepted"):
        tk.append({"name": "GIFT Nifty", "val": f"{g['value']:,.0f}", "chg": g["adj_gap_pct"], "fmt": "pct"})
    for f in pre_.get("futures", [])[:3]:
        if f.get("since_nifty_close_pct") is not None:
            tk.append({"name": f["name"].replace(" futures", " fut").replace("Nasdaq 100", "Nasdaq"),
                       "val": f"{f['last']:,.0f}", "chg": f["since_nifty_close_pct"], "fmt": "pct"})
    for m in pre_.get("macro", []):
        if m.get("chg_pct") is not None:
            val = (f"${m['last']:,.2f}" if m["unit"] == "$" and m["last"] < 1000 else f"${m['last']:,.0f}" if m["unit"] == "$" else f"₹{m['last']:,.2f}")
            tk.append({"name": m["name"].replace("Brent crude", "Brent"), "val": val, "chg": m["chg_pct"], "fmt": "pct"})
    for x in pre_.get("asia", []):
        if x.get("live") and x.get("chg_pct") is not None:
            tk.append({"name": x["name"], "val": f"{x['last']:,.0f}", "chg": x["chg_pct"], "fmt": "pct"})
    d["ticker"] = tk[:9]

    # ---- scorecard + risk radar + 3-line summary (the 90-second layer) ----
    d["score"] = scorecard.build(a.date, d)
    d["risks"] = build_risks(d, c)
    d["three"] = build_three(d, c)
    d["subject"], d["preheader"] = build_subject(d, c)
    (issue / "meta.json").write_text(json.dumps({"subject": d["subject"], "preheader": d["preheader"]}, ensure_ascii=False))
    def build(img_fn, unsub, template=None):
        html = (template or tpl).render(d=d, c=c, s=st_cfg, img=img_fn, unsubscribe_url=unsub,
                          read_online=read_online, share=share,
                          read_min=read_min, comp=comp)
        # minify (Gmail clips emails over ~102 KB): drop line breaks between
        # block tags, keep a single space between inline tags so words don't merge
        html = re.sub(r">\s*\n\s*<(?=/?(?:table|tr|td|div|p|br|img|!--|body|html|head|meta|style|title|tbody)\b)",
                      "><", html)
        html = re.sub(r">\s*\n\s*<", "> <", html)
        return re.sub(r"[ \t]{2,}", " ", html)

    # reading time (Axios-style respect for the reader's time): render once, count words
    read_min = 5
    def words_of(html):
        for marker in ("IMPORTANT DISCLOSURES", "COMPACT DISCLOSURES", "<!-- ENGAGE", "<!-- DISCLOSURES"):
            html = html.split(marker)[0]                    # ads and legal text aren't "reading time"
        html = re.sub(r'<table data-scan="1".*?</table>', " ", html, flags=re.S)   # data tables are scanned
        html = re.sub(r'<table class="t".*?</table>', " ", html, flags=re.S)
        t = re.sub(r"<style.*?</style>|<script.*?</script>|<[^>]+>", " ", html, flags=re.S)
        return len(t.split())
    first = build(lambda p: a.image_base + p, "#")
    read_min = max(1, round(words_of(first) / 230))
    d["word_count"] = words_of(first)
    email = build(lambda p: a.image_base + p, "{{{RESEND_UNSUBSCRIBE_URL}}}")
    embed = lambda p: "data:image/png;base64," + base64.b64encode((issue / p).read_bytes()).decode()
    preview = build(embed, "#")
    (issue / "email.html").write_text(email)
    (issue / "preview.html").write_text(preview)
    (issue / "email.txt").write_text(plain_text(d, c))
    print(f"Rendered {a.date}: email.html ({len(email)//1024} KB, {d['word_count']} words, {read_min}-min read)"
          )
    if len(email.encode()) > 100_000:
        print("WARNING: HTML over ~100 KB - Gmail will clip the message")


if __name__ == "__main__":
    main()
