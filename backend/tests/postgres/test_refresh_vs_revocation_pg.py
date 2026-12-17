"""Review finding F-01 (7c): a refresh-token rotation must not be able to slip past an operation that ends every
session of the user. Real PostgreSQL, separate sessions, explicit synchronisation points (no timing guesses).

The race, in `READ COMMITTED`: refresh locks its token row and pauses; the session-ending operation starts, updates
the user row and then blocks on the locked token row; refresh inserts the replacement token and commits; the
operation resumes, but the new row is not in its `UPDATE ... WHERE revoked_at IS NULL` snapshot and stays live.

Protocol that closes it (docs/auth.md): EVERY operation takes the user row lock first, the token rows after.

* `test_refresh_first_*`: refresh is parked inside its locked window, the operation starts and must wait for it.
* `test_operation_first_*`: the operation is parked after it revoked everything but before it commits, refresh starts
  and must wait, then see the revocation.
"""
import asyncio
from collections import namedtuple

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as m
from app.core.config import Settings
from app.core.security import decode_access_claims, hash_refresh_token
from app.services import auth_service, bootstrap, personnel_admin, user_admin
from app.services.auth_service import InvalidRefreshToken, load_principal as real_load_principal, login, rotate_refresh_token
from tests import factories as f

Ids = namedtuple("Ids", "boss ali")
NEW_PW = "Brand-New-Pass-5"


async def _setup(engine) -> Ids:
    async with AsyncSession(engine, expire_on_commit=False) as s:
        boss = await f.user(s, "f01_boss", "MANAGEMENT")
        ali = await f.user(s, "f01_ali", "USER")
        await s.commit()
        return Ids(boss.id, ali.id)


