"""Compliance + quality gate for content.json. Exit code 1 = do NOT send.

Hard rules block the issue. Soft words (buy/sell/hold...) are written to
gate.json for the Claude reviewer step to judge in context, because
"FPIs sold ₹2,000 cr" is news, not advice.
Usage: python scripts/compliance.py --date YYYY-MM-DD
"""
import argparse, json, pathlib, re, sys
from datetime import timedelta, date, datetime

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent

HARD = {
    r"price\s+target|target\s+price|\btgt\b|\btarget\s+(?:of\s+|at\s+)?(?:₹|rs\.?\s?)?\d": "target level",
    r"stop[- ]?loss|\bSL\b": "stop-loss",
    r"\bentry\s+(?:at|near|around|above|below|level|zone|point|price)\b": "entry level",
    r"multibagger|sure[- ]?shot|risk[- ]?free|guarantee|assured return": "promise words",
    r"\d+\s?%\s+(?:returns?|accuracy|success rate)": "return / accuracy claim",
    r"\b(?:we|our)\s+(?:recommend|suggest)": "recommendation wording",
    r"\bno\.?\s?1\b|number one|best (?:research|analyst|advis)|leading (?:research|analyst|advis)|top (?:research analyst|advis)": "superlative about the firm (Advertisement Code)",
    r"—": "em-dash",
}
SOFT = r"\b(buy|buying|sell|selling|accumulate|hold|exit|book profits?|add on dips)\b"
LINK_OK = re.compile(r"^https?://")


def texts(c):
    """Yield (where, text) for every written field."""
    yield "subject", c.get("subject", "")
    yield "preheader", c.get("preheader", "")
    for i, para in enumerate(c.get("intro", [])):
        yield f"intro[{i}]", para
    poll = c.get("poll") or {}
    yield "poll", " ".join([poll.get("question", "")] + poll.get("options", []))
    yield "signoff_ask", c.get("signoff_ask", "")
    mv = c.get("market_view", {})
    yield "market_view.headline", mv.get("headline", "")
    yield "market_view.summary", mv.get("summary", "")
    for i, w in enumerate(mv.get("watch", [])):
        yield f"market_view.watch[{i}]", w
    for k, v in c.get("index_view", {}).items():
        yield f"index_view.{k}", v
    yield "sector_take", c.get("sector_take", "")
    for i, t in enumerate(c.get("five_things", [])):
        yield f"five_things[{i}]", f"{t.get('title','')} {t.get('text','')} {t.get('why','')}"
    for i, t in enumerate(c.get("tldr", [])):
        yield f"tldr[{i}]", t
    num = c.get("number") or {}
    yield "number", f"{num.get('figure','')} {num.get('label','')} {num.get('context','')}"
    art = c.get("article") or {}
    yield "article", " ".join([art.get("title", ""), art.get("kicker", ""), art.get("takeaway", "")] +
                              [x.get("p", "") for x in art.get("sections", [])])
    ch = c.get("chain") or {}
    yield "chain", " ".join([ch.get("title", "")] + ch.get("steps", []) + ch.get("helps", []) + ch.get("hurts", []))
    term = c.get("term") or {}
    yield "term", f"{term.get('term','')} {term.get('explain','')}"
    yield "flows_today", c.get("flows_today", "")
    yield "note", c.get("note", "")
    for i, t in enumerate(c.get("top_news") or []):
        yield f"top_news[{i}]", f"{t.get('headline', '')} {t.get('text', '')}"
    for i, r in enumerate(c.get("risks") or []):
        yield f"risks[{i}]", f"{r.get('title', '')} {r.get('text', '')}"
    for i, t in enumerate(c.get("five_things", [])):
        yield f"five_things[{i}].watch", t.get("watch", "")
    qz = c.get("quiz") or {}
    yield "quiz", " ".join([qz.get("question", ""), *qz.get("options", []), qz.get("explain", "")])
    for i, r in enumerate(c.get("reading", [])):
        yield f"reading[{i}]", f"{r.get('title','')} {r.get('why','')}"
    yield "global_take", c.get("global_take", "")
    yield "flows_take", c.get("flows_take", "")
    yield "flows_short", c.get("flows_short", "")
    for k, v in (c.get("bottom") or {}).items():
        yield f"bottom.{k}", v
    for k, v in ((c.get("article") or {}).get("brief") or {}).items():
        yield f"article.brief.{k}", v
    for sec, items in c.get("news", {}).items():
        for i, n in enumerate(items):
            yield f"news.{sec}[{i}]", f"{n.get('headline','')} {n.get('why_it_matters','')}"


