"""Redesign Ra migration (e7c3a9d5b184) on populated PostgreSQL data: the four built-in kinds are seeded exactly as
`app.core.report_kinds` says, old types and reports survive (old reports get ended_at = start + 8 h), a clashing type
code stops the upgrade, and the downgrade refuses while a built-in kind is in use."""
import asyncio

import pytest
from alembic import command
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.report_kinds import SYSTEM_KINDS

PREV = "d6b2a8c4e013"  # head before Ra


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


async def test_seed_matches_the_application_constants(pg_migrated):
    rows = await _run(pg_migrated, "SELECT code, name_fa, is_failure, labor_mode, equipment_mode, followup_mode, is_system, kind, is_active "
                                   "FROM report_types WHERE is_system ORDER BY id")
    assert [tuple(r) for r in rows] == [(k.code, k.name_fa, k.is_failure, k.labor_mode, k.equipment_mode, k.followup_mode, True, k.code, True)
                                        for k in SYSTEM_KINDS]
    old = await _run(pg_migrated, "SELECT count(*) FROM report_types WHERE NOT is_system AND is_active")
    assert old[0][0] >= 4  # the old types are untouched


async def test_upgrade_backfills_old_reports_and_downgrade_refuses_while_kinds_are_used(pg_migrated, alembic_cfg):
    await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    try:
        await _run(pg_migrated,
                   "INSERT INTO groups (code, name) VALUES ('RAG', 'g')",
                   "INSERT INTO users (username, hashed_password, full_name, role_id, is_active) "
                   "SELECT 'rauser', 'x', 'Ra User', id, true FROM roles WHERE code='USER'",
                   "INSERT INTO reports (report_number, group_id, report_type_id, event_datetime, report_jalali_year, created_by, description, is_general) "
                   "SELECT '05-RAG-001', g.id, t.id, TIMESTAMPTZ '2026-01-01 10:00+00', 1404, u.id, 'd', true "
                   "FROM groups g, report_types t, users u WHERE g.code='RAG' AND t.code='INSPECTION_VISIT' AND u.username='rauser'")
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
        row = (await _run(pg_migrated, "SELECT ended_at - event_datetime, time_unknown FROM reports WHERE report_number='05-RAG-001'"))[0]
        assert str(row[0]) == "8:00:00" and row[1] is False

        await _run(pg_migrated, "UPDATE reports SET report_type_id = (SELECT id FROM report_types WHERE code='MONITORING') "
                                "WHERE report_number='05-RAG-001'")
        with pytest.raises(Exception):  # a built-in kind with reports cannot be dropped by a downgrade
            await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
        assert (await _run(pg_migrated, "SELECT version_num FROM alembic_version"))[0][0] != PREV
    finally:
        await _run(pg_migrated, "DELETE FROM reports", "DELETE FROM users WHERE username='rauser'", "DELETE FROM groups WHERE code='RAG'")
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")


async def test_a_clashing_type_code_stops_the_upgrade(pg_migrated, alembic_cfg):
    await asyncio.to_thread(command.downgrade, alembic_cfg, PREV)
    try:
        await _run(pg_migrated, "INSERT INTO report_types (code, name_fa, is_failure, is_active, labor_mode, equipment_mode) "
                                "VALUES ('TOPIC', 'x', false, true, 'REQUIRED', 'REQUIRED')")
        with pytest.raises(Exception, match="already exist"):
            await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
        assert (await _run(pg_migrated, "SELECT version_num FROM alembic_version"))[0][0] == PREV  # nothing half-applied
    finally:
        await _run(pg_migrated, "DELETE FROM report_types WHERE code='TOPIC'")
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
