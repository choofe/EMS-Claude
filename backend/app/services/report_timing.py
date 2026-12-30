"""The time rules of a new report (redesign Ra), kept out of `report_creation` so that file does not grow.

* `ended_at` (end of THIS report's work session, not of a failure) must be after the start and not in the future;
* when both ends are present, nobody's labor minutes may exceed the session length (a hard 422 that carries the session
  length and the offending people, so the form can say exactly what to fix);
* `time_unknown` (a date-only report) exists for the built-in MONITORING kind only: the stored start is 08:00 of that
  date in Asia/Tehran, there is no end, and screens must not show the placeholder time as real.
"""
from datetime import datetime, time, timedelta, timezone

from app.core.errors import DomainError
from app.core.jalali import BUSINESS_TZ, to_business_time
from app.models.report_type import ReportType

DATE_ONLY_HOUR = 8


def resolve_timing(rtype: ReportType, *, event: datetime, ended_at: datetime | None, time_unknown: bool,
                   minutes_by_user: list[tuple[int, int]], now: datetime,
                   future_limit: datetime) -> tuple[datetime, datetime | None, bool]:
    """Returns (event_utc, ended_utc, time_unknown) ready to store, or raises `DomainError`."""
    if time_unknown:
        if rtype.kind != "MONITORING":
            raise DomainError("time_unknown_not_allowed", 422)
        if ended_at is not None:
            raise DomainError("time_unknown_with_end", 422)
        try:
            day = to_business_time(event).date()
        except OverflowError:  # beyond the last representable business date: certainly in the future
            raise DomainError("event_in_future", 422) from None
        if day > to_business_time(now).date():
            raise DomainError("event_in_future", 422)
        placeholder = datetime.combine(day, time(DATE_ONLY_HOUR, 0), tzinfo=BUSINESS_TZ)
        return placeholder.astimezone(timezone.utc), None, True
    if ended_at is None:
        return event, None, False
    ended = ended_at.astimezone(timezone.utc)
    if ended <= event:
        raise DomainError("end_before_start", 422)
    if ended > future_limit:
        raise DomainError("end_in_future", 422)
    session_minutes = int((ended - event) // timedelta(minutes=1))
    too_long = sorted(uid for uid, minutes in minutes_by_user if minutes > session_minutes)
    if too_long:
        raise DomainError("participant_minutes_exceed_session", 422, session_minutes=session_minutes, user_ids=too_long)
    return event, ended, False
