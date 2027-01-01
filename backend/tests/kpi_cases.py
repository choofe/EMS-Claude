"""One small hand-computed data set for the failure statistics, used on SQLite and PostgreSQL.

Range 2026-11-22..12-01 (1..10 Azar 1405), operating day 08:00-24:00 = 960 min, Tehran time:
  A ELV-1  11-23 10:00 -> 14:00            240 min, 1 session
  B ELV-1  11-24 22:00 -> 11-25 11:00      300 min (night), 2 sessions
  C ELV-2  11-21 20:00 -> 11-22 09:00      300 min whole, 60 inside the range, 1 session
  D ELV-2  11-30 18:00 -> open             1320 min up to the end of 12-01
  E DOOR-1 11-26 08:00 -> 10:00            120 min, 1 session
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import app.models as m
from app.core.jalali import BUSINESS_TZ
from app.models.failure_episode import FailureEpisode
from tests import factories as f

FROM, TO = date(2026, 11, 22), date(2026, 12, 1)
NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def at(month, day, hour=0, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=BUSINESS_TZ).astimezone(timezone.utc)


async def report(db, data, stop, role="SESSION", *, people=True, end=True, active=True):
    data.number += 1
    r = m.Report(report_number=f"05-KPI-{data.number:03d}", equipment_id=stop.equipment_id, group_id=stop.group_id,
                 report_type_id=data.kind.id, event_datetime=stop.started_at, episode_id=stop.id, episode_role=role,
                 ended_at=stop.ended_at or at(12, 1, 9) if end else None, report_jalali_year=1405,
                 created_by=data.author, description="x", is_active=active)
    db.add(r)
    await db.flush()
    if people:
        db.add(m.ReportParticipant(report_id=r.id, user_id=data.author, minutes=1))
        await db.flush()
    return r


async def stop(db, equipment, start, end=None, cause=None, other=None):
    ep = FailureEpisode(equipment_id=equipment.id, group_id=equipment.group_id, started_at=start, ended_at=end)
    db.add(ep)
    await db.flush()
    if cause is not None or other is not None:
        db.add(m.EpisodeTag(episode_id=ep.id, kind="CAUSE", position=1, other_text=other,
                            failure_type_id=None if cause is None else cause.id))
        await db.flush()
    return ep


async def seed(db, *, elv, door, e1, d1, author):
    data = SimpleNamespace(number=0, author=author, kind=await f.system_type(db, "FAILURE"))
    data.e2 = await f.equipment(db, "ELV-2", elv)
    data.cause = await f.failure_type(db, "علت آزمون")
    data.a = await stop(db, e1, at(11, 23, 10), at(11, 23, 14), cause=data.cause)
    data.b = await stop(db, e1, at(11, 24, 22), at(11, 25, 11), cause=data.cause)
    data.c = await stop(db, data.e2, at(11, 21, 20), at(11, 22, 9))
    data.d = await stop(db, data.e2, at(11, 30, 18), other="متن آزاد")
    data.e = await stop(db, d1, at(11, 26, 8), at(11, 26, 10))
    # a second (not main) cause: never counted
    db.add(m.EpisodeTag(episode_id=data.a.id, kind="CAUSE", position=2, other_text="علت فرعی"))
    await report(db, data, data.a, "INSTANT")
    await report(db, data, data.b, "OPEN")
    await report(db, data, data.b, "RESTORE")
    # none of these is a work session: a request, a deleted report, no participant, no end
    await report(db, data, data.b, "REQUEST")
    await report(db, data, data.b, active=False)
    await report(db, data, data.b, people=False)
    await report(db, data, data.b, "OPEN", end=False)
    await report(db, data, data.c, "RESTORE")
    await report(db, data, data.e, "INSTANT")
    await db.commit()
    return data
