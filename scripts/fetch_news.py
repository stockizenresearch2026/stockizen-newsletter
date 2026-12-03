"""Collect the last 24h of market news from RSS and sort it into sections.
Output: issues/<DATE>/news.json   (headline, source, time, link, short snippet)

Only headlines and short snippets are kept; the newsletter summarises in its
own words and links back to the source.
Usage:  python scripts/fetch_news.py [--date YYYY-MM-DD] [--hours 24]
"""
import argparse, html, json, pathlib, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import feedparser, requests, yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}

RULES = [  # checked in order; first match wins over the feed's default
    ("geopolitics", r"\b(war|tariffs?|sanctions?|israel|iran|gaza|russia|ukraine|taiwan|nato|opec|ceasefire|missile|"
                    r"geopolitic|trade deal|trade war|white house|kremlin|beijing|election|border|middle east)\b"),
    ("global",      r"\b(wall street|nasdaq|dow jones|s&p 500|fed\b|federal reserve|ecb|bank of japan|boj|treasur(y|ies)|"
                    r"global markets?|asian markets?|european (stocks|markets)|nikkei|hang seng|dollar index|"
                    r"crude|brent|gold|bitcoin|us economy|china economy)\b"),
    ("sector",      r"\b(sector|sectoral|it stocks|bank(ing)? stocks|pharma|auto (stocks|sector|sales)|metal stocks|"
                    r"fmcg|realty|psu banks?|telecom|cement|defence stocks|power stocks|oil marketing|nbfcs?|"
                    r"nifty (it|bank|auto|pharma|metal|fmcg|realty|energy|psu)|industry|capex)\b"),
]


# Relevance: what moves Indian markets gets points; lifestyle/noise loses them.
BOOST = [(r"\b(nifty|sensex|bank nifty|fii|fpi|dii|rbi|sebi|repo|inflation|cpi|gdp|rupee|crude|brent|"
          r"fed|tariff|earnings|results|q[1-4]|guidance|order|ipo|qip|block deal|bulk deal|buyback|"
          r"dividend|bonus|split|rating|downgrade|upgrade|usfda|merger|acquisition|stake)\b", 2),
         (r"\b(₹|rs\.?)\s?[\d,.]+\s?(crore|cr|lakh)\b|\$\s?[\d.]+\s?(bn|billion|mn|million)", 2),
         (r"\b(stock|stocks|shares|market|markets|index|sector|investors?)\b", 1)]
PENALTY = [r"\b(horoscope|recipe|celebrity|bollywood|cricket|festival|wedding|travel|weather|"
           r"lottery|podcast|webinar|quiz|photos?|video|watch:|opinion:)\b",
           r"\b(surges?|soars?|zooms?|rockets?|skyrockets?|jumps?|rall(?:y|ies))\s+(?:over\s+|up to\s+)?\d{2,}\s?%",  # hype
           r"\btop picks?\b|\bpicks?\b.*\btarget\b|\bcan the rally\b"]
TRUSTED_SOURCES = {"ET Markets": 2, "ET Stocks": 2, "Business Standard": 2, "Mint Markets": 2,
                   "Reuters": 3, "Bloomberg": 3, "RBI": 3, "SEBI": 3, "Moneycontrol": 1,
                   "The Economic Times": 2, "Business Today": 1, "CNBC TV18": 1, "NDTV Profit": 1}


def relevance(title, snippet, source, hours_old):
    text = f"{title} {snippet}"
    score = sum(w for rx, w in BOOST if re.search(rx, text, re.I))
    score -= sum(3 for rx in PENALTY if re.search(rx, text, re.I))
    score += TRUSTED_SOURCES.get(source, 0)
    score += 2 if hours_old <= 12 else (1 if hours_old <= 24 else 0)
    return score


def clean(t, n=None):
    t = re.sub(r"<[^>]+>", " ", html.unescape(t or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:n].rsplit(" ", 1)[0] + "...") if n and len(t) > n else t


def when(e):
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k):
            return datetime(*e[k][:6], tzinfo=timezone.utc)
    for k in ("published", "updated"):
        try:
            d = parsedate_to_datetime(e[k])
            return d if d.tzinfo else d.replace(tzinfo=IST)
        except Exception:
            pass
    return None


def tokens(title):
    return set(re.findall(r"[a-z0-9]{3,}", title.lower()))


def fetch(feed):
    try:
        r = requests.get(feed["url"], headers=UA, timeout=20)
        r.raise_for_status()
        return feed, feedparser.parse(r.content).entries
    except Exception as e:
        print(f"  ! {feed['name']}: {e}")
        return feed, []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(IST).strftime("%Y-%m-%d"))
    ap.add_argument("--hours", type=int, default=None,
                    help="look-back window (default 24h, 72h on Mondays)")
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config" / "feeds.yaml").read_text())
    hours = a.hours or (72 if datetime.strptime(a.date, "%Y-%m-%d").weekday() == 0 else 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    exclude = re.compile("|".join(cfg["exclude_title"]), re.I)
    trusted = {t.lower() for t in cfg.get("trusted_publishers", [])}

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(fetch, cfg["feeds"]))

    items, seen = [], []
    for feed, entries in results:
        for e in entries:
            title = clean(e.get("title"))
            if " - " in title and feed["name"] == "Google News":   # strip " - Publisher"
                title, pub = title.rsplit(" - ", 1)
                if trusted and pub.strip().lower() not in trusted:
                    continue                                        # unknown publisher
            else:
                pub = feed["name"]
            ts = when(e)
            if not title or not ts or ts < cutoff or exclude.search(title):
                continue
            tk = tokens(title)
            if any(len(tk & s) / max(1, len(tk | s)) > 0.55 for s in seen):
                continue                                            # near-duplicate headline
            seen.append(tk)
            section = feed["section"]
            if section not in ("regulatory", "own"):
                for name, rx in RULES:
                    if re.search(rx, title, re.I):
                        section = name
                        break
            hours_old = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
            snippet = clean(e.get("summary"), 260)
            score = relevance(title, snippet, pub, hours_old)
            if score < 3 and section not in ("regulatory", "own"):
                continue                                            # low-relevance noise
            items.append({"section": section, "title": title, "source": pub, "score": score,
                          "time_ist": ts.astimezone(IST).strftime("%d %b %I:%M %p"),
                          "ts": ts.isoformat(), "link": e.get("link"),
                          "snippet": snippet})

    caps = {"stock": 15, "sector": 10, "global": 10, "geopolitics": 8, "regulatory": 6, "own": 3}
    out = {"date": a.date, "window_hours": hours, "sections": {}}
    for sec, cap in caps.items():
        sec_items = sorted([i for i in items if i["section"] == sec],
                           key=lambda i: (i["score"], i["ts"]), reverse=True)
        out["sections"][sec] = sec_items[:cap]

    dest = ROOT / "issues" / a.date
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "news.json").write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print("news.json:", {k: len(v) for k, v in out["sections"].items()})


if __name__ == "__main__":
    main()
