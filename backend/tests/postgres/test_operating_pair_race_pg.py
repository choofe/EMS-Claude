"""CodeRabbit finding on PR #37: two FIRST updates of the operating-hours pair (no row stored yet) must serialise.

`FOR UPDATE` cannot lock an absent row, so without the advisory lock both updates validate against the other's DEFAULT
and the stored pair becomes invalid (1000/900). Real PostgreSQL, explicit synchronisation (no timing guesses):
session A holds the pair lock with its start=1000 not yet committed; session B (end=900) must BLOCK on the lock, and
after A commits it must see start=1000 and be refused with `422 operating_hours_invalid`.
"""
import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as m
from app.core.errors import DomainError
from app.services import settings_admin
from app.services.runtime_settings import OPERATING_DAY_END_MINUTE, OPERATING_DAY_START_MINUTE, get_operating_hours, OperatingHours
from tests.postgres.test_refresh_vs_revocation_pg import _wait_for_lock_wait


async def _clean(engine):
    async with engine.begin() as c:
        await c.execute(text("DELETE FROM system_settings WHERE key IN ('OPERATING_DAY_START_MINUTE', 'OPERATING_DAY_END_MINUTE')"))


async def test_first_updates_of_the_pair_serialise(committed_engine):
    await _clean(committed_engine)
    try:
        sa = AsyncSession(committed_engine, expire_on_commit=False)
        sb = AsyncSession(committed_engine, expire_on_commit=False)
        try:
            await settings_admin._check_operating_pair(sa, OPERATING_DAY_START_MINUTE.key, 1000)  # A passes and parks, holding the lock
            sa.add(m.SystemSetting(key=OPERATING_DAY_START_MINUTE.key, value="1000", description="t"))
            await sa.flush()
            b = asyncio.create_task(settings_admin.update_setting(sb, actor_id=None, key=OPERATING_DAY_END_MINUTE.key, value=900))
            await _wait_for_lock_wait(committed_engine)  # B is blocked on the pair lock, not racing past A
            assert not b.done()
            await sa.commit()
            with pytest.raises(DomainError) as e:
                await b
            assert e.value.code == "operating_hours_invalid" and e.value.status_code == 422
            assert (e.value.extra["start_minute"], e.value.extra["end_minute"]) == (1000, 900)
        finally:
            await sa.close(); await sb.close()
        async with AsyncSession(committed_engine) as s:
            assert await get_operating_hours(s) == OperatingHours(1000, 1380)  # only A's valid change is stored
    finally:
        await _clean(committed_engine)
