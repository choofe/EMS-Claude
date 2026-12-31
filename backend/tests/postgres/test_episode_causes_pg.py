"""kpi-cause-edit on real PostgreSQL: parallel changes from one stale view, and a change racing a restore that changes
the causes too. The rules themselves are in tests/test_episode_causes.py."""
import asyncio

import pytest
from sqlalchemy import select

import app.models as m
from app.core.errors import DomainError
from app.core.permissions import Principal
from app.schemas.episodes import CausesChange
from app.schemas.reports import TagIn
from app.services import episode_causes
from tests.postgres.test_failure_episodes_pg import codes, file_failure, seed

pytestmark = pytest.mark.asyncio


async def change(maker, user, gid, ep, new, seen):
    uid, uname, fname = user
    p = Principal(user_id=uid, username=uname, full_name=fname, role_code="USER", role_label_fa="USER",
                  group_ids=frozenset({gid}), must_change_password=False)
    body = CausesChange(causes=[TagIn(other_text=new)], expected_causes=seen)
    async with maker() as s:
        try:
            return await episode_causes.change_causes(s, p, ep, body)
        except DomainError as e:
            return e


async def test_parallel_changes_from_one_view_only_one_wins(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None))["episode_id"]
    async with maker() as s:
        seen = [TagIn(item_id=(await s.execute(select(m.EpisodeTag.failure_type_id))).scalar_one())]
    results = await asyncio.gather(*[change(maker, users[i % 4], gid, ep, f"c{i}", seen) for i in range(6)])
    assert codes(results) == ["failure_causes_changed"] * 5
    async with maker() as s:
        assert len((await s.execute(select(m.EpisodeTag))).scalars().all()) == 1
        audits = (await s.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.causes"))).scalars().all()
    assert len(audits) == 1
