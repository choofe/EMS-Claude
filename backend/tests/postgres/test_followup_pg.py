"""redesign-followup on real PostgreSQL: the migration on populated data (c7f2a9d4e610) and the row lock of the mark."""
import asyncio

import pytest
from alembic import command
from sqlalchemy import pool, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models as m
from app.core.permissions import Principal
from app.services.report_followup import set_followup
from tests.postgres.test_ra_migration_pg import _run

PREV = "b9e5d2f8a074"  # head before follow-up

_SEED = (
    "INSERT INTO groups (code, name) VALUES ('FUG', 'g')",
    "INSERT INTO users (username, hashed_password, full_name, role_id, is_active) "
    "SELECT 'fuuser', 'x', 'Fu User', id, true FROM roles WHERE code='MANAGEMENT'",
)
_REPORT = ("INSERT INTO reports (report_number, group_id, report_type_id, event_datetime, report_jalali_year, created_by, description, is_general) "
           "SELECT '{number}', g.id, t.id, TIMESTAMPTZ '2026-01-01 10:00+00', 1404, u.id, 'd', true "
           "FROM groups g, report_types t, users u WHERE g.code='FUG' AND t.code='{code}' AND u.username='fuuser'")
_CLEAN = ("DELETE FROM audit_logs WHERE actor_id IN (SELECT id FROM users WHERE username='fuuser')", "DELETE FROM reports",
          "DELETE FROM users WHERE username='fuuser'", "DELETE FROM groups WHERE code='FUG'")


async def test_upgrade_flags_old_requests_and_downgrade_refuses_to_drop_a_mark(pg_migrated, alembic_cfg):
    await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    try:
        await _run(pg_migrated, *_SEED, _REPORT.format(number="05-FUG-001", code="MATERIAL_REQUEST"),
                   _REPORT.format(number="05-FUG-002", code="TOPIC"))
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
        rows = await _run(pg_migrated, "SELECT followup_requested FROM reports ORDER BY report_number")
        assert [r[0] for r in rows] == [True, False]

        await _run(pg_migrated, "UPDATE reports SET followup_done_at = now(), followup_done_by = created_by "
                                "WHERE report_number='05-FUG-001'")
        with pytest.raises(RuntimeError):
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        with pytest.raises(Exception):  # a mark on a report that asked for nothing
            await _run(pg_migrated, "UPDATE reports SET followup_done_at = now(), followup_done_by = created_by "
                                    "WHERE report_number='05-FUG-002'")
    finally:
        await _run(pg_migrated, *_CLEAN)
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")


async def test_a_second_marker_waits_for_the_first_and_writes_nothing(pg_migrated):
    engine = create_async_engine(pg_migrated, poolclass=pool.NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await _run(pg_migrated, *_SEED, _REPORT.format(number="05-FUG-003", code="MATERIAL_REQUEST"),
                   "UPDATE reports SET followup_requested = true WHERE report_number='05-FUG-003'")
        async with sessions() as holder, sessions() as other:
            report = (await holder.execute(select(m.Report).where(m.Report.report_number == "05-FUG-003").with_for_update())).scalar_one()
            rid, uid = report.id, report.created_by
            boss = Principal(uid, "fuuser", "Fu User", "MANAGEMENT", "m", frozenset(), False)
            task = asyncio.create_task(set_followup(other, boss, rid, True))
            await asyncio.sleep(0.7)
            assert not task.done()  # blocked on the row lock
            await holder.execute(text("UPDATE reports SET followup_done_at = now(), followup_done_by = :u WHERE id = :i"),
                                 {"u": uid, "i": rid})
            await holder.commit()
            result = await asyncio.wait_for(task, 10)
            assert result["followup"]["done"] is True
        rows = await _run(pg_migrated, "SELECT count(*) FROM audit_logs WHERE action LIKE 'report.followup%'")
        assert rows[0][0] == 0
    finally:
        await engine.dispose()
        await _run(pg_migrated, *_CLEAN)
