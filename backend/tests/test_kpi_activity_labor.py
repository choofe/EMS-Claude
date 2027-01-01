"""kpi-activity-labor: activities and work hours against hand-computed numbers, and who may see whose."""
import pytest
import pytest_asyncio

from tests import factories as f
from tests import kpi_activity_cases as k

pytestmark = pytest.mark.asyncio
RANGE = f"date_from={k.FROM}&date_to={k.TO}"


@pytest_asyncio.fixture
async def data(db, world):
    world.reza = await f.user(db, "reza", "USER", [world.elv])
    return await k.seed(db, elv=world.elv, door=world.door, e1=world.e1, d1=world.d1,
                        ali=world.ali, reza=world.reza, exp=world.exp, dan=world.omid)


async def get(api, path, who="boss", extra="", rng=RANGE):
    r = await api.get(f"/kpi/{path}?{rng}{extra}", who)
    assert r.status_code == 200, r.text
    return r.json()


def hours(row):
    return row["failure"], row["monitoring"], row["other"], row["total"]


def counts(row):
    return tuple(row[x] for x in ("failure", "monitoring", "topic", "material_request", "other", "total"))


async def test_activities_match_the_hand_computation(api, world, data):
    a = await get(api, "activities")
    assert counts(a["reports"]) == (4, 2, 1, 5, 1, 13)
    assert counts(a["reports"]["series"][0]) == counts(a["reports"])
    assert a["repair_sessions"]["total"] == 3  # not the stop notice, not the deleted one
    assert [(x["equipment"]["code"], x["lines"]) for x in a["requested_parts"]] == [("DOOR-1", 5), ("ELV-1", 2), ("ELV-2", 2)]
    groups = {g["group"]["code"]: counts(g) for g in a["reports"]["by_group"]}
    assert groups == {"ELV": (3, 1, 1, 4, 1, 10), "DOOR": (1, 1, 0, 1, 0, 3)}
    assert {g["group"]["code"]: g["count"] for g in a["repair_sessions"]["by_group"]} == {"ELV": 2, "DOOR": 1}


async def test_daily_series_uses_tehran_days(api, world, data):
    series = (await get(api, "activities", extra="&period=day"))["reports"]["series"]
    assert [p["total"] for p in series] == [0, 1, 2, 1, 2, 2, 2, 1, 1, 1]
    daily = (await get(api, "labor", extra="&period=day"))["series"]
    assert [p["total"] for p in daily] == [0, 90, 45, 20, 15, 100, 0, 0, 0, 10]


async def test_hours_are_split_and_add_up_by_group_and_person(api, world, data):
    h = await get(api, "labor")
    assert hours(h) == (235, 30, 15, 280)
    assert {g["group"]["code"]: hours(g) for g in h["by_group"]} == {"ELV": (135, 20, 15, 170), "DOOR": (100, 10, 0, 110)}
    assert [(p["user"]["id"], p["total"]) for p in h["people"]] == [
        (world.ali.id, 205), (world.reza.id, 50), (world.exp.id, 15), (world.omid.id, 10)]
    assert sum(p["total"] for p in h["people"]) == sum(p["total"] for p in h["series"]) == h["total"]


async def test_an_expert_sees_only_own_groups(api, world, data):
    h, a = await get(api, "labor", "exp"), await get(api, "activities", "exp")
    assert h["total"] == 170 and [g["group"]["code"] for g in h["by_group"]] == ["ELV"]
    assert {p["user"]["id"]: p["total"] for p in h["people"]} == {world.ali.id: 105, world.reza.id: 50, world.exp.id: 15}
    assert a["reports"]["total"] == 10 and a["repair_sessions"]["total"] == 2
    assert [x["equipment"]["code"] for x in a["requested_parts"]] == ["ELV-1", "ELV-2"]
    for path in ("labor", "activities"):
        for missing in (world.door.id, 99999):
            r = await api.get(f"/kpi/{path}?{RANGE}&group_id={missing}", "exp")
            assert r.status_code == 404 and "group_not_found" in r.text


async def test_an_expert_without_a_group_sees_nothing(api, db, world, data):
    await f.user(db, "lonely", "EXPERT")
    await db.commit()
    assert (await get(api, "labor", "lonely"))["people"] == []
    assert (await get(api, "activities", "lonely"))["reports"]["total"] == 0


async def test_a_user_gets_no_dashboard_and_only_own_help_texts(api, world, data):
    for path in ("activities", "labor"):
        assert (await api.get(f"/kpi/{path}?{RANGE}", "ali")).status_code == 403
        assert (await api.get(f"/kpi/{path}?{RANGE}", None)).status_code == 401
    assert (await api.get(f"/kpi/labor/me?{RANGE}", None)).status_code == 401
    assert {c["key"] for c in (await api.get("/kpi/catalog", "ali")).json()} == {"my_hours", "my_reports"}
    assert (await get(api, "labor", "aud"))["total"] == 280


async def test_own_panel_gives_member_non_member_and_total(api, world, data):
    mine = await get(api, "labor/me", "ali")
    assert (mine["member_minutes"], mine["non_member_minutes"], mine["total_minutes"]) == (105, 100, 205)
    assert hours(mine["by_kind"]) == (205, 0, 0, 205)
    assert [(p["member_minutes"], p["non_member_minutes"]) for p in mine["series"]] == [
        (0, 0), (60, 0), (45, 0), (0, 0), (0, 0), (0, 100), (0, 0), (0, 0), (0, 0), (0, 0)]
    assert mine["non_member"] == [{"group_name": world.door.name, "equipment_code": "DOOR-1",
                                   "report_type": mine["non_member"][0]["report_type"], "minutes": 100}]
    assert counts(mine["my_reports"]) == (2, 0, 0, 4, 0, 6)  # created by ali, not the one reza filed for him


async def test_own_panel_never_takes_another_person(api, world, data):
    mine = await get(api, "labor/me", "reza", extra=f"&user_id={world.ali.id}&group_id={world.door.id}")
    assert mine["total_minutes"] == 50 and mine["non_member"] == []


async def test_own_panel_range_is_limited_for_a_user_only(api, world, data):
    await get(api, "labor/me", "ali", rng="date_from=2026-10-03&date_to=2026-12-01")  # 60 days
    r = await api.get("/kpi/labor/me?date_from=2026-10-02&date_to=2026-12-01", "ali")
    assert r.status_code == 422 and "date_range_too_long" in r.text
    await get(api, "labor/me", "exp", rng="date_from=2026-01-01&date_to=2026-12-01")
