"""Timezone helpers.

Days are counted in US Eastern time, the market's own: in UTC, "today" would
already be tomorrow on a US evening, and a day's change would compare a
snapshot that isn't written yet. The UI counts them the same way.

All new code that asks "what day is it for the user" should call
`today_local()` instead of `date.today()`.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

APP_TZ = ZoneInfo("America/New_York")


def today_local() -> date:
    """Return today's date in America/New_York (observing DST)."""
    return datetime.now(APP_TZ).date()


def now_local() -> datetime:
    return datetime.now(APP_TZ)
