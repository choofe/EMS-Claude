"""redesign-request-atomic on real PostgreSQL: both reports or neither (numbers included), the SQL day of a request
agrees with the Python one, and a restore waits for a topic filed with a request on the running stop."""
import asyncio
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

import app.models as m
from app.core.errors import DomainError
from app.core.permissions import Principal
from app.schemas.reports import ReportCreate
from app.services import report_creation, report_views
from app.services.report_time import _sql_day_mark, day_mark
from tests.postgres import helpers as h
from tests.postgres.test_failure_episodes_pg import NOW, file_failure, seed
from tests.postgres.test_parts_episode_pg import _request

pytestmark = pytest.mark.asyncio


def _principal(user, gid):
    uid, uname, fname = user
    return Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                     group_ids=frozenset({gid}), must_change_password=False)


async def _topic(maker, user, gid, eid, unit_id=None):
    """A topic with an attached request; `unit_id` overrides the request's unit to make it fail."""
    async with maker() as s:
        tid = (await h.get_report_type(s, "TOPIC")).id
        unit = (await s.execute(select(m.Unit.id).limit(1))).scalar_one_or_none()
        if unit is None:
            made = m.Unit(name="دانه", name_key="دانه")
            s.add(made)
            await s.commit()
            unit = made.id
        body = ReportCreate(equipment_id=eid, report_type_id=tid, event_datetime=NOW(), description="topic",
                            attached_request={"description": "need", "part_lines": [
                                {"other_name": "رله", "unit_id": unit_id or unit, "quantity": "1"}]})
        return await report_creation.create_report(s, _principal(user, gid), body)


async def test_a_refused_request_takes_no_number_and_leaves_nothing(committed_engine):
    maker, gid, eid, _, users = await seed(committed_engine)
    with pytest.raises(DomainError, match="unit_not_found"):
        await _topic(maker, users[0], gid, eid, unit_id=999999)
    async with maker() as s:
        assert (await s.execute(select(func.count()).select_from(m.Report))).scalar_one() == 0
    made = await _topic(maker, users[0], gid, eid)
    assert made["report_number"].endswith("-001") and made["attached_request"]["report_number"].endswith("-002")


async def test_a_restore_waits_for_a_topic_and_its_request(committed_engine, monkeypatch):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep_id = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None))["episode_id"]
    reached, release = asyncio.Event(), asyncio.Event()
    real = report_creation.report_parts.plan_lines

    async def held(session, *batches, **kw):
        if len(batches) == 2:
            reached.set()
            await release.wait()
        return await real(session, *batches, **kw)

    monkeypatch.setattr(report_creation.report_parts, "plan_lines", held)
    first = asyncio.create_task(_topic(maker, users[1], gid, eid))
    await asyncio.wait_for(reached.wait(), 5)
    restore = asyncio.create_task(file_failure(maker, users[2], gid, eid, tid, "RESTORED", ep_id, 2, 1))
    done, _ = await asyncio.wait({restore}, timeout=0.7)
    release.set()
    made, _closed = await asyncio.wait_for(asyncio.gather(first, restore), 10)
    assert not done, "the restore did not wait"
    async with maker() as s:
        assert (await s.get(m.Report, made["attached_request"]["id"])).episode_id == ep_id


async def test_the_database_day_of_a_request_is_the_python_one(committed_engine):
    maker, gid, eid, _, users = await seed(committed_engine)
    async with maker() as s:
        material = (await h.get_report_type(s, "MATERIAL_REQUEST")).id
        made = await _request(s, users[0], gid, eid, material)
    # 20:30 UTC is midnight in Tehran
    for stored in (datetime(2026, 5, 3, 20, 29, 59, tzinfo=timezone.utc), datetime(2026, 5, 3, 20, 30, tzinfo=timezone.utc),
                   datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)):
        async with maker() as s:
            row = await s.get(m.Report, made["id"])
            row.event_datetime = stored
            await s.commit()
            assert (await s.execute(select(_sql_day_mark(m.Report.event_datetime)))).scalar_one() == day_mark(stored)
        async with maker() as s:  # a colleague's list: filtered and paged by that day only
            seen = await report_views.list_reports(s, _principal(users[1], gid), date_from=day_mark(stored),
                                                   date_to=day_mark(stored))
            assert [x["id"] for x in seen["items"]] == [made["id"]]
            assert seen["items"][0]["event_datetime"] == day_mark(stored)
