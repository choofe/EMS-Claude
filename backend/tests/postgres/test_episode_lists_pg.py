"""redesign-lists on real PostgreSQL: the migration (demo items, name keys, downgrade refusal), the database rules of the
chips, and the item locks (an administrator's deactivation or deletion and a report that uses the item cannot interleave)."""
import asyncio
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.core.errors import DomainError
from app.core.normalize import fold_text
from app.core.permissions import Principal
from app.schemas.reports import ParticipantIn, ReportCreate, TagIn
from app.services import episode_lists, report_creation
from tests.postgres.test_failure_episodes_pg import NOW, seed

PREV = "a8d4c1e7f963"  # head before redesign-lists
DEMO = {"failure_types": ["خرابی قطعه", "خارج شدن از تنظیم"], "restore_actions": ["تعویض قطعه", "تنظیم مجدد"]}


async def _run(url, *stmts):
    from sqlalchemy import pool
    from sqlalchemy.ext.asyncio import create_async_engine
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


async def test_migration_seeds_the_demo_items_with_the_application_name_key(pg_migrated):
    for table, names in DEMO.items():
        rows = await _run(pg_migrated, f"SELECT name, name_key, group_id, is_active FROM {table} ORDER BY id")
        assert [r[0] for r in rows] == names
        assert all(r[1] == fold_text(r[0]) and r[2] is None and r[3] for r in rows)  # the migration's key == the application's key


async def test_downgrade_refuses_while_chips_exist(pg_migrated, alembic_cfg):
    await _run(pg_migrated, "INSERT INTO groups (code, name) VALUES ('LSG', 'g')",
               "INSERT INTO equipment (equipment_code, group_id) SELECT 'LSG-1', id FROM groups WHERE code='LSG'",
               "INSERT INTO failure_episodes (equipment_id, group_id, started_at) SELECT e.id, e.group_id, now() FROM equipment e WHERE e.equipment_code='LSG-1'",
               "INSERT INTO episode_tags (episode_id, kind, position, other_text) SELECT id, 'CAUSE', 1, 'x' FROM failure_episodes")
    try:
        with pytest.raises(RuntimeError, match="Episode chips exist"):
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        assert (await _run(pg_migrated, "SELECT count(*) FROM episode_tags"))[0][0] == 1
    finally:
        await _run(pg_migrated, "DELETE FROM episode_tags", "DELETE FROM failure_episodes", "DELETE FROM equipment WHERE equipment_code='LSG-1'",
                   "DELETE FROM groups WHERE code='LSG'")


async def test_downgrade_refuses_while_a_list_was_configured(pg_migrated, alembic_cfg):
    """CodeRabbit PR #36: catalogues MANAGEMENT configured are data too, even before the first chip exists."""
    for change in ("INSERT INTO failure_types (name, name_key) VALUES ('اضافه', 'اضافه')",
                   "UPDATE restore_actions SET is_active = false WHERE name = 'تنظیم مجدد'"):
        await _run(pg_migrated, change)
        try:
            with pytest.raises(RuntimeError, match="changed by MANAGEMENT"):
                await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        finally:
            await _run(pg_migrated, "DELETE FROM failure_types WHERE name = 'اضافه'", "UPDATE restore_actions SET is_active = true")


async def test_database_blocks_duplicate_slots_duplicate_items_and_deleting_a_used_item(pg_migrated):
    await _run(pg_migrated, "INSERT INTO groups (code, name) VALUES ('LSD', 'g')",
               "INSERT INTO equipment (equipment_code, group_id) SELECT 'LSD-1', id FROM groups WHERE code='LSD'",
               "INSERT INTO failure_episodes (equipment_id, group_id, started_at) SELECT e.id, e.group_id, now() FROM equipment e WHERE e.equipment_code='LSD-1'",
               "INSERT INTO episode_tags (episode_id, kind, position, failure_type_id) SELECT e.id, 'CAUSE', 1, (SELECT min(id) FROM failure_types) FROM failure_episodes e")
    try:
        for sql in ("INSERT INTO episode_tags (episode_id, kind, position, other_text) SELECT id, 'CAUSE', 1, 'dup slot' FROM failure_episodes",
                    "INSERT INTO episode_tags (episode_id, kind, position, failure_type_id) SELECT id, 'CAUSE', 2, (SELECT min(id) FROM failure_types) FROM failure_episodes",
                    "DELETE FROM failure_types WHERE id = (SELECT min(id) FROM failure_types)"):
            with pytest.raises(IntegrityError):
                await _run(pg_migrated, sql)
        # free-text chips may repeat across positions in the database (the service refuses equal texts); only list items are unique per episode
        await _run(pg_migrated, "INSERT INTO episode_tags (episode_id, kind, position, other_text) SELECT id, 'CAUSE', 2, 'a' FROM failure_episodes",
                   "INSERT INTO episode_tags (episode_id, kind, position, restore_action_id) SELECT id, 'ACTION', 1, (SELECT min(id) FROM restore_actions) FROM failure_episodes")
    finally:
        await _run(pg_migrated, "DELETE FROM episode_tags", "DELETE FROM failure_episodes", "DELETE FROM equipment WHERE equipment_code='LSD-1'",
                   "DELETE FROM groups WHERE code='LSD'")


BOSS = Principal(user_id=None, username="boss", full_name="boss", role_code="MANAGEMENT", role_label_fa="m",
                 group_ids=frozenset(), must_change_password=False)


def _principal(user, gid):
    uid, uname, fname = user
    return Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                     group_ids=frozenset({gid}), must_change_password=False)


