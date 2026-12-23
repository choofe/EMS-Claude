"""redesign-failure-summary on real PostgreSQL: aware timestamps, the batch queries and the viewer scopes end to end at
service level. The rules themselves are in tests/test_failure_summary.py (SQLite)."""
import pytest
from sqlalchemy import update

import app.models as m
from app.core.errors import DomainError
from app.core.permissions import Principal
from app.services import failure_summary
from tests.postgres import helpers as h
from tests.postgres.test_failure_episodes_pg import file_failure, seed


def principal(role, uid=0, groups=()):
    return Principal(user_id=uid, username=role.lower(), full_name=role, role_code=role, role_label_fa=role,
                     group_ids=frozenset(groups), must_change_password=False)


async def test_summary_on_postgres_scopes_and_labor(committed_engine):
    maker, gid, eid, tid, users = await seed(committed_engine)
    ep = (await file_failure(maker, users[0], gid, eid, tid, "STOPPED", None, 6, 5))["episode_id"]
    async with maker() as s:
        other = await h.make_group(s, "OTH", "Other")
        await s.commit()
        other_id = other.id
    async with maker() as s:
        member = principal("USER", users[1][0], [gid])
        outsider = principal("USER", 999999, [other_id])
        boss = principal("MANAGEMENT")
        stopped = await failure_summary.stopped_list(s, member)
        assert [x["id"] for x in stopped] == [ep] and stopped[0]["counted_downtime_minutes"] <= stopped[0]["downtime_so_far_minutes"]
        assert await failure_summary.stopped_list(s, outsider) == []
        with pytest.raises(DomainError) as e:
            await failure_summary.episode_summary(s, outsider, ep)
        assert e.value.status_code == 404
        full = await failure_summary.episode_summary(s, boss, ep)
        assert full["is_open"] and full["reports_complete"] and full["person_minutes_total"] == 30
        mine = await failure_summary.episode_summary(s, member, ep)  # a colleague's report: no total, no other person's minutes
        assert mine["person_minutes_total"] is None and mine["my_minutes_total"] == 0 and mine["reports"][0]["total_minutes"] is None
    async with maker() as s:  # one report outside the viewer's groups -> incomplete, total hidden
        rid = full["reports"][0]["id"]
        await s.execute(update(m.Report).where(m.Report.id == rid).values(group_id=other_id))
        await s.commit()
    async with maker() as s:
        part = await failure_summary.episode_summary(s, principal("USER", users[0][0], [gid]), ep)
        assert part["reports"] == [] and part["reports_complete"] is False and part["person_minutes_total"] is None
