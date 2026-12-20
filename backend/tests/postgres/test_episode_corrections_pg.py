"""redesign-corrections on real PostgreSQL: the lock order equipment -> episode -> chip items under true concurrency
(held locks, parallel stale forms, a correction racing a restore). The rules themselves are in tests/test_episode_corrections.py."""
import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select

import app.models as m
from app.core.errors import DomainError
from app.schemas.episodes import EpisodeCorrection
from app.schemas.reports import TagIn
from app.services import episode_corrections
from tests.postgres import helpers as h
from tests.postgres.test_failure_episodes_pg import codes, episode_rows, file_failure, seed


async def boss_id(maker) -> int:
    async with maker() as s:
        user = await h.make_user(s, "corr-boss", "MANAGEMENT")
        await s.commit()
        return user.id


async def correct(maker, actor, ep_id, stamp, **fields):
    body = EpisodeCorrection(reason="تصحیح", expected_updated_at=stamp, **fields)
    async with maker() as s:
        try:
            return await episode_corrections.correct_episode(s, actor_id=actor, episode_id=ep_id, body=body)
        except DomainError as e:
            return e


async def stamp_of(maker, ep_id):
    async with maker() as s:
        return (await s.get(m.FailureEpisode, ep_id)).updated_at


async def start_of(maker, ep_id):
    async with maker() as s:
        return (await s.get(m.FailureEpisode, ep_id)).started_at


async def test_parallel_corrections_with_one_stale_form_only_one_wins(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    actor = await boss_id(maker)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 4))["episode_id"]
    stamp, start = await stamp_of(maker, ep), await start_of(maker, ep)
    results = await asyncio.gather(*[correct(maker, actor, ep, stamp, started_at=start - timedelta(minutes=10 * (i + 1))) for i in range(6)])
    assert len([r for r in results if not isinstance(r, DomainError)]) == 1 and codes(results) == ["episode_changed"] * 5
    async with maker() as s:
        rows = (await s.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.correct"))).scalars().all()
    assert len(rows) == 1


async def test_a_correction_waits_for_the_equipment_lock(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    actor = await boss_id(maker)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 4))["episode_id"]
    stamp, start = await stamp_of(maker, ep), await start_of(maker, ep)
    async with maker() as holder:  # a FAILURE report (or an equipment move) in progress holds the equipment row
        await holder.execute(select(m.Equipment).where(m.Equipment.id == eid).with_for_update())
        task = asyncio.create_task(correct(maker, actor, ep, stamp, started_at=start - timedelta(hours=1)))
        await asyncio.sleep(0.6)
        assert not task.done()  # blocked behind the equipment lock, not racing it
        await holder.commit()
    assert not isinstance(await asyncio.wait_for(task, 10), DomainError)


async def test_a_correction_racing_a_restore_is_serialised(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    actor = await boss_id(maker)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 6))["episode_id"]
    stamp, start = await stamp_of(maker, ep), await start_of(maker, ep)
    jobs = [correct(maker, actor, ep, stamp, started_at=start - timedelta(hours=1)),
            file_failure(maker, users[1], gid, eid, tid, "RESTORED", ep, 3, 1)]
    fix, restore = await asyncio.gather(*jobs)
    assert not isinstance(restore, DomainError) and restore["episode_role"] == "RESTORE"  # a correction never blocks the restore
    assert not isinstance(fix, DomainError) or fix.code == "episode_changed"             # restore first -> the form was stale
    (row,) = await episode_rows(maker)
    assert row.ended_at is not None
    async with maker() as s:
        first = (await s.execute(select(m.Report.event_datetime).where(m.Report.episode_id == ep).order_by(m.Report.event_datetime))).scalars().first()
    assert row.started_at <= first  # the episode still covers every attached report


async def test_item_deactivation_in_progress_and_a_correction_that_adds_it(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    actor = await boss_id(maker)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 4))["episode_id"]
    async with maker() as s:
        second = (await s.execute(select(m.FailureType.id).order_by(m.FailureType.id).offset(1).limit(1))).scalar_one()
    stamp = await stamp_of(maker, ep)
    async with maker() as admin:  # deactivation in progress: the item row is locked FOR UPDATE and not yet committed
        item = (await admin.execute(select(m.FailureType).where(m.FailureType.id == second).with_for_update())).scalar_one()
        item.is_active = False
        await admin.flush()
        task = asyncio.create_task(correct(maker, actor, ep, stamp, causes=[TagIn(item_id=second)]))
        await asyncio.sleep(0.6)
        assert not task.done()  # waits on the item's FOR SHARE lock (equipment and episode are ours, the item is not)
        await admin.commit()
    r = await asyncio.wait_for(task, 10)
    assert isinstance(r, DomainError) and r.code == "tag_item_unavailable"
    async with maker() as s:
        assert (await s.execute(select(m.EpisodeTag.failure_type_id).where(m.EpisodeTag.episode_id == ep))).scalar_one() != second
