"""Sub-phase 7c on real PostgreSQL: a sign-in must not hand out a session to a login that is switched off (or whose
password was replaced) while the password was being verified. The administrator's disable/reset locks the same user
row, so sign-in locks it too, re-checks, and only then issues the session."""
import asyncio

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as m
from app.core.security import hash_password
from app.services import auth_service
from app.services.auth_service import AccountBlocked, InvalidCredentials, login, revoke_all_user_tokens
from tests import factories as f


async def _make_user(engine, name):
    async with AsyncSession(engine, expire_on_commit=False) as s:
        u = await f.user(s, name, "USER")
        await s.commit()
        return u.id


async def _live_tokens(engine, uid):
    async with AsyncSession(engine) as s:
        return (await s.execute(select(func.count()).select_from(m.RefreshToken)
                                .where(m.RefreshToken.user_id == uid, m.RefreshToken.revoked_at.is_(None)))).scalar_one()


async def test_login_switched_off_while_the_password_is_verified_gets_no_session(committed_engine, monkeypatch):
    uid = await _make_user(committed_engine, "race_off")
    real_verify = auth_service.averify_password

    async def verify_then_admin_disables(hashed, password):
        ok = await real_verify(hashed, password)
        async with AsyncSession(committed_engine) as admin:      # the administrator commits in the gap
            await admin.execute(update(m.User).where(m.User.id == uid).values(login_enabled=False))
            await revoke_all_user_tokens(admin, uid)
            await admin.commit()
        return ok

    monkeypatch.setattr(auth_service, "averify_password", verify_then_admin_disables)
    async with AsyncSession(committed_engine, expire_on_commit=False) as s:
        with pytest.raises(AccountBlocked):
            await login(s, "race_off", f.PASSWORD, None)
    assert await _live_tokens(committed_engine, uid) == 0


async def test_password_replaced_while_the_old_one_is_verified_gets_no_session(committed_engine, monkeypatch):
    uid = await _make_user(committed_engine, "race_pw")
    real_verify = auth_service.averify_password

    async def verify_then_admin_resets(hashed, password):
        ok = await real_verify(hashed, password)
        async with AsyncSession(committed_engine) as admin:
            await admin.execute(update(m.User).where(m.User.id == uid).values(hashed_password=hash_password("Other-Pass-123")))
            await revoke_all_user_tokens(admin, uid)
            await admin.commit()
        return ok

    monkeypatch.setattr(auth_service, "averify_password", verify_then_admin_resets)
    async with AsyncSession(committed_engine, expire_on_commit=False) as s:
        with pytest.raises(InvalidCredentials):
            await login(s, "race_pw", f.PASSWORD, None)
    assert await _live_tokens(committed_engine, uid) == 0


async def test_login_waits_for_an_uncommitted_disable_and_then_refuses(committed_engine):
    """The administrator's transaction holds the user row (disable + revoke, not yet committed). Sign-in must wait
    for it instead of issuing a session next to it, and refuse once the disable is committed."""
    uid = await _make_user(committed_engine, "race_wait")
    admin = AsyncSession(committed_engine)
    try:
        await admin.execute(select(m.User).where(m.User.id == uid).with_for_update())
        await admin.execute(update(m.User).where(m.User.id == uid).values(login_enabled=False))
        await revoke_all_user_tokens(admin, uid)

        async def attempt():
            async with AsyncSession(committed_engine, expire_on_commit=False) as s:
                return await login(s, "race_wait", f.PASSWORD, None)

        task = asyncio.create_task(attempt())
        await asyncio.sleep(1.0)
        assert not task.done()                                   # parked on the row lock
        await admin.commit()
    finally:
        await admin.close()
    with pytest.raises(AccountBlocked):
        await asyncio.wait_for(task, 10)
    assert await _live_tokens(committed_engine, uid) == 0


async def test_session_issued_just_before_a_disable_is_revoked_by_it(committed_engine):
    """The other order: sign-in commits first, the disable (which waits for the row lock) then revokes that session."""
    uid = await _make_user(committed_engine, "race_before")
    async with AsyncSession(committed_engine, expire_on_commit=False) as s:
        await login(s, "race_before", f.PASSWORD, None)
    assert await _live_tokens(committed_engine, uid) == 1
    async with AsyncSession(committed_engine) as admin:
        await admin.execute(update(m.User).where(m.User.id == uid).values(login_enabled=False))
        await revoke_all_user_tokens(admin, uid)
        await admin.commit()
    assert await _live_tokens(committed_engine, uid) == 0
