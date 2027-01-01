"""Hand-computed data for activities and work hours, used on SQLite and PostgreSQL.

Range 2026-11-22..12-01. Minutes per participant:
  ELV   failure   11-23  ali 60, reza 30   (session)
        failure   11-24  ali 45            (session)
        failure   11-24  -                 (stop notice: a report, not a session)
        monitoring 11-25 reza 20
        old type  11-26  exp 15
        topic     11-26  -
        request   11-27  ELV-1, 2 lines    request 11-28  ELV-2, 1 line    request 11-28  ELV-2, 1 line
        request   11-29  no equipment, 1 line
  DOOR  failure   11-27  ali 100           (session; ali is a helper, not a member)
        monitoring 12-01 23:30 dan 10 min  (Tehran day 12-01)
        request   11-30  DOOR-1, 5 lines
  never counted: a deleted ELV failure (ali 500), an ELV monitoring on 12-02 00:10 Tehran (ali 7)
"""
from datetime import date, datetime, timezone
from types import SimpleNamespace

from sqlalchemy import select

import app.models as m
from app.core.jalali import BUSINESS_TZ
from app.models.failure_episode import FailureEpisode
from tests import factories as f

FROM, TO = date(2026, 11, 22), date(2026, 12, 1)


def at(month, day, hour=9, minute=0):
    return datetime(2026, month, day, hour, minute, tzinfo=BUSINESS_TZ).astimezone(timezone.utc)


async def seed(db, *, elv, door, e1, d1, ali, reza, exp, dan):
    kinds = {code: await f.system_type(db, code) for code in ("FAILURE", "MONITORING", "TOPIC", "MATERIAL_REQUEST")}
    kinds["OLD"] = await f.report_type(db)
    e2 = await f.equipment(db, "ELV-2", elv)
    unit = (await db.execute(select(m.Unit).where(m.Unit.name_key == "عدد"))).scalar_one_or_none()
    if unit is None:  # the PostgreSQL migration seeds it
        unit = m.Unit(name="عدد", name_key="عدد")
        db.add(unit)
        await db.flush()
    stops = {}
    for equipment in (e1, d1):
        stops[equipment.id] = FailureEpisode(equipment_id=equipment.id, group_id=equipment.group_id,
                                             started_at=at(11, 22))
        db.add(stops[equipment.id])
    await db.flush()
    number = 0

    async def report(kind, when, group, equipment=None, people=(), creator=None, role=None, lines=0, active=True):
        nonlocal number
        number += 1
        r = m.Report(report_number=f"05-ACT-{number:03d}", group_id=group.id, report_type_id=kinds[kind].id,
                     equipment_id=None if equipment is None else equipment.id, is_general=equipment is None,
                     event_datetime=when, report_jalali_year=1405, created_by=(creator or ali).id, description="x",
                     episode_id=None if role is None else stops[equipment.id].id, episode_role=role,
                     ended_at=at(12, 2, 10) if role else None, is_active=active)
        db.add(r)
        await db.flush()
        for person, minutes in people:
            db.add(m.ReportParticipant(report_id=r.id, user_id=person.id, minutes=minutes))
        for i in range(lines):
            db.add(m.ReportPart(report_id=r.id, position=i + 1, other_name=f"قطعه {i}", unit_id=unit.id, quantity=1))
        await db.flush()

    await report("FAILURE", at(11, 23), elv, e1, [(ali, 60), (reza, 30)], role="SESSION")
    await report("FAILURE", at(11, 24), elv, e1, [(ali, 45)], role="SESSION", creator=reza)
    await report("FAILURE", at(11, 24), elv, e1, role="OPEN")
    await report("MONITORING", at(11, 25), elv, e1, [(reza, 20)], creator=reza)
    await report("OLD", at(11, 26), elv, e1, [(exp, 15)], creator=exp)
    await report("TOPIC", at(11, 26), elv, e1, creator=exp, lines=3)  # old stored lines: not a request
    await report("MATERIAL_REQUEST", at(11, 27), elv, e1, lines=2)
    await report("MATERIAL_REQUEST", at(11, 28), elv, e2, lines=1)
    await report("MATERIAL_REQUEST", at(11, 28), elv, e2, lines=1)
    await report("MATERIAL_REQUEST", at(11, 29), elv, lines=1)
    await report("FAILURE", at(11, 27), door, d1, [(ali, 100)], creator=dan, role="SESSION")
    await report("MONITORING", at(12, 1, 23, 30), door, d1, [(dan, 10)], creator=dan)
    await report("MATERIAL_REQUEST", at(11, 30), door, d1, lines=5, creator=dan)
    await report("FAILURE", at(11, 23), elv, e1, [(ali, 500)], role="SESSION", active=False)
    await report("MONITORING", at(12, 2, 0, 10), elv, e1, [(ali, 7)])
    await db.commit()
    return SimpleNamespace(e2=e2)
