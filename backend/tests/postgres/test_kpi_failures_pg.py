"""kpi-failures on PostgreSQL: the same hand-computed data set (timestamps with time zone, grouped queries)."""
import pytest

from app.core.permissions import Principal
from app.services.kpi import failures
from tests import factories as f
from tests import kpi_cases as k

pytestmark = pytest.mark.asyncio


def principal(user, role, *groups):
    return Principal(user_id=user.id, username=user.username, full_name=user.full_name, role_code=role,
                     role_label_fa=role, group_ids=frozenset(g.id for g in groups), must_change_password=False)


async def test_failure_statistics_on_postgres(db, monkeypatch):
    monkeypatch.setattr(failures, "utcnow", lambda: k.NOW)
    elv, door = await f.group(db, "KPIA"), await f.group(db, "KPIB")
    boss = await f.user(db, "kpi-boss", "MANAGEMENT")
    expert = await f.user(db, "kpi-exp", "EXPERT", [elv])
    e1, d1 = await f.equipment(db, "KPI-E1", elv), await f.equipment(db, "KPI-D1", door)
    data = await k.seed(db, elv=elv, door=door, e1=e1, d1=d1, author=boss.id)

    whole = await failures.failure_state(db, principal(boss, "MANAGEMENT"), k.FROM, k.TO)
    assert whole["failures"]["total"] == 4
    assert (whole["stop_to_restore"]["mean_minutes"], whole["stop_to_restore"]["median_minutes"]) == (240, 270)
    assert (whole["reliability"]["availability"], whole["reliability"]["mtbf_minutes"]) == (0.9292, 6690)

    assert {r["group"]["code"]: (r["equipment_count"], r["failures_per_equipment"], r["mean_restore_minutes"])
            for r in whole["by_group"]} == {"KPIA": (2, 1.5, 280), "KPIB": (1, 1.0, 120)}

    own = await failures.failure_analysis(db, principal(expert, "EXPERT", elv), k.FROM, k.TO)
    assert (own["sessions"]["closed_stops"], own["sessions"]["mean_sessions"]) == (3, 1.33)
    assert [t["episode_id"] for t in own["top_stops"]] == [data.b.id, data.a.id]
