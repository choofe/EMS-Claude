"""MONITORING never records work inside a stop (Supervisor, 2026-12-30).

A timed report that overlaps a stop, open or closed, is refused. A date-only report on or after the start day of a
still OPEN stop needs the author's explicit confirmation. Only stops of the report's group count, so an equipment move
reveals nothing. The caller holds the equipment row lock, which a failure report takes exclusively.
"""
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.jalali import to_business_time
from app.models.failure_episode import FailureEpisode as E


async def check(db: AsyncSession, *, equipment_id: int, group_id: int, event: datetime, ended: datetime | None,
                date_only: bool, confirmed: bool) -> None:
    stops = select(E).where(E.equipment_id == equipment_id, E.group_id == group_id)
    if date_only:
        stop = (await db.execute(stops.where(E.ended_at.is_(None)))).scalar_one_or_none()
        if stop is None or confirmed:
            return
        start = stop.started_at
        if start.tzinfo is None:  # SQLite returns naive UTC
            start = start.replace(tzinfo=event.tzinfo)
        if to_business_time(event).date() >= to_business_time(start).date():
            raise DomainError("monitoring_confirm_stopped", 409)
        return
    begins_before_end = E.started_at < ended if ended is not None else E.started_at <= event
    stops = stops.where(begins_before_end, or_(E.ended_at.is_(None), E.ended_at > event)).limit(1)
    if (await db.execute(stops)).scalar_one_or_none() is not None:
        raise DomainError("monitoring_in_stop", 409)