def known_numbers(*objs):
    """Every number in data.json / news.json, in the formats a writer might use."""
    vals = set()

    def walk(o):
        if isinstance(o, dict):
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            for x in (o, abs(o)):
                for f in (f"{x:,.2f}", f"{x:,.1f}", f"{x:,.0f}", f"{x:.2f}", f"{x:.1f}", f"{x:.0f}"):
                    vals.add(f)
        elif isinstance(o, str):
            vals.update(re.findall(r"\d[\d,]*(?:\.\d+)?", o))
    for o in objs:
        walk(o)
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    try:
        c = json.loads((issue / "content.json").read_text())
    except Exception as e:
        print("content.json missing or invalid:", e); sys.exit(1)
    news_links = {n["link"] for items in json.loads((issue / "news.json").read_text())["sections"].values()
                  for n in items}

    data = json.loads((issue / "data.json").read_text())
    news = json.loads((issue / "news.json").read_text())
    stocks_f = issue / "stocks.json"
    stocks = json.loads(stocks_f.read_text()) if stocks_f.exists() else {}
    ks_f = issue / "key_stocks.json"
    ks = json.loads(ks_f.read_text()) if ks_f.exists() else {}
    if ks.get("unavailable"):
        ks = {}
    fno_f = issue / "fno.json"
    fno = json.loads(fno_f.read_text()) if fno_f.exists() else {}
    known = known_numbers(data, news, stocks, ks, fno)

    hard, soft = [], []
    def ks_texts(k):
        for i, d in enumerate(k.get("drivers", [])):
            yield f"key_stocks.drivers[{i}]", f"{d.get('title','')} {d.get('text','')}"
        if k.get("big_figure"):
            yield "key_stocks.big_figure", k["big_figure"].get("text", "")
        for sec in ("positive_triggers", "negative_triggers"):
            for i, it in enumerate(k.get(sec, [])):
                yield f"key_stocks.{sec}[{i}]", f"{it.get('text','')} {it.get('status','')}"
                if not it.get("source"):
                    hard.append(f"key_stocks.{sec}[{i}]: no source given")
        for i, t in enumerate(k.get("themes", [])):
            yield f"key_stocks.themes[{i}]", t.get("text", "")
        for i, t in enumerate(k.get("notes", [])):
            yield f"key_stocks.notes[{i}]", t
        for i, e in enumerate(k.get("calendar", [])):
            yield f"key_stocks.calendar[{i}]", e.get("event", "")

    hard_pre = []
    for where, t in ks_texts(ks):
        for rx, why in HARD.items():
            if re.search(rx, t, re.I):
                hard_pre.append(f"{where}: {why} -> \"{t[:120]}\"")
        soft += [f"{where}: '{m.group(0)}' in \"{t[:120]}\"" for m in re.finditer(SOFT, t, re.I)]
    hard += hard_pre

    for where, t in texts(c):
        for rx, why in HARD.items():
            if re.search(rx, t, re.I):
                hard.append(f"{where}: {why} -> \"{t[:120]}\"")
        soft += [f"{where}: '{m.group(0)}' in \"{t[:120]}\"" for m in re.finditer(SOFT, t, re.I)]
        for num in re.findall(r"\d[\d,]*(?:\.\d+)?", t):
            num = num.rstrip(",.")
            if num.replace(",", "").isdigit() and int(num.replace(",", "")) <= 31:
                continue                     # small counts, dates, "3 items", RSI(14)
            if num not in known:
                hard.append(f"{where}: number {num} not found in data.json/news.json (possible invented figure)")

    subj = c.get("subject", "")
    if not subj or len(subj) > 50:
        hard.append(f"subject missing or over 50 chars ({len(subj)})")
    if re.search(r"\b[A-Z]{5,}\b", subj) and not re.search(r"\b(NIFTY|SENSEX|SEBI|OPEC)\b", subj):
        hard.append("subject has an ALL-CAPS word (spam signal)")
    if not c.get("market_view", {}).get("headline"):
        hard.append("market_view.headline missing")
    for sec, items in c.get("news", {}).items():
        for i, n in enumerate(items):
            if not LINK_OK.match(n.get("link", "")) or n["link"] not in news_links:
                hard.append(f"news.{sec}[{i}]: link not found in news.json (possible invented link)")
    art_link = (c.get("article") or {}).get("link")
    if art_link and art_link not in news_links:
        hard.append("article.link not found in news.json (own articles)")
    for key in ("five_things", "reading", "top_news"):
        for i, n in enumerate(c.get(key, [])):
            if n.get("link") and n["link"] not in news_links:
                hard.append(f"{key}[{i}]: link not found in news.json (possible invented link)")
    for i, t in enumerate(c.get("five_things", [])):
        n_words = len(f"{t.get('title','')} {t.get('text','')} {t.get('why','')}".split())
        if n_words > 55:
            soft.append(f"five_things[{i}] is {n_words} words (target 45)")
    total_news = sum(len(v) for v in c.get("news", {}).values()) + len(c.get("five_things", []))
    if total_news < 3:
        soft.append(f"only {total_news} news items")

    # ---- SEBI disclosure set-up (config/compliance.yaml) ----
    comp_txt = (ROOT / "config" / "compliance.yaml").read_text()
    comp = yaml.safe_load(comp_txt)
    fills = [ln.strip() for ln in comp_txt.splitlines()
             if "[FILL" in ln and not ln.strip().startswith("#")]
    if fills:
        hard.append(f"compliance.yaml has {len(fills)} [FILL] field(s) still empty, e.g. {fills[0][:80]}")
    cf = comp.get("conflicts", {})
    try:
        age = (date.fromisoformat(a.date) - datetime.strptime(str(cf.get("last_reviewed")), "%Y-%m-%d").date()).days
        if age > 35:
            hard.append(f"conflict-of-interest declaration is {age} days old (update monthly)")
        elif age >= 28:
            soft.append(f"conflict-of-interest declaration is {age} days old: re-confirm holdings and update last_reviewed")
    except ValueError:
        hard.append("conflict-of-interest declaration date missing in compliance.yaml")
    # Live-price contradiction guard: futures/crude/rupee/GIFT figures come from code at 07:10,
    # so a writer-quoted % for them (written ~06:30) could contradict the opening call.
    LIVE_RX = re.compile(r"(brent|crude|rupee|usd/inr|futures|gift nifty|dow|nasdaq)[^.]{0,40}?[-+]?\d+(\.\d+)?\s?%", re.I)
    for where, t in texts(c):
        if t and LIVE_RX.search(t):
            hard.append(f"{where}: quotes a live-market % (futures/crude/rupee) that code shows live; drop the number -> \"{t[:100]}\"")
    if not c.get("note"):
        soft.append("no research-desk note today (the email still sends without it)")
    # Stale data guard: yesterday's numbers must really be from the last trading session
    try:
        cal = json.loads((ROOT / "config" / "holidays.json").read_text())
        hol = {x for k, v in cal.items() if k.isdigit() for x in v}
        prev = date.fromisoformat(a.date) - timedelta(days=1)
        while prev.weekday() >= 5 or prev.isoformat() in hol:
            prev -= timedelta(days=1)
        as_of = str(data["index_view"]["NIFTY"]["as_of"])[:10]
        if as_of != prev.isoformat():
            hard.append(f"stale market data: Nifty close is from {as_of}, expected {prev.isoformat()} (data source lag?)")
    except Exception as e:
        hard.append(f"could not verify data freshness: {e}")
    named = set()
    for sec in ("positive_triggers", "negative_triggers"):
        for it in ks.get(sec, []):
            named.update(it.get("symbols", []))
    for it in c.get("news", {}).get("stock", []):
        named.update(it.get("symbols", []))
    held = named & set(cf.get("financial_interest") or [])
    if held:
        soft.append(f"named companies where Stockizen/associates hold an interest: {sorted(held)} - "
                    "trading restrictions under Regulation 16 apply around this publication")

    (issue / "gate.json").write_text(json.dumps({"hard": hard, "soft": soft}, indent=2, ensure_ascii=False))
    print(f"Gate: {len(hard)} hard issue(s), {len(soft)} soft flag(s) for reviewer")
    for h in hard:
        print("  BLOCK:", h)
    sys.exit(1 if hard else 0)


if __name__ == "__main__":
    main()
