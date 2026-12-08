"""Business-day helpers: "today" is the calendar date in Africa/Dar_es_Salaam (EAT)."""

import datetime as dt
from zoneinfo import ZoneInfo

from django.utils import timezone

EAT = ZoneInfo("Africa/Dar_es_Salaam")


def today_eat() -> dt.date:
    return timezone.now().astimezone(EAT).date()
