"""Sub-phase Pm on real PostgreSQL: instances that start together (several workers or containers) must not create
two administrators or apply one emergency reset twice."""
import asyncio

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as m
from app.core.config import Settings
from app.services import auth_service, bootstrap
from tests import factories as f


def cfg(**kw) -> Settings:
    base = dict(default_admin_username="admin", default_admin_password=None, emergency_reset_username=None,
                emergency_reset_password=None, emergency_reset_id=None)
    return Settings(_env_file=None, **{**base, **kw})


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


async def test_a_role_change_waits_for_a_password_change_that_is_being_validated(committed_engine, monkeypatch):
    """change_password re-locks the user row after the attempt is recorded and keeps the lock until it commits, so a
    concurrent role change can neither be missed by the policy check nor interleave with the password update."""
    async with AsyncSession(committed_engine, expire_on_commit=False) as s:
        user = await f.user(s, "pm_pg_user", "USER")
        manager_role = await f.role(s, "MANAGEMENT")
        await s.commit()
        uid, manager_role_id = user.id, manager_role.id

    reached, release = asyncio.Event(), asyncio.Event()
    real_hash = auth_service.ahash_password

    async def paused_hash(password):
        reached.set()                       # we are inside the locked window: policy checked, password not yet saved
        await release.wait()
        return await real_hash(password)

    monkeypatch.setattr(auth_service, "ahash_password", paused_hash)

    async def change():
        async with AsyncSession(committed_engine, expire_on_commit=False) as s:
            principal = await auth_service.load_principal(s, uid)
            return await auth_service.change_password(s, principal, f.PASSWORD, "Ordinary-New-Pass-1", None)

    async def promote():
        async with AsyncSession(committed_engine) as s:
            await s.execute(update(m.User).where(m.User.id == uid).values(role_id=manager_role_id))
            await s.commit()

    change_task = asyncio.create_task(change())
    await asyncio.wait_for(reached.wait(), 10)
    promote_task = asyncio.create_task(promote())
    await asyncio.sleep(0.7)
    assert not promote_task.done()          # blocked by the row lock held through the policy check and the update
    release.set()
    await asyncio.wait_for(asyncio.gather(change_task, promote_task), 15)
    async with AsyncSession(committed_engine) as s:
        assert (await s.execute(select(m.User.role_id).where(m.User.id == uid))).scalar_one() == manager_role_id
