"""Latest 2 articles from stockizenresearch.com/blog for the "From our blog" section.

Runs on Monday, Wednesday and Friday only (other days the section is skipped).
Source: the same API the website's blog page calls.
  POST https://stockizeadmin.stockizenresearch.com/api/blog/list  {}  ->  {success, data:[...]}
  each post: id, strTitle, strDescription (HTML), strPhoto, category_name, author, strSlug
  post URL:  https://www.stockizenresearch.com/blogpost/<strSlug>

Writes issues/<date>/articles.json. On any failure it writes nothing and the
email simply goes out without the section (never blocks the send).
Optional fallback: config/articles_pinned.json (same shape as the output) is used
when the API is unreachable, so you can hand-pick posts.
"""
import argparse, datetime as dt, html, json, re, sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
API = "https://stockizeadmin.stockizenresearch.com/api/blog/list"
SITE = "https://www.stockizenresearch.com"
ASSET_BASE = "https://stockizeadmin.stockizenresearch.com/"
ARTICLE_DAYS = {0, 2, 4}          # Mon, Wed, Fri
N = 2


def excerpt(raw, words=32):
    t = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    t = re.sub(r"\s+", " ", t).strip()
    w = t.split()
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


def photo(p):
    if not p:
        return None
    return p if p.startswith("http") else ASSET_BASE + p.lstrip("/")


def from_api():
    r = requests.post(API, json={}, timeout=20, headers={"User-Agent": "StockizenNewsletter/1.0"})
    r.raise_for_status()
    js = r.json()
    if not js.get("success"):
        raise RuntimeError("API returned success=false")
    posts = [p for p in js.get("data", []) if p.get("strSlug") and p.get("strTitle")]
    posts.sort(key=lambda p: p.get("id") or 0, reverse=True)       # newest first
    out = []
    for p in posts[:N]:
        out.append({
            "title": p["strTitle"].strip(),
            "excerpt": excerpt(p.get("strDescription")),
            "category": (p.get("category_name") or "").strip(),
            "image": photo(p.get("strPhoto")),
            "url": f"{SITE}/blogpost/{p['strSlug']}",
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--force", action="store_true", help="run even on Tue/Thu")
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date)
    issue = ROOT / "issues" / a.date
    issue.mkdir(parents=True, exist_ok=True)
    out = issue / "articles.json"
    if day.weekday() not in ARTICLE_DAYS and not a.force:
        out.unlink(missing_ok=True)
        print("articles: not a Mon/Wed/Fri issue, section skipped")
        return
    try:
        arts = from_api()
        src = "api"
    except Exception as e:                               # never block the send
        print(f"articles: API failed ({e})", file=sys.stderr)
        pinned = ROOT / "config" / "articles_pinned.json"
        arts = json.loads(pinned.read_text())[:N] if pinned.exists() else []
        src = "pinned"
    if not arts:
        out.unlink(missing_ok=True)
        print("articles: none available, section skipped")
        return
    out.write_text(json.dumps({"source": src, "articles": arts}, ensure_ascii=False, indent=2))
    print(f"articles: {len(arts)} from {src}")


if __name__ == "__main__":
    main()
