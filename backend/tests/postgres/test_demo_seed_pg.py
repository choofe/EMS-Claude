"""`python -m demo` end to end on a throwaway PostgreSQL database: it fills an empty one and refuses a filled one."""
import asyncio
import random

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from demo.__main__ import ensure_database, fill, migrate, refuse_if_filled
from demo.people import synthetic_people

PASSWORD = "Demo-Pass-123!"


@pytest.fixture()
def url():
    configured = get_settings().test_database_url
    if not configured:
        pytest.skip("TEST_DATABASE_URL is not set")
    url = make_url(configured).set(database="ems_demo_test")

    async def drop():
        admin = url.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
        conn = await asyncpg.connect(admin)
        await conn.execute("DROP DATABASE IF EXISTS ems_demo_test WITH (FORCE)")
        await conn.close()

    asyncio.run(drop())
    yield url
    asyncio.run(drop())


async def _rows(url, sql: str):
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql))).all()
    await engine.dispose()
    return rows


def test_fills_an_empty_database_and_refuses_a_filled_one(url):
    asyncio.run(ensure_database(url))
    asyncio.run(refuse_if_filled(url))
    migrate(url)
    rng = random.Random(2)
    summary = asyncio.run(fill(url, synthetic_people(rng), PASSWORD, 30, rng))
    assert min(summary[k] for k in ("failure", "monitoring", "material_request", "topic")) > 0

    # history is dated in the past, not at the moment of seeding
    [(recent, oldest_days)] = asyncio.run(_rows(url, "SELECT count(*) FILTER (WHERE created_at > now() - "
        "interval '1 hour'), extract(day FROM now() - min(created_at)) FROM reports"))
    assert recent == 0 and oldest_days >= 28
    [(overlaps,)] = asyncio.run(_rows(url, "SELECT count(*) FROM failure_episodes a JOIN failure_episodes b ON "
        "a.equipment_id = b.equipment_id AND a.id < b.id AND a.started_at < coalesce(b.ended_at, 'infinity') "
        "AND b.started_at < coalesce(a.ended_at, 'infinity')"))
    assert overlaps == 0

    with pytest.raises(SystemExit) as refused:
        asyncio.run(refuse_if_filled(url))
    assert "Refused" in str(refused.value)
