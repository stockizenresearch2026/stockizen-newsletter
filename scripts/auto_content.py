"""Fallback writer: builds a plain but valid content.json from data.json and
news.json with no AI. Used only if the Claude step fails or hits plan limits,
so subscribers still get the numbers, charts and headlines on time.
Usage: python scripts/auto_content.py --date YYYY-MM-DD
"""
import argparse, json, pathlib, re

SECTOR_WORDS = [("Bank", r"\bbank"), ("IT", r"\b(it|software|tech)\b"), ("Auto", r"\b(auto|car|vehicle|ev)\b"),
                ("Pharma", r"pharma|drug|health"), ("FMCG", r"fmcg|consumer goods"), ("Metal", r"metal|steel|alumin|copper|zinc"),
                ("Realty", r"realty|real estate|housing"), ("Energy", r"oil|gas|energy|power|crude|refin"),
                ("Infra", r"infra|order|construction|capex|transmission"), ("Fin Services", r"nbfc|insur|financ")]


def guess_sector(title):
    for name, rx in SECTOR_WORDS:
        if re.search(rx, title, re.I):
            return name
    return "Other"

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    issue = ROOT / "issues" / a.date
    d = json.loads((issue / "data.json").read_text())
    n = json.loads((issue / "news.json").read_text())["sections"]
    mv, nifty = d["market_view"], d["index_view"]["NIFTY"]

    def idx(t):
        side = "above" if t["close"] > t["dma20"] else "below"
        return (f"{t['name']} closed at {t['close']:,.2f} ({t['change_pct']:+.2f}%), {side} its 20-DMA "
                f"of {t['dma20']:,.0f}. Structure: {t['structure'].lower()}, RSI(14) at {t['rsi14']}. "
                f"Pivot zone {t['s1']:,.0f} to {t['r1']:,.0f} for the session.")

    up = [x["text"] for x in mv["drivers"] if x["points"] > 0]
    dn = [x["text"] for x in mv["drivers"] if x["points"] < 0]
    content = {
        "subject": f"Nifty {nifty['change_pct']:+.2f}% | Market view: {mv['bias']}"[:50],
        "preheader": "Index view, global cues and the news that matters today.",
        "tldr": [f"Index bias: {mv['bias']} (score {mv['score']:+d})",
                 f"Nifty last close {nifty['close']:,.2f} ({nifty['change_pct']:+.2f}%)",
                 f"Pivot {nifty['pivot']:,.0f}, support {nifty['s1']:,.0f}, resistance {nifty['r1']:,.0f}"],
        "number": {"figure": f"{nifty['change_pct']:+.2f}%", "label": "Nifty's move in the last session",
                   "context": "Read the market view below for what's behind it."},
        "poll": {"question": "What do you check first before the market opens?",
                 "options": ["GIFT Nifty", "FII/DII flows", "Global markets", "Nothing, I just wait"]},
        "intro": [f"Nifty closed at {nifty['close']:,.2f} in the last session, a move of {nifty['change_pct']:+.2f}%.",
                  f"Our rules-based index bias for today reads {mv['bias']} (score {mv['score']:+d}). Here is everything behind that reading, plus the news that matters before 9:15."],
        "signoff_ask": "Hit reply and tell me what you'd like more of in this email. I read every reply.",
        "market_view": {
            "headline": f"Rules-based index bias is {mv['bias']} (score {mv['score']:+d})",
            "summary": ("Supporting: " + "; ".join(up) + ". " if up else "") +
                       ("Weighing: " + "; ".join(dn) + "." if dn else ""),
            "watch": [f"Nifty pivot {nifty['pivot']:,.0f}, R1 {nifty['r1']:,.0f}, S1 {nifty['s1']:,.0f}",
                      "Overnight global cues and crude", "FII/DII flow data after the close"],
        },
        "index_view": {k: idx(t) for k, t in d["index_view"].items()},
        "sector_take": "", "global_take": "",
        "news": {sec: [{"headline": i["title"], "why_it_matters": i["snippet"][:160] or "Read the full story at the source.",
                        "source": i["source"], "link": i["link"], "symbols": [],
                        **({"sector": guess_sector(i["title"])} if sec == "sector" else {})}
                       for i in n.get(sec, [])[:k]]
                 for sec, k in (("stock", 3), ("regulatory", 2))},
        "articles": [],
        "five_things": [{"title": i["title"], "text": i["snippet"][:200], "why": "", "watch": "How the market reacts in the first hour.", "link": i["link"]}
                        for i in (n.get("global", [])[:3] + n.get("geopolitics", [])[:2])],
        "term": {"term": "Pivot point", "explain": "The average of the previous session's high, low and close. Traders use it as a reference line: trading above it is read as firmer, below it as weaker."},
        "reading": [],
        "_fallback": True,
    }
    (issue / "content.json").write_text(json.dumps(content, indent=2, ensure_ascii=False))
    print("Fallback content.json written")


if __name__ == "__main__":
    main()
