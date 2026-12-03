"""Sleep until a given IST clock time today (returns at once if already past).
Usage: python scripts/wait_until.py 07:40"""
import sys
import time
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
h, m = map(int, sys.argv[1].split(":"))
now = datetime.now(IST)
target = now.replace(hour=h, minute=m, second=0, microsecond=0)
wait = (target - now).total_seconds()
if wait > 0:
    print(f"Waiting {wait/60:.1f} min until {sys.argv[1]} IST")
    time.sleep(wait)
else:
    print(f"Already past {sys.argv[1]} IST ({now:%H:%M}), continuing")
