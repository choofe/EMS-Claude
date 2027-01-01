"""The chosen date range and its Jalali buckets. Days are `Asia/Tehran` calendar days; instants are UTC, [start, end)."""
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import jdatetime

from app.core.errors import DomainError
from app.core.jalali import BUSINESS_TZ

MAX_DAYS = 3660  # about ten years: bounds the number of daily buckets


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Bucket:
    key: str  # Jalali «1405», «1405-10» or «1405-10-11»
    start: datetime
    end: datetime


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=BUSINESS_TZ).astimezone(timezone.utc)


def make_window(date_from: date, date_to: date) -> Window:
    """Both days are inside the range."""
    if date_to < date_from:
        raise DomainError("invalid_date_range", 422)
    if (date_to - date_from).days >= MAX_DAYS:
        raise DomainError("date_range_too_long", 422, max_days=MAX_DAYS)
    return Window(day_start(date_from), day_start(date_to + timedelta(days=1)))


def _key(day: date, period: str) -> str:
    j = jdatetime.date.fromgregorian(date=day)
    return {"year": f"{j.year:04d}", "month": f"{j.year:04d}-{j.month:02d}",
            "day": f"{j.year:04d}-{j.month:02d}-{j.day:02d}"}[period]


def buckets(date_from: date, date_to: date, period: str) -> list[Bucket]:
    """Every Jalali day, month or year touched by the range, cut to the range, empty ones included."""
    out: list[Bucket] = []
    day = date_from
    while day <= date_to:
        key, following = _key(day, period), day_start(day + timedelta(days=1))
        if out and out[-1].key == key:
            out[-1] = Bucket(key, out[-1].start, following)
        else:
            out.append(Bucket(key, day_start(day), following))
        day += timedelta(days=1)
    return out


def bucket_key(moment: datetime, spans: list[Bucket]) -> str:
    """The bucket of an instant that lies inside the range the buckets cover."""
    return spans[bisect_right(spans, moment, key=lambda b: b.start) - 1].key
