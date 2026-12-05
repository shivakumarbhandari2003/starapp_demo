"""One place that answers "what is today (IST)?".

Cycle dates (start, end, the rating window) are calendar dates in IST, so every comparison with "today" goes through here.
Tests (and scripts) can pin the day with the environment variable STARAPP_FAKE_TODAY=YYYY-MM-DD, so a test never depends on the real
date (a seeded cycle that ends on 2026-12-31 must not close itself the day the suite happens to run after it)."""
import datetime
import os

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def today_ist() -> datetime.date:
    fake = (os.environ.get("STARAPP_FAKE_TODAY") or "").strip()
    if fake:
        try:
            return datetime.date.fromisoformat(fake[:10])
        except ValueError:
            pass
    return datetime.datetime.now(IST).date()


def today_ist_iso() -> str:
    return today_ist().isoformat()