async def _file(maker, user, gid, eid, tid, item_id):
    body = ReportCreate(equipment_id=eid, report_type_id=tid, event_datetime=NOW() - timedelta(hours=3), description="lock test",
                        stop_notice_only=True, failure_outcome="STOPPED", expected_episode_id=None,
                        failure_causes=[TagIn(item_id=item_id)])
    async with maker() as s:
        try:
            return await report_creation.create_report(s, _principal(user, gid), body)
        except DomainError as e:
            return e


async def _new_item(maker, name):
    async with maker() as s:
        item = m.FailureType(name=name, name_key=fold_text(name))
        s.add(item)
        await s.commit()
        return item.id


async def test_a_deactivation_in_progress_makes_the_report_wait_then_refuse_the_item(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine, 1)
    item = await _new_item(maker, "قفل غیرفعال")
    async with maker() as admin:  # deactivation in progress: the item row is locked FOR UPDATE, not yet committed
        await admin.execute(select(m.FailureType).where(m.FailureType.id == item).with_for_update())
        task = asyncio.create_task(_file(maker, users[0], gid, eid, tid, item))
        done, _ = await asyncio.wait({task}, timeout=0.7)
        assert not done  # the report waits for the administrator
        (await admin.get(m.FailureType, item)).is_active = False
        await admin.commit()
    result = await asyncio.wait_for(task, 5)
    assert isinstance(result, DomainError) and result.code == "tag_item_unavailable"
    async with maker() as s:
        assert (await s.execute(select(m.Report))).first() is None  # nothing half-written


async def test_a_report_in_progress_makes_the_administrator_wait_and_the_chip_survives(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine, 1)
    item = await _new_item(maker, "قفل گزارش")
    async with maker() as holder:  # a report that already holds the item FOR SHARE (as report creation does)
        await holder.execute(select(m.FailureType).where(m.FailureType.id == item).with_for_update(read=True))

        async def delete():
            async with maker() as s:
                try:
                    await episode_lists.delete_item(s, actor=BOSS, list_name="failure-types", item_id=item)
                except DomainError as e:
                    return e

        task = asyncio.create_task(delete())
        done, _ = await asyncio.wait({task}, timeout=0.7)
        assert not done  # the deletion waits for the report to finish
        await holder.commit()
    assert await asyncio.wait_for(task, 5) is None  # nothing used it (this holder wrote no chip): the delete goes through
    async with maker() as s:
        assert (await s.get(m.FailureType, item)) is None


async def test_concurrent_reports_and_deletion_never_leave_a_chip_without_its_item(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine, 1)
    item = await _new_item(maker, "رقابت")

    async def delete():
        async with maker() as s:
            try:
                await episode_lists.delete_item(s, actor=BOSS, list_name="failure-types", item_id=item)
            except DomainError as e:
                return e

    file_result, delete_result = await asyncio.gather(_file(maker, users[0], gid, eid, tid, item), delete())
    async with maker() as s:
        chips = (await s.execute(select(m.EpisodeTag).where(m.EpisodeTag.failure_type_id == item))).scalars().all()
        exists = (await s.get(m.FailureType, item)) is not None
    if isinstance(file_result, DomainError):  # the deletion won: the report was refused cleanly
        assert file_result.code == "tag_item_unavailable" and delete_result is None and not chips and not exists
    else:  # the report won: the item is kept and the deletion refused
        assert isinstance(delete_result, DomainError) and delete_result.code == "list_item_in_use" and len(chips) == 1 and exists


async def test_a_common_and_a_group_item_of_one_name_cannot_be_created_together(committed_engine):
    maker, gid, _, _, _ = await seed(committed_engine, 1)

    async def create(group_id):
        async with maker() as s:
            try:
                return await episode_lists.create_item(s, actor=BOSS, list_name="failure-types", name="هم‌زمان", group_id=group_id)
            except DomainError as e:
                return e

    async with maker() as holder:  # another writer holds this name: both creations must wait for it
        await holder.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                             {"k": f"ems:list:failure_types:{fold_text('هم‌زمان')}"})
        tasks = [asyncio.create_task(create(g)) for g in (None, gid)]
        done, _ = await asyncio.wait(tasks, timeout=0.7)
        assert not done
        await holder.commit()
    results = await asyncio.wait_for(asyncio.gather(*tasks), 5)
    assert sorted(isinstance(r, DomainError) for r in results) == [False, True]


async def test_downgrade_of_the_name_rule_refuses_while_two_groups_share_a_name(pg_migrated, alembic_cfg):
    await _run(pg_migrated, "INSERT INTO groups (code, name) VALUES ('LSN1', 'a'), ('LSN2', 'b')",
               "INSERT INTO failure_types (name, name_key, group_id) SELECT 'x', 'x', id FROM groups WHERE code LIKE 'LSN%'")
    try:
        with pytest.raises(RuntimeError, match="share a name"):
            await asyncio.to_thread(command.downgrade, alembic_cfg, "c7f2a9d4e610")
    finally:
        await _run(pg_migrated, "DELETE FROM failure_types WHERE name = 'x'", "DELETE FROM groups WHERE code LIKE 'LSN%'")


async def test_a_refused_writer_never_waits_for_the_item_lock(committed_engine):
    maker, gid, _, _, _ = await seed(committed_engine, 1)
    item = await _new_item(maker, "بدون انتظار")  # an all-groups item
    expert = Principal(user_id=None, username="e", full_name="e", role_code="EXPERT", role_label_fa="e",
                       group_ids=frozenset({gid}), must_change_password=False)
    async with maker() as holder:  # a report holds the item
        await holder.execute(select(m.FailureType).where(m.FailureType.id == item).with_for_update(read=True))
        async with maker() as s:
            with pytest.raises(DomainError, match="forbidden"):
                await asyncio.wait_for(episode_lists.delete_item(s, actor=expert, list_name="failure-types", item_id=item), 2)
