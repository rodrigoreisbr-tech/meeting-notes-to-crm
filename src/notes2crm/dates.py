"""Resolve a relative date phrase against the meeting date, in code.

The model copies the phrase ("next Tuesday", "in two weeks"); this module turns it into a date. Date
arithmetic is the classic place where language models are confidently wrong, and it is trivial in code.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "a": 1}


def resolve(phrase: str | None, meeting: date) -> date | None:
    if not phrase:
        return None
    p = phrase.lower().strip()
    if "tomorrow" in p:
        return meeting + timedelta(days=1)
    if re.search(r"end of (the )?month", p):
        return meeting.replace(day=calendar.monthrange(meeting.year, meeting.month)[1])
    m = re.search(r"next (monday|tuesday|wednesday|thursday|friday)", p)
    if m:
        target = WEEKDAYS.index(m.group(1))
        return meeting + timedelta(days=(target - meeting.weekday()) % 7 or 7)
    m = re.search(r"in (\d+|one|two|three|four|a) (day|week)s?", p)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else NUMBERS[m.group(1)]
        return meeting + timedelta(days=n * (7 if m.group(2) == "week" else 1))
    m = re.search(r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.? (\d{1,2})\b", p)
    if m:
        d = date(meeting.year, MONTHS[m.group(1)], int(m.group(2)))
        return d if d >= meeting else date(meeting.year + 1, d.month, d.day)
    return None
