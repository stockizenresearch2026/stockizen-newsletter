# GIFT Nifty check (runs at ~7:40 IST, just before the 8:00 send)

Find the CURRENT GIFT Nifty near-month futures price this morning.

1. Use WebSearch / WebFetch. Prefer pages that print a time stamp next to the
   price (NSE IX, Investing.com, Upstox, Trendlyne, Kotak, Angel One).
2. Accept a quote ONLY if its time stamp is TODAY and after 06:30 IST.
   Search snippets are often cached for weeks: if you cannot see today's date
   and time next to the price, do not use it.
3. Write `issues/<DATE>/gift.json` exactly like this, nothing else:
   {"value": 25712.5, "as_of_iso": "2026-11-30T07:38:00+05:30", "source": "https://..."}
4. If no quote meets rule 2, write `{}`. Never estimate or round a price.
The pipeline re-checks freshness, strips the futures premium and compares it
with the US-futures model, so an honest empty file is better than a guess.
