"""redesign-parts-lists on real PostgreSQL: the migration's downgrade guard and the two locks SQLite cannot show."""
import asyncio

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.models as m
from app.core.errors import DomainError
from app.services import parts
from tests.postgres.test_episode_lists_pg import BOSS, _run

pytestmark = pytest.mark.asyncio
PREV = "a3f7c1d9b265"  # head before redesign-parts-lists


async def _setup(engine):
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        group, unit = m.Group(code="PRT", name="g"), m.Unit(name="عدد", name_key="عدد")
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
            task = asyncio.create_task(_call(maker, parts.rename_unit, unit_id=uid, name="متر"))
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
