"""kpi-activity-labor on PostgreSQL: the same hand-computed data set (time zones, grouped queries, enum-free kinds)."""
import pytest

from app.core.permissions import Principal
from app.services.kpi import activities, labor
from tests import factories as f
from tests import kpi_activity_cases as k

pytestmark = pytest.mark.asyncio


def principal(user, role, *groups):
    return Principal(user_id=user.id, username=user.username, full_name=user.full_name, role_code=role,
                     role_label_fa=role, group_ids=frozenset(g.id for g in groups), must_change_password=False)


async def test_activities_and_hours_on_postgres(db):
    elv, door = await f.group(db, "KPIA"), await f.group(db, "KPIB")
    boss = await f.user(db, "act-boss", "MANAGEMENT")
    ali, reza = await f.user(db, "act-ali", "USER", [elv]), await f.user(db, "act-reza", "USER", [elv])
    exp, dan = await f.user(db, "act-exp", "EXPERT", [elv]), await f.user(db, "act-dan", "USER", [door])
    e1, d1 = await f.equipment(db, "ELV-1", elv), await f.equipment(db, "DOOR-1", door)
    await k.seed(db, elv=elv, door=door, e1=e1, d1=d1, ali=ali, reza=reza, exp=exp, dan=dan)

    a = await activities.activities(db, principal(boss, "MANAGEMENT"), k.FROM, k.TO, period="day")
    assert (a["reports"]["total"], a["repair_sessions"]["total"]) == (13, 3)
    assert [p["total"] for p in a["reports"]["series"]] == [0, 1, 2, 1, 2, 2, 2, 1, 1, 1]
    assert [x["lines"] for x in a["requested_parts"]] == [5, 2, 2]
    own = await labor.labor_hours(db, principal(exp, "EXPERT", elv), k.FROM, k.TO)
    assert (own["total"], own["failure"], len(own["people"])) == (170, 135, 3)
    mine = await labor.my_labor(db, principal(ali, "USER", elv), k.FROM, k.TO)
    assert (mine["member_minutes"], mine["non_member_minutes"]) == (105, 100)
