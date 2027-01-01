"""kpi-cause-edit on real PostgreSQL: parallel changes from one stale view, and a change racing a restore that changes
the causes too. The rules themselves are in tests/test_episode_causes.py."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

import app.models as m
from app.core.errors import DomainError
from app.core.permissions import Principal
from app.schemas.episodes import CausesChange
from app.schemas.reports import ParticipantIn, ReportCreate, TagIn
from app.services import episode_causes, equipment_admin, report_creation
from tests.postgres import helpers as h
from tests.postgres.test_episode_corrections_pg import boss_id, correct, stamp_of, start_of
from tests.postgres.test_failure_episodes_pg import codes, episode_rows, file_failure, seed

pytestmark = pytest.mark.asyncio


async def change(maker, user, gid, ep, new, seen):
    uid, uname, fname = user
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({gid}), must_change_password=False)
    body = CausesChange(causes=[TagIn(other_text=new)], expected_causes=seen)
    async with maker() as s:
        try:
            return await episode_causes.change_causes(s, p, ep, body)
        except DomainError as e:
            return e


async def test_parallel_changes_from_one_view_only_one_wins(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None))["episode_id"]
    async with maker() as s:
        seen = [TagIn(item_id=(await s.execute(select(m.EpisodeTag.failure_type_id))).scalar_one())]
    results = await asyncio.gather(*[change(maker, users[i % 4], gid, ep, f"c{i}", seen) for i in range(6)])
    assert codes(results) == ["failure_causes_changed"] * 5
    async with maker() as s:
        assert len((await s.execute(select(m.EpisodeTag))).scalars().all()) == 1
        audits = (await s.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.causes"))).scalars().all()
    assert len(audits) == 1


async def lock_waiters(maker, n):
    """Returns once `n` backends wait on a lock, so the tasks are queued behind the holder in the order they started."""
    async with maker() as s:
        for _ in range(200):
            q = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")
            if (await s.execute(q)).scalar_one() >= n:
                return
            await s.rollback()  # a new statistics snapshot
            await asyncio.sleep(0.05)
    raise AssertionError(f"expected {n} waiting backends")


async def queued(maker, eid, *jobs):
    """Holds the equipment row, starts the jobs one by one, releases: they then run in that order."""
    async with maker() as holder:
        await holder.execute(select(m.Equipment).where(m.Equipment.id == eid).with_for_update())
        tasks = []
        for n, job in enumerate(jobs, start=1):
            tasks.append(asyncio.create_task(job))
            await lock_waiters(maker, n)
        await holder.commit()
    return await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 15)


async def stopped(engine):
    maker, gid, eid, tid, users = await seed(engine)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 6))["episode_id"]
    async with maker() as s:
        seen = [TagIn(item_id=(await s.execute(select(m.EpisodeTag.failure_type_id))).scalar_one())]
    return maker, gid, eid, tid, users, ep, seen


async def restore_changing(maker, user, gid, eid, tid, ep, seen):
    uid, uname, fname = user
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({gid}), must_change_password=False)
    async with maker() as s:
        action = (await s.execute(select(m.RestoreAction.id).order_by(m.RestoreAction.id).limit(1))).scalar_one()
        body = ReportCreate(equipment_id=eid, report_type_id=tid, event_datetime=datetime.now(timezone.utc) - timedelta(hours=3),
                            ended_at=datetime.now(timezone.utc) - timedelta(hours=1), description="restore",
                            participants=[ParticipantIn(user_id=uid, minutes=30)], failure_outcome="RESTORED",
                            expected_episode_id=ep, restore_actions=[TagIn(item_id=action)],
                            failure_causes=[TagIn(other_text="by restore")], expected_failure_causes=seen)
        try:
            return await report_creation.create_report(s, p, body)
        except DomainError as e:
            return e


async def state_of(maker):
    async with maker() as s:
        causes = (await s.execute(select(m.EpisodeTag.other_text).where(m.EpisodeTag.kind == "CAUSE"))).scalars().all()
        reports = (await s.execute(select(func.count()).select_from(m.Report))).scalar_one()
    (episode,) = await episode_rows(maker)
    return causes, reports, episode


async def test_edit_before_restore_makes_the_restore_stale(committed_engine):
    maker, gid, eid, tid, users, ep, seen = await stopped(committed_engine)
    edit, restore = await queued(maker, eid, change(maker, users[1], gid, ep, "by edit", seen),
                                 restore_changing(maker, users[2], gid, eid, tid, ep, seen))
    assert isinstance(edit, dict) and restore.code == "failure_causes_changed"
    causes, reports, episode = await state_of(maker)
    assert causes == ["by edit"] and reports == 1 and episode.ended_at is None


async def test_restore_before_edit_closes_the_stop_to_a_technician(committed_engine):
    maker, gid, eid, tid, users, ep, seen = await stopped(committed_engine)
    restore, edit = await queued(maker, eid, restore_changing(maker, users[2], gid, eid, tid, ep, seen),
                                 change(maker, users[1], gid, ep, "by edit", seen))
    assert restore["episode_role"] == "RESTORE" and edit.code == "forbidden"
    causes, reports, episode = await state_of(maker)
    assert causes == ["by restore"] and reports == 2 and episode.ended_at is not None


@pytest.mark.parametrize("writer", ["edit", "restore"])
async def test_a_move_that_goes_first_stops_the_old_group(committed_engine, writer):
    maker, gid, eid, tid, users, ep, seen = await stopped(committed_engine)
    actor = await boss_id(maker)
    async with maker() as s:
        other = (await h.make_group(s, "OTH", "Other")).id
        await s.commit()

    async def move():
        async with maker() as s:
            return await equipment_admin.move_equipment(s, actor_id=actor, equipment_id=eid, group_id=other)

    job = (change(maker, users[1], gid, ep, "late", seen) if writer == "edit"
           else restore_changing(maker, users[1], gid, eid, tid, ep, seen))
    moved, late = await queued(maker, eid, move(), job)
    assert isinstance(moved, dict) and isinstance(late, DomainError), late
    causes, reports, episode = await state_of(maker)
    assert causes == [None] and reports == 1 and episode.ended_at is None  # [None]: still the list item


async def test_an_edit_before_a_move_is_kept(committed_engine):
    maker, gid, eid, tid, users, ep, seen = await stopped(committed_engine)
    actor = await boss_id(maker)
    async with maker() as s:
        other = (await h.make_group(s, "OTH", "Other")).id
        await s.commit()

    async def move():
        async with maker() as s:
            return await equipment_admin.move_equipment(s, actor_id=actor, equipment_id=eid, group_id=other)

    edit, moved = await queued(maker, eid, change(maker, users[1], gid, ep, "in time", seen), move())
    assert isinstance(edit, dict) and isinstance(moved, dict)
    assert (await state_of(maker))[0] == ["in time"]


@pytest.mark.parametrize("first", ["edit", "correction"])
@pytest.mark.parametrize("corrects", ["times", "causes"])
async def test_edit_against_a_correction(committed_engine, first, corrects):
    maker, gid, eid, _, users, ep, seen = await stopped(committed_engine)
    actor = await boss_id(maker)
    stamp, start = await stamp_of(maker, ep), await start_of(maker, ep)
    changes = {"started_at": start - timedelta(hours=1)} if corrects == "times" else {"causes": [TagIn(other_text="by fix")]}
    jobs = {"edit": change(maker, users[1], gid, ep, "by edit", seen), "correction": correct(maker, actor, ep, stamp, **changes)}
    second = next(k for k in jobs if k != first)
    results = dict(zip((first, second), await queued(maker, eid, jobs[first], jobs[second])))
    causes = (await state_of(maker))[0]
    if first == "edit":  # the correction form is older than the edit
        assert isinstance(results["edit"], dict) and results["correction"].code == "episode_changed" and causes == ["by edit"]
    elif corrects == "times":  # the causes the technician saw are still there
        assert not isinstance(results["correction"], DomainError) and isinstance(results["edit"], dict) and causes == ["by edit"]
    else:
        assert results["edit"].code == "failure_causes_changed" and causes == ["by fix"]
