"""Sub-phase Pm on real PostgreSQL: instances that start together (several workers or containers) must not create
two administrators or apply one emergency reset twice."""
import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as m
from app.core.config import Settings
from app.services import bootstrap
from tests import factories as f


def cfg(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


async def test_concurrent_starts_create_exactly_one_default_admin(committed_engine):
    async def start():
        async with AsyncSession(committed_engine, expire_on_commit=False) as s:
            return await bootstrap.ensure_default_admin(s, cfg(default_admin_password="123456"))

    results = await asyncio.gather(*(start() for _ in range(6)))
    assert results.count(True) == 1
    async with AsyncSession(committed_engine) as s:
        assert (await s.execute(select(func.count()).select_from(m.User))).scalar_one() == 1
        audits = (await s.execute(select(func.count()).select_from(m.AuditLog)
                                  .where(m.AuditLog.action == "auth.default_admin_created"))).scalar_one()
        assert audits == 1


async def test_concurrent_starts_apply_one_reset_id_once(committed_engine):
    async with AsyncSession(committed_engine, expire_on_commit=False) as s:
        await f.user(s, "boss_pg", "MANAGEMENT")
        await s.commit()
    reset = cfg(emergency_reset_username="boss_pg", emergency_reset_password="Temp-Reset-1", emergency_reset_id="pg1")

    async def start():
        async with AsyncSession(committed_engine, expire_on_commit=False) as s:
            return await bootstrap.apply_emergency_reset(s, reset)

    results = await asyncio.gather(*(start() for _ in range(6)))
    assert results.count(True) == 1
    async with AsyncSession(committed_engine) as s:
        audits = (await s.execute(select(func.count()).select_from(m.AuditLog)
                                  .where(m.AuditLog.action == "auth.emergency_reset"))).scalar_one()
        assert audits == 1
