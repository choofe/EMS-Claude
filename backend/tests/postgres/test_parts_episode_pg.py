"""redesign-parts-episode on real PostgreSQL: a linked request holds off the restore of its stop, and the migration."""
import asyncio

import pytest
from alembic import command
from sqlalchemy import select

import app.models as m
from app.core.permissions import Principal
from app.schemas.reports import ReportCreate
from app.services import report_creation
from tests.postgres import helpers as h
from tests.postgres.test_failure_episodes_pg import NOW, _run, file_failure, seed

pytestmark = pytest.mark.asyncio
PREV = "c1e5f7a9d360"  # head before redesign-parts-episode


async def _request(session, user, group_id, equipment_id, type_id, **over):
    uid, uname, fname = user
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({group_id}), must_change_password=False)
    unit = (await session.execute(select(m.Unit).where(m.Unit.name_key == "دانه"))).scalar_one_or_none()
    if unit is None:
        unit = m.Unit(name="دانه", name_key="دانه")
        session.add(unit)
        await session.commit()
    line = {"other_name": "رله", "unit_id": unit.id, "quantity": "1"}
    body = ReportCreate(equipment_id=equipment_id, report_type_id=type_id, event_datetime=NOW(), description="part",
                        part_lines=[line], **over)
    return await report_creation.create_report(session, p, body)


async def test_a_restore_waits_for_a_request_that_is_joining_the_stop(committed_engine, monkeypatch):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep_id = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None))["episode_id"]
    async with maker() as s:
        material = (await h.get_report_type(s, "MATERIAL_REQUEST")).id
    reached, release = asyncio.Event(), asyncio.Event()
    real = report_creation.report_parts.plan_lines

    async def held(session, lines, **kw):  # the request has read the open stop and still holds the equipment
        if not reached.is_set():
            reached.set()
            await release.wait()
        return await real(session, lines, **kw)

    monkeypatch.setattr(report_creation.report_parts, "plan_lines", held)

    async def request():
        async with maker() as s:
            return await _request(s, users[1], gid, eid, material)

    first = asyncio.create_task(request())
    await asyncio.wait_for(reached.wait(), 5)
    restore = asyncio.create_task(file_failure(maker, users[2], gid, eid, tid, "RESTORED", ep_id, 2, 1))
    done, _ = await asyncio.wait({restore}, timeout=0.7)
    release.set()  # before the assert: a failure must not leave the held transaction open
    linked, closed = await asyncio.wait_for(asyncio.gather(first, restore), 10)
    assert not done, "the restore did not wait for the request"
    assert linked["episode_id"] == ep_id and linked["episode_role"] == "REQUEST" and closed["episode_role"] == "RESTORE"


async def test_the_migration_refuses_to_drop_links_and_round_trips(pg_migrated, alembic_cfg, committed_engine):
    mode = "SELECT equipment_mode FROM report_types WHERE kind = 'MATERIAL_REQUEST'"
    await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    assert await _run(pg_migrated, mode) == [("NONE",)]
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    assert await _run(pg_migrated, mode) == [("OPTIONAL",)]

    maker, gid, eid, tid, users = await seed(committed_engine)
    await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None)
    async with maker() as s:
        material = (await h.get_report_type(s, "MATERIAL_REQUEST")).id
        await _request(s, users[0], gid, eid, material)
    try:
        with pytest.raises(RuntimeError, match="linked to stops"):
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        async with maker() as s:
            assert (await s.execute(select(m.Report.episode_role).order_by(m.Report.id))).scalars().all() == ["OPEN", "REQUEST"]
    finally:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
