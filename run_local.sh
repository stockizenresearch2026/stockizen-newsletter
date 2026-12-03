#!/usr/bin/env bash
# Build an issue on your own computer: ./run_local.sh 2026-11-30
set -e
D="${1:-$(TZ=Asia/Kolkata date +%F)}"
python scripts/fetch_market.py --date "$D"
python scripts/fetch_news.py   --date "$D"
python scripts/fetch_fno.py    --date "$D"
python scripts/flows_verdict.py --date "$D"
[ -f "issues/$D/content.json" ] || python scripts/auto_content.py --date "$D"
python scripts/enrich_news.py  --date "$D"
python scripts/compliance.py   --date "$D"
python scripts/render.py       --date "$D"
echo "Open issues/$D/preview.html"
