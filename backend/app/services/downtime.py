"""Downtime of a failure episode, measured on OPERATING HOURS only (redesign-downtime).

Rule (Supervisor, 2026-12-17/18): only the part of an episode inside the operating day counts, on every calendar day,
in `Asia/Tehran`; the day's start and end are settings (default 08:00-23:00), never constants of the code. Example:
stopped 11:00 today, restored 15:00 tomorrow = 12 h (11:00-23:00) + 7 h (08:00-15:00) = 19 h.

The function is PURE: no database, no clock. An episode that is still open is measured by the caller passing `now` as
its end, so the stopped-equipment list and the statistics can decide on their own whether and how to show an open
episode ("until now", labelled). `clip_from`/`clip_to` cut the measured span to a statistics window, so an episode that
began before the window only contributes its inside part. All arguments are timezone-aware or naive-UTC datetimes
(the database stores UTC). Nothing here writes or locks anything.
"""
from datetime import datetime, time, timedelta, timezone

from app.core.jalali import BUSINESS_TZ, to_business_time
from app.services.runtime_settings import DEFAULT_OPERATING_HOURS, OperatingHours

_MINUTE = timedelta(minutes=1)


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _day_window(day, hours: OperatingHours) -> tuple[datetime, datetime]:
    """The operating window of one Tehran calendar day, as UTC instants (end 1440 = next midnight)."""
    midnight = datetime.combine(day, time(0, 0), tzinfo=BUSINESS_TZ)
    start = midnight + timedelta(minutes=hours.start_minute)
    end = midnight + timedelta(minutes=hours.end_minute)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def downtime_minutes(started_at: datetime, ended_at: datetime, hours: OperatingHours = DEFAULT_OPERATING_HOURS, *,
                     clip_from: datetime | None = None, clip_to: datetime | None = None) -> int:
    """Whole minutes of [started_at, ended_at) inside the operating hours (and inside the clip window when given).
    An empty or reversed span is 0, never negative."""
    start, end = _utc(started_at), _utc(ended_at)
    if clip_from is not None:
        start = max(start, _utc(clip_from))
    if clip_to is not None:
        end = min(end, _utc(clip_to))
    if end <= start:
        return 0
    total = timedelta(0)
    day = to_business_time(start).date()
    last_day = to_business_time(end).date()
    while day <= last_day:
        w_start, w_end = _day_window(day, hours)
        lo, hi = max(start, w_start), min(end, w_end)
        if hi > lo:
            total += hi - lo
        day += timedelta(days=1)
    return int(total // _MINUTE)


def episode_downtime_minutes(started_at: datetime, ended_at: datetime | None, now: datetime,
                             hours: OperatingHours = DEFAULT_OPERATING_HOURS, *,
                             clip_from: datetime | None = None, clip_to: datetime | None = None) -> int:
    """Closed episode: its real end. Open episode (`ended_at` None): measured up to `now` (injected by the caller)."""
    return downtime_minutes(started_at, ended_at if ended_at is not None else now, hours,
                            clip_from=clip_from, clip_to=clip_to)


def is_below_advisory(started_at: datetime, ended_at: datetime, advisory_minutes: int) -> bool:
    """True when a CLOSED episode lasted (wall-clock, not operating hours) less than the advisory threshold: the form
    then suggests a Monitoring report. Advisory only; 0 disables it."""
    if advisory_minutes <= 0:
        return False
    return (_utc(ended_at) - _utc(started_at)) < timedelta(minutes=advisory_minutes)
