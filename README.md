# Stockizen Daily - newsletter template + automation (Part 1)

Layout follows Vaibhav Sisinty's "Staying Ahead" style: date + Read online,
black masthead with yellow title, one-click reader poll, story-led intro,
bordered section cards, dashed "Presented by" box, reply-to-me sign-off,
social links and a light footer. Settings (brand, byline, poll URL, read-online
URL, socials, postal address) live in `config/settings.yaml`. The older
dashboard-style template is kept as `templates/email_v1_dashboard.html.j2`.

TIMING: the run starts 06:30 IST, waits until 07:40, then pulls LIVE US futures
(S&P, Nasdaq, Dow), live Asia, Brent, USD/INR and a GIFT Nifty check
(`scripts/fetch_premarket.py`, `prompts/gift.md`), computes the implied Nifty
open (a model fitted every run on ~2 years of history, plus GIFT Nifty adjusted
for futures carry), renders, and sends at 08:00 IST.

ONE OUTPUT: `email.html` is the whole product (no web page), about a 6-minute read and
~45 KB (under Gmail's ~102 KB clip). Flow: contents chips (tap to jump) → hero with bias,
key levels and number of the day → poll → intro → markets at a glance → FII/DII flows
verdict + who-is-long bars → Nifty and Bank Nifty charts + levels maps → 5 things → ONE
feature (article or chain reaction) → all stock triggers → calendar with "+ Calendar"
links → term of the day → 30-second quiz (answer at the bottom) → sign-off with 1-tap
rating and share buttons → approved ad → full disclosures. Chart images are hosted on
GitHub Pages (`--image-base`). Old web templates are in `templates/archive/`.

Visuals are built from HTML tables only (no SVG or CSS grid, which Gmail and
Outlook strip): score flow, chain-reaction flowchart, levels maps for Nifty and
Bank Nifty, FII/DII bars, Key Stocks tables, sector bars, calendar. Only the
two index charts are images.

Builds the daily Stockizen newsletter with no manual work:

| Section in the email | Built by | Source |
|---|---|---|
| 💸 Flows & Options (FII/DII, call wall, put base, PCR, breadth), ⚡ What Drives Today, 🎯 Key Stocks to Watch (biggest figure, positive triggers, negative triggers, themes), ★ Important Notes | Claude research desk with web search (`prompts/key_stocks.md`, same brief as the "Market Snapshot - Daily" scheduled task), price tags by `enrich_news.py` | Filings, exchange data, news from the last 24-48h |
| 🧭 Today's Market View (bias, score, what to watch) | `fetch_market.py` scores it, Claude explains it | Rules on DMAs, RSI, global cues, crude, rupee, VIX |
| 📊 Nifty Snapshot (live in market hours, else last close) + Bank Nifty, Sensex, Midcap 50, VIX | `fetch_market.py` | Yahoo Finance (NSE ~15 min delayed) |
| 📈 Index View: Nifty + Bank Nifty charts, DMAs, RSI, pivots, 52W range, commentary | `fetch_market.py`, `charts.py`, Claude | Yahoo Finance daily data |
| 🏭 Sectors: Moves + News (13 sector indices; each sector's news sits under its row with a 1-month sparkline) | `fetch_market.py`, `enrich_news.py`, Claude tags the sector | Nifty sector indices + RSS |
| 📰 Stocks in the News (price, % move and 1-month chart beside each headline) | Claude tags NSE symbols, `enrich_news.py` fetches prices + charts | Yahoo Finance (NSE) + RSS |
| 🌍 Global Markets: US, Europe, Asia, commodities, currency & bonds, crypto | `fetch_market.py` | Yahoo Finance |
| 🌐 Global / 🛰️ Geopolitics / 🏛️ RBI & SEBI news | `fetch_news.py` collects, Claude picks and explains | RSS: ET, Mint, Business Standard, Google News (trusted publishers only), RBI, SEBI |
| Services + social block, disclaimer, SEBI line, unsubscribe | `config/footer.html` + template | Fixed text |

**Every number in the email comes from code (`data.json`), never from Claude.**
Claude only writes the words (`content.json`), and `compliance.py` blocks the
issue if those words contain stock calls, targets, stop-loss, promises,
em-dashes or invented links. If Claude fails or is blocked, `auto_content.py`
writes a plain version so the email still goes out.

## SEBI compliance
See `COMPLIANCE.md`. All disclosures come from `config/compliance.yaml`; the
gate blocks sending until every `[FILL]` there is completed and the monthly
conflict-of-interest declaration is current.

## Files

```
CLAUDE.md                  writer brief + hard rules Claude follows
prompts/key_stocks.md      research-desk brief (Key Stocks to Watch, flows, options)
config/markets.yaml        every index/commodity/currency shown (edit to add/remove)
config/feeds.yaml          news sources, excluded headline patterns, trusted publishers
config/footer.html         services/social block (paste BSE-approved text here)
config/holidays.json       NSE holidays (fill from NSE's circular each December)
scripts/fetch_market.py    data.json + charts
scripts/charts.py          Stockizen-styled index charts
scripts/fetch_news.py      news.json
scripts/enrich_news.py     price tags for stocks in the news and Key Stocks
scripts/fetch_fno.py       F&O participant positioning from NSE's public participant OI CSV
scripts/flows_verdict.py   rules-based FII/DII flows verdict (cash + F&O)
scripts/auto_content.py    no-AI fallback writer
scripts/compliance.py      hard gate (exit 1 = do not send)
scripts/render.py          email.html, email.txt, preview.html
scripts/is_trading_day.py  weekend/holiday skip
templates/email.html.j2    the email template
.github/workflows/daily.yml  06:30 AM IST Mon-Fri run
issues/YYYY-MM-DD/         archive of every issue
```

## Run it on your computer

```bash
pip install -r requirements.txt
./run_local.sh             # builds today's issue, open issues/<date>/preview.html
```

## Put it on GitHub (automatic daily run)

1. Create a private repo, push this folder.
2. Settings → Pages → deploy from branch `main`, folder `/ (root)`.
   (Chart images are served from here. Private repos need GitHub Pro for Pages;
   otherwise make the repo public - it holds no secrets - or host charts on Cloudflare R2.)
3. Run `claude setup-token` in Claude Code on your laptop (Max account) and add
   the token as secret `CLAUDE_CODE_OAUTH_TOKEN`. Install github.com/apps/claude on the repo.
4. Actions → Stockizen Daily → Run workflow (send = no) to test.
5. Part 2 adds `send.py` + Resend secrets; until then the run builds and archives only.

## Notes
- Live Nifty data: Yahoo's NSE quotes are delayed ~15 minutes and are for
  reference. Before commercial use, confirm display rights for exchange data
  (or switch `markets.yaml` to a licensed vendor feed).
- The market-view score is transparent and printed in the email under
  "How the score is built". It is index-level education, not advice.
