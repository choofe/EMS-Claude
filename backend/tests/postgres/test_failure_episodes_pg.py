"""Redesign Rb on real PostgreSQL: the one-open-episode rule under true concurrency (separate committed transactions),
the partial unique index itself, and the migration."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from sqlalchemy import func, pool, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models as m
from app.core.errors import DomainError
from app.core.permissions import Principal
from app.schemas.reports import ParticipantIn, ReportCreate, TagIn
from app.services import report_creation
from tests.postgres import helpers as h

NOW = lambda: datetime.now(timezone.utc)  # noqa: E731
PREV = "e7c3a9d5b184"  # head before Rb


async def seed(engine, n_users=4):
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        group = await h.make_group(s, "EPI", "Episodes")
        equip = await h.make_equipment(s, group, "EPI-1")
        ftype = await h.get_report_type(s, "FAILURE")
        users = [await h.make_user(s, f"e{i}", "USER") for i in range(n_users)]
        for u in users:
            s.add(m.UserGroup(user_id=u.id, group_id=group.id))
        await s.commit()
        return maker, group.id, equip.id, ftype.id, [(u.id, u.username, u.full_name) for u in users]


async def file_failure(maker, user, group_id, equip_id, type_id, outcome, expected, start_h=4.0, end_h=None, key=None):
    uid, uname, fname = user
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({group_id}), must_change_password=False)
    notice = outcome == "STOPPED" and expected is None and end_h is None  # only announcing the stop: no end, no labor
    body = ReportCreate(equipment_id=equip_id, report_type_id=type_id, event_datetime=NOW() - timedelta(hours=start_h),
                        ended_at=None if end_h is None else NOW() - timedelta(hours=end_h), description="concurrent",
                        participants=[] if notice else [ParticipantIn(user_id=uid, minutes=30)], stop_notice_only=notice,
                        failure_outcome=outcome, expected_episode_id=expected, client_request_id=key)
    async with maker() as s:
        try:  # chips follow the role (the migration's demo items are the first rows of each list)
            if expected is None:
                body.failure_causes = [TagIn(item_id=(await s.execute(select(m.FailureType.id).order_by(m.FailureType.id).limit(1))).scalar_one())]
            if outcome == "RESTORED":
                body.restore_actions = [TagIn(item_id=(await s.execute(select(m.RestoreAction.id).order_by(m.RestoreAction.id).limit(1))).scalar_one())]
            return await report_creation.create_report(s, p, body)
        except DomainError as e:
            return e


def codes(results):
    return sorted(r.code for r in results if isinstance(r, DomainError))


async def episode_rows(maker):
    async with maker() as s:
        return (await s.execute(select(m.FailureEpisode).order_by(m.FailureEpisode.id))).scalars().all()


async def test_concurrent_stops_open_exactly_one_episode(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    results = await asyncio.gather(*[file_failure(maker, users[i % 4], gid, eid, tid, "STOPPED", None) for i in range(12)])
    ok = [r for r in results if not isinstance(r, DomainError)]
    assert len(ok) == 1 and ok[0]["episode_role"] == "OPEN" and codes(results) == ["failure_state_changed"] * 11
    eps = await episode_rows(maker)
    assert len(eps) == 1 and eps[0].ended_at is None
    async with maker() as s:
        assert (await s.execute(select(func.count()).select_from(m.Report))).scalar_one() == 1  # losers wrote nothing


async def test_concurrent_restores_close_the_episode_once(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    first = await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None)
    ep_id = first["episode_id"]
    results = await asyncio.gather(*[file_failure(maker, users[i % 4], gid, eid, tid, "RESTORED", ep_id, 2, 1) for i in range(8)])
    ok = [r for r in results if not isinstance(r, DomainError)]
    assert len(ok) == 1 and ok[0]["episode_role"] == "RESTORE" and codes(results) == ["failure_state_changed"] * 7
    (ep,) = await episode_rows(maker)
    assert ep.ended_at is not None


async def test_sessions_racing_a_restore_never_land_after_it(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep_id = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None))["episode_id"]
    jobs = [file_failure(maker, users[i % 4], gid, eid, tid, "STOPPED", ep_id, 3, 2.5) for i in range(5)]
    jobs.append(file_failure(maker, users[1], gid, eid, tid, "RESTORED", ep_id, 2, 1))
    results = await asyncio.gather(*jobs)
    roles = sorted(r["episode_role"] for r in results if not isinstance(r, DomainError))
    assert roles.count("RESTORE") == 1 and set(roles) <= {"SESSION", "RESTORE"} and set(codes(results)) <= {"failure_state_changed"}
    async with maker() as s:
        # The report id is allocated at INSERT, inside the equipment lock that is held until commit, so for the reports of
        # one equipment id order == commit order (created_at is taken BEFORE the lock and proves nothing).
        restore_id = (await s.execute(select(m.Report.id).where(m.Report.episode_role == "RESTORE"))).scalar_one()
        late = (await s.execute(select(func.count()).select_from(m.Report)
                                .where(m.Report.episode_role == "SESSION", m.Report.id > restore_id))).scalar_one()
    assert late == 0


async def test_concurrent_identical_instant_fixes_do_not_overlap(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    t = NOW()
    results = await asyncio.gather(*[file_failure(maker, users[i % 4], gid, eid, tid, "RESTORED", None, 3, 2) for i in range(6)])
    assert len([r for r in results if not isinstance(r, DomainError)]) == 1 and codes(results) == ["episode_overlap"] * 5
    assert len(await episode_rows(maker)) == 1 and t


async def test_partial_unique_index_allows_closed_plus_one_open(committed_engine):
    maker, gid, eid, _, _ = await seed(committed_engine, 1)
    t0 = NOW() - timedelta(hours=9)
    async with maker() as s:
        s.add(m.FailureEpisode(equipment_id=eid, group_id=gid, started_at=t0, ended_at=t0 + timedelta(hours=1)))
        s.add(m.FailureEpisode(equipment_id=eid, group_id=gid, started_at=t0 + timedelta(hours=2)))
        await s.commit()
        s.add(m.FailureEpisode(equipment_id=eid, group_id=gid, started_at=t0 + timedelta(hours=3)))
        with pytest.raises(IntegrityError):
            await s.commit()


async def _run(url, *stmts):
    engine = create_async_engine(url, poolclass=pool.NullPool)
    try:
        async with engine.begin() as conn:
            out = None
            for sql in stmts:
                res = await conn.execute(text(sql))
                out = res.all() if res.returns_rows else None
            return out
    finally:
        await engine.dispose()


async def test_downgrade_refuses_while_episodes_exist(pg_migrated, alembic_cfg):
    await _run(pg_migrated, "INSERT INTO groups (code, name) VALUES ('RBG', 'g')",
               "INSERT INTO equipment (equipment_code, group_id) SELECT 'RBG-1', id FROM groups WHERE code='RBG'",
               "INSERT INTO failure_episodes (equipment_id, group_id, started_at) SELECT e.id, e.group_id, now() FROM equipment e WHERE e.equipment_code='RBG-1'")
    try:
        with pytest.raises(RuntimeError, match="Failure episodes exist"):
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        assert (await _run(pg_migrated, "SELECT count(*) FROM failure_episodes"))[0][0] == 1
    finally:
        await _run(pg_migrated, "DELETE FROM failure_episodes", "DELETE FROM equipment WHERE equipment_code='RBG-1'", "DELETE FROM groups WHERE code='RBG'")


async def test_identical_retries_all_get_the_same_report(committed_engine):
    """CodeRabbit PR #35: a retry that waited behind the winner must receive the winner's report, not a 409/422."""
    maker, gid, eid, tid, users = await seed(committed_engine, 1)
    results = await asyncio.gather(*[file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, key="same-key-000001") for _ in range(6)])
    assert not [r for r in results if isinstance(r, DomainError)], codes(results)
    assert len({r["id"] for r in results}) == 1 and sorted(r["already_created"] for r in results) == [False] + [True] * 5
    assert len(await episode_rows(maker)) == 1


async def test_failure_state_waits_for_a_moving_equipment(committed_engine):
    """CodeRabbit PR #35: the read must not slip between an equipment move's lock and its commit."""
    maker, gid, eid, tid, users = await seed(committed_engine, 1)
    uid, uname, fname = users[0]
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({gid}), must_change_password=False)

    async def read():
        async with maker() as s:
            return await report_creation.failure_state(s, p, eid)

    async with maker() as mover:  # a move in progress: the equipment row is locked FOR UPDATE and not yet committed
        await mover.execute(select(m.Equipment).where(m.Equipment.id == eid).with_for_update())
        task = asyncio.create_task(read())
        done, _ = await asyncio.wait({task}, timeout=0.7)
        assert not done  # still waiting for the move to finish
        await mover.commit()
    assert (await asyncio.wait_for(task, 5))["open_episode"] is None
