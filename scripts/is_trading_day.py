"""Exit 0 if today (IST) is an NSE trading day, 1 if weekend/holiday.
Update config/holidays.json every December from NSE's holiday circular."""
import json, pathlib, sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
cal = json.loads((ROOT / "config" / "holidays.json").read_text())
holidays = set(cal.get(str(today.year), []))
if not holidays:
    print(f"::warning::No NSE holiday list for {today.year} in config/holidays.json - the email could go out on a market holiday")
if today.weekday() >= 5 or today.isoformat() in holidays:
    print(f"{today} is not a trading day - skipping")
    sys.exit(1)
print(f"{today} is a trading day")