async def _wait_for_lock_wait(engine, timeout=15.0):
    """Returns once some backend is blocked on a lock (condition-based, bounded)."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        async with engine.connect() as c:
            n = (await c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                      "AND wait_event_type = 'Lock'"))).scalar_one()
        if n:
            return
        if loop.time() > deadline:
            raise AssertionError("the second operation never blocked on a lock")
        await asyncio.sleep(0.05)


# ---- the session-ending operations: (name, run, undo, keeps_own_session) -----------------------------------------

async def _as_boss(engine, ids, fn):
    async with AsyncSession(engine, expire_on_commit=False) as s:
        return await fn(s, await real_load_principal(s, ids.boss))


async def op_reset(engine, ids):
    await _as_boss(engine, ids, lambda s, a: user_admin.reset_password_for(
        s, actor=a, user_id=ids.ali, password="Another-Pass-77", force_change=False))


async def op_disable(engine, ids):
    await _as_boss(engine, ids, lambda s, a: personnel_admin.set_login_enabled(s, actor=a, user_id=ids.ali, enabled=False))


async def undo_disable(engine, ids):
    await _as_boss(engine, ids, lambda s, a: personnel_admin.set_login_enabled(s, actor=a, user_id=ids.ali, enabled=True))


async def op_deactivate(engine, ids):
    await _as_boss(engine, ids, lambda s, a: user_admin.set_active(s, actor=a, user_id=ids.ali, active=False))


async def undo_deactivate(engine, ids):
    await _as_boss(engine, ids, lambda s, a: user_admin.set_active(s, actor=a, user_id=ids.ali, active=True))


async def op_force_user(engine, ids):
    await _as_boss(engine, ids, lambda s, a: user_admin.force_password_change_user(s, actor=a, user_id=ids.ali))


async def op_force_all(engine, ids):
    async with AsyncSession(engine, expire_on_commit=False) as s:
        await user_admin.force_password_change_all(s)


async def op_emergency(engine, ids):
    cfg = Settings(_env_file=None, default_admin_password=None, emergency_reset_username="f01_ali",
                   emergency_reset_password="Temp-Reset-1", emergency_reset_id="f01-id")
    async with AsyncSession(engine, expire_on_commit=False) as s:
        assert await bootstrap.apply_emergency_reset(s, cfg) is True


async def op_own_change(engine, ids):
    async with AsyncSession(engine, expire_on_commit=False) as s:
        principal = await real_load_principal(s, ids.ali)
        _, session = await auth_service.change_password(s, principal, f.PASSWORD, NEW_PW, None)
        return session.refresh_token        # the caller's OWN new session legitimately stays alive


OPS = {
    "admin_password_reset": (op_reset, None),
    "login_disable": (op_disable, undo_disable),
    "deactivate": (op_deactivate, undo_deactivate),
    "force_change_user": (op_force_user, None),
    "force_change_all": (op_force_all, None),
    "emergency_reset": (op_emergency, None),
    "own_password_change": (op_own_change, None),
}
# operations that go through revoke_all_user_tokens() (the reverse-order test parks them right after it)
REVOKING = [k for k in OPS if k != "force_change_all"]


async def _live_hashes(engine, uid):
    async with AsyncSession(engine) as s:
        return set((await s.execute(select(m.RefreshToken.token_hash).where(
            m.RefreshToken.user_id == uid, m.RefreshToken.revoked_at.is_(None)))).scalars())


async def _assert_old_session_is_dead(engine, ids, issued_raw, access_tokens, keep_raw=None):
    """No refresh token of the old session is live, none can be rotated, and no access token of it authenticates."""
    keep = {hash_refresh_token(keep_raw)} if keep_raw else set()
    assert await _live_hashes(engine, ids.ali) <= keep, "a refresh token survived the session-ending operation"


async def _assert_cannot_continue(engine, ids, issued_raw, access_tokens):
    for raw in issued_raw:
        async with AsyncSession(engine, expire_on_commit=False) as s:
            with pytest.raises(InvalidRefreshToken):
                await rotate_refresh_token(s, raw)
    for token in access_tokens:
        user_id, version = decode_access_claims(token)
        async with AsyncSession(engine) as s:
            assert await real_load_principal(s, user_id, token_version=version) is None


async def _first_session(engine):
    async with AsyncSession(engine, expire_on_commit=False) as s:
        _, session = await login(s, "f01_ali", f.PASSWORD, None)
        return session


@pytest.mark.parametrize("name", list(OPS))
async def test_refresh_first_then_session_ending_operation(committed_engine, monkeypatch, name):
    engine = committed_engine
    ids = await _setup(engine)
    first = await _first_session(engine)
    run, undo = OPS[name]

    reached, release = asyncio.Event(), asyncio.Event()
    paused = False

    async def parked_load_principal(db, user_id, token_version=None):
        nonlocal paused
        if not paused:                      # the refresh: token row locked, user not yet re-read for the decision
            paused = True
            reached.set()
            await release.wait()
        return await real_load_principal(db, user_id, token_version=token_version)

    monkeypatch.setattr(auth_service, "load_principal", parked_load_principal)

    async def refresh():
        async with AsyncSession(engine, expire_on_commit=False) as s:
            return await rotate_refresh_token(s, first.refresh_token)

    task_a = asyncio.create_task(refresh())
    await asyncio.wait_for(reached.wait(), 15)
    task_b = asyncio.create_task(run(engine, ids))
    await _wait_for_lock_wait(engine)       # B really is waiting for A; the interleaving is forced
    release.set()
    a, b = await asyncio.gather(task_a, task_b, return_exceptions=True)
    assert not isinstance(b, BaseException), b

    keep = b if isinstance(b, str) else None
    await _assert_old_session_is_dead(engine, ids, [], [], keep)
    issued = [first.refresh_token]
    access = []
    if not isinstance(a, BaseException):    # refresh won the race: its session must be dead as well
        _, a_session = a
        issued.append(a_session.refresh_token)
        access.append(a_session.access_token)
    if undo is not None:                    # switching the account back on must not resurrect anything
        await undo(engine, ids)
        await _assert_old_session_is_dead(engine, ids, [], [], keep)
    await _assert_cannot_continue(engine, ids, issued, access)


@pytest.mark.parametrize("name", REVOKING)
async def test_operation_first_then_refresh(committed_engine, monkeypatch, name):
    engine = committed_engine
    ids = await _setup(engine)
    first = await _first_session(engine)
    run, undo = OPS[name]

    reached, release = asyncio.Event(), asyncio.Event()
    paused = False
    real_revoke = auth_service.revoke_all_user_tokens

    async def parked_revoke(db, user_id, now=None):
        nonlocal paused
        await real_revoke(db, user_id, now)
        if not paused:                      # revoked everything, not yet committed
            paused = True
            reached.set()
            await release.wait()

    for module in (auth_service, user_admin, personnel_admin, bootstrap):
        monkeypatch.setattr(module, "revoke_all_user_tokens", parked_revoke)

    task_b = asyncio.create_task(run(engine, ids))
    await asyncio.wait_for(reached.wait(), 15)

    async def refresh():
        async with AsyncSession(engine, expire_on_commit=False) as s:
            return await rotate_refresh_token(s, first.refresh_token)

    task_a = asyncio.create_task(refresh())
    await _wait_for_lock_wait(engine)
    release.set()
    a, b = await asyncio.gather(task_a, task_b, return_exceptions=True)
    assert not isinstance(b, BaseException), b
    assert isinstance(a, InvalidRefreshToken), f"refresh passed a committed revocation: {a!r}"
    keep = b if isinstance(b, str) else None
    await _assert_old_session_is_dead(engine, ids, [], [], keep)
    if undo is not None:
        await undo(engine, ids)
    await _assert_cannot_continue(engine, ids, [first.refresh_token], [])


async def test_logout_cannot_be_outrun_by_a_refresh_of_the_same_session(committed_engine, monkeypatch):
    engine = committed_engine
    ids = await _setup(engine)
    first = await _first_session(engine)
    reached, release = asyncio.Event(), asyncio.Event()
    paused = False

    async def parked_load_principal(db, user_id, token_version=None):
        nonlocal paused
        if not paused:
            paused = True
            reached.set()
            await release.wait()
        return await real_load_principal(db, user_id, token_version=token_version)

    monkeypatch.setattr(auth_service, "load_principal", parked_load_principal)

    async def refresh():
        async with AsyncSession(engine, expire_on_commit=False) as s:
            return await rotate_refresh_token(s, first.refresh_token)

    async def do_logout():
        async with AsyncSession(engine, expire_on_commit=False) as s:
            await auth_service.logout(s, first.refresh_token)

    task_a = asyncio.create_task(refresh())
    await asyncio.wait_for(reached.wait(), 15)
    task_b = asyncio.create_task(do_logout())
    await _wait_for_lock_wait(engine)
    release.set()
    a, _ = await asyncio.gather(task_a, task_b, return_exceptions=True)
    assert await _live_hashes(engine, ids.ali) == set(), "the logged-out session still has a live refresh token"
    if not isinstance(a, BaseException):
        await _assert_cannot_continue(engine, ids, [a[1].refresh_token], [])
