"""Business-day helpers: "today" is the calendar date in Africa/Dar_es_Salaam (EAT)."""

import datetime as dt
from zoneinfo import ZoneInfo

from django.utils import timezone

EAT = ZoneInfo("Africa/Dar_es_Salaam")


def today_eat() -> dt.date:
    return timezone.now().astimezone(EAT).date()


def eat_day_bounds(first: dt.date, last: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """UTC-aware [start, end) covering the EAT dates `first` through `last` inclusive."""
    start = dt.datetime.combine(first, dt.time.min, tzinfo=EAT)
    end = dt.datetime.combine(last + dt.timedelta(days=1), dt.time.min, tzinfo=EAT)
    return start, end
