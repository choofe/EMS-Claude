"""redesign-request-link on real PostgreSQL: the database keeps both ends in one group, a linked request holds off the
restore of its source's stop, and the migration."""
import asyncio

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.services import report_creation
from tests.postgres import helpers as h
from tests.postgres.test_failure_episodes_pg import _run, file_failure, seed
from tests.postgres.test_parts_episode_pg import _request

pytestmark = pytest.mark.asyncio
PREV = "e4a7c2b9d610"  # head before redesign-request-link


async def _source(maker, user, gid, eid, tid):
    """A stop opened with work (without an end the shared helper files a bare notice)."""
    made = await file_failure(maker, user, gid, eid, tid, "STOPPED", None, 4, 3)
    async with maker() as s:
        material = (await h.get_report_type(s, "MATERIAL_REQUEST")).id
    return made, material


async def _linked(maker, user, gid, material, source_id):
    async with maker() as s:
        return await _request(s, user, gid, None, material, source_report_id=source_id)


async def test_the_database_keeps_a_link_inside_one_group(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    source, material = await _source(maker, users[0], gid, eid, tid)
    made = await _linked(maker, users[1], gid, material, source["id"])
    async with maker() as s:
        other = await h.make_group(s, "OTHER")
        await s.commit()
        other_id = other.id
    for sql, params in (("UPDATE reports SET group_id = :g WHERE id = :i", {"g": other_id, "i": made["id"]}),
                        ("UPDATE reports SET source_report_id = id WHERE id = :i", {"i": made["id"]}),
                        ("DELETE FROM reports WHERE id = :i", {"i": source["id"]})):
        async with maker() as s:
            with pytest.raises(IntegrityError):
                if sql.startswith("DELETE"):
                    await s.execute(text("DELETE FROM report_participants WHERE report_id = :i"), params)
                await s.execute(text(sql), params)
                await s.commit()


async def test_a_restore_waits_for_a_request_made_from_the_stop(committed_engine, monkeypatch):
    maker, gid, eid, tid, users = await seed(committed_engine)
    source, material = await _source(maker, users[0], gid, eid, tid)
    reached, release = asyncio.Event(), asyncio.Event()
    real = report_creation.report_parts.plan_lines

    async def held(session, lines, **kw):  # the request has seen the stop open and has not committed
        if not reached.is_set():
            reached.set()
            await release.wait()
        return await real(session, lines, **kw)

    monkeypatch.setattr(report_creation.report_parts, "plan_lines", held)
    first = asyncio.create_task(_linked(maker, users[1], gid, material, source["id"]))
    await asyncio.wait_for(reached.wait(), 5)
    restore = asyncio.create_task(file_failure(maker, users[2], gid, eid, tid, "RESTORED", source["episode_id"], 2, 1))
    done, _ = await asyncio.wait({restore}, timeout=0.7)
    release.set()  # before the assert: a failure must not leave the held transaction open
    linked, _closed = await asyncio.wait_for(asyncio.gather(first, restore), 10)
    assert not done, "the restore did not wait for the request"
    assert linked["episode_id"] == source["episode_id"] and linked["source_report_id"] == source["id"]


async def test_downgrade_refuses_once_a_link_exists(committed_engine, alembic_cfg):
    maker, gid, eid, tid, users = await seed(committed_engine)
    source, material = await _source(maker, users[0], gid, eid, tid)
    await _linked(maker, users[1], gid, material, source["id"])
    with pytest.raises(RuntimeError, match="lose the links"):
        await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    async with maker() as s:
        await s.execute(text("UPDATE reports SET source_report_id = NULL"))
        await s.commit()
    try:
        await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    finally:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
