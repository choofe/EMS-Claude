"""redesign-parts-lists on real PostgreSQL: the migration's downgrade guard and the two locks SQLite cannot show."""
import asyncio
from datetime import datetime, timezone

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models as m
from app.core.errors import DomainError
from app.core.normalize import fold_text
from app.services import parts, report_parts
from app.schemas.parts import PartLineIn
from tests import factories
from tests.postgres.test_episode_lists_pg import BOSS, _run

pytestmark = pytest.mark.asyncio
PREV = "a3f7c1d9b265"  # head before redesign-parts-lists
LINES_PREV = "b4d8e2f6a931"  # head before redesign-parts-lines


async def _setup(engine):
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        group, unit = m.Group(code="PRT", name="g"), m.Unit(name="دانه", name_key="دانه")
        s.add_all([group, unit])
        await s.commit()
    return maker, group.id, unit.id


async def _cleanup_group(engine):
    async with engine.begin() as conn:
        for sql in ("DELETE FROM audit_logs", "DELETE FROM parts", "DELETE FROM groups WHERE code = 'PRT'"):
            await conn.execute(text(sql))


async def _call(maker, func, **kw):
    async with maker() as s:
        try:
            return await func(s, actor=BOSS, **kw)
        except DomainError as e:
            return e


async def test_a_general_and_a_group_part_of_one_name_cannot_be_created_together(committed_engine):
    maker, gid, uid = await _setup(committed_engine)
    try:
        for i in range(5):
            results = await asyncio.wait_for(asyncio.gather(
                *[_call(maker, parts.create_part, name=f"فیوز {i}", unit_id=uid, group_id=g) for g in (None, gid)]), 5)
            assert sorted(isinstance(r, DomainError) for r in results) == [False, True]
    finally:
        await _cleanup_group(committed_engine)


async def test_a_unit_rename_waits_for_a_part_that_is_taking_the_unit(committed_engine):
    maker, gid, uid = await _setup(committed_engine)
    try:
        async with maker() as holder:  # a part being created: unit held FOR SHARE, the part not committed yet
            await holder.execute(select(m.Unit).where(m.Unit.id == uid).with_for_update(read=True))
            holder.add(m.Part(name="رله", name_key="رله", unit_id=uid, group_id=gid))
            await holder.flush()
            task = asyncio.create_task(_call(maker, parts.rename_unit, unit_id=uid, name="شاخه"))
            done, _ = await asyncio.wait({task}, timeout=0.7)
            assert not done
            await holder.commit()
        result = await asyncio.wait_for(task, 5)
        assert isinstance(result, DomainError) and result.code == "unit_in_use"
    finally:
        await _cleanup_group(committed_engine)


async def test_downgrade_waits_for_a_writer_and_then_refuses(pg_migrated, alembic_cfg, committed_engine):
    maker = async_sessionmaker(committed_engine, expire_on_commit=False)
    try:
        async with maker() as writer:
            writer.add(m.Unit(name="y", name_key="y"))
            await writer.flush()
            task = asyncio.create_task(asyncio.to_thread(command.downgrade, alembic_cfg, PREV))
            done, _ = await asyncio.wait({task}, timeout=1.5)
            assert not done
            await writer.commit()
        with pytest.raises(RuntimeError, match="units list has entries"):
            await asyncio.wait_for(task, 10)
    finally:
        await _run(pg_migrated, "DELETE FROM units")


async def test_downgrade_refuses_while_the_lists_have_entries(pg_migrated, alembic_cfg):
    await _run(pg_migrated, "INSERT INTO units (name, name_key) VALUES ('x', 'x')")
    try:
        with pytest.raises(RuntimeError, match="units list has entries"):
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    finally:
        await _run(pg_migrated, "DELETE FROM units")
    try:
        await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        assert (await _run(pg_migrated, "SELECT to_regclass('parts'), to_regclass('units')"))[0] == (None, None)
    finally:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")


async def test_a_merge_waits_for_a_report_that_is_using_the_part_and_moves_its_line(committed_engine):
    maker, gid, uid = await _setup(committed_engine)
    try:
        async with maker() as s:
            part = m.Part(name="کابل", name_key="کابل", unit_id=uid, group_id=gid)
            s.add(part)
            await s.commit()
        async with maker() as report:  # a report being created holds the part FOR SHARE
            [rows] = await report_parts.plan_lines(report, [PartLineIn(part_id=part.id, unit_id=uid, quantity=1)], group_id=gid)
            user = await factories.user(report, "prt_boss", "MANAGEMENT")
            rtype = m.ReportType(code="PRT_T", name_fa="t", is_failure=False)
            report.add(rtype)
            await report.flush()
            saved = m.Report(report_number="05-PRT-001", group_id=gid, report_type_id=rtype.id, is_general=True,
                             event_datetime=datetime.now(timezone.utc), report_jalali_year=1405, created_by=user.id,
                             description="d")
            report.add(saved)
            await report.flush()
            report.add(m.ReportPart(report_id=saved.id, **rows[0]))
            await report.flush()
            task = asyncio.create_task(_call(maker, parts.create_part, name="کابل", unit_id=uid, group_id=None,
                                             merge_part_ids=[part.id]))
            done, _ = await asyncio.wait({task}, timeout=0.7)
            assert not done
            await report.commit()
        result = await asyncio.wait_for(task, 5)
        assert not isinstance(result, DomainError) and result["group_id"] is None
        async with maker() as s:  # the line committed during the wait moved with the merge
            assert (await s.execute(select(m.ReportPart.part_id))).scalars().all() == [result["id"]]
        async with maker() as s:  # after the merge the old id is simply gone for a new report
            with pytest.raises(DomainError) as gone:
                await report_parts.plan_lines(s, [PartLineIn(part_id=part.id, unit_id=uid, quantity=1)], group_id=gid)
            assert gone.value.code == "part_not_found"
    finally:
        async with committed_engine.begin() as conn:
            for sql in ("DELETE FROM report_parts", "DELETE FROM reports WHERE report_number = '05-PRT-001'",
                        "DELETE FROM report_types WHERE code = 'PRT_T'", "DELETE FROM audit_logs",
                        "DELETE FROM users WHERE username = 'prt_boss'"):
                await conn.execute(text(sql))
        await _cleanup_group(committed_engine)


async def test_lines_downgrade_on_an_empty_table_and_back(pg_migrated, alembic_cfg):
    try:
        await asyncio.to_thread(command.downgrade, alembic_cfg, LINES_PREV)
        assert (await _run(pg_migrated, "SELECT to_regclass('report_parts')"))[0] == (None,)
    finally:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")


async def test_the_main_units_are_seeded_once_and_their_keys_match(pg_migrated, alembic_cfg):
    """redesign-parts-form: the migration hardcodes the comparison keys; they must be what the service computes."""
    await asyncio.to_thread(command.downgrade, alembic_cfg, "d2f6b8a4c571")
    await _run(pg_migrated, "DELETE FROM units", "INSERT INTO units (name, name_key) VALUES ('متر', 'متر')")
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    engine = create_async_engine(pg_migrated)
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT name, name_key FROM units"))).all()
    await engine.dispose()
    assert len(rows) == 8 and all(key == fold_text(name) for name, key in rows)
    await _run(pg_migrated, "DELETE FROM units")
