"""redesign-request-atomic through the real routers (SQLite): a material request filed with its base report, and the
time of a colleague's request. Real transactions, the migrated schema and the SQL day: tests/postgres."""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

import app.models as m
from app.services.report_time import _sql_day_mark, day_mark
from tests import factories as f
from tests.test_failure_episodes import fb, kinds, open_stop  # noqa: F401  (fixture)
from tests.test_parts_episode import ago, request
from tests.test_request_link import detail, from_source, refused, work_stop

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(autouse=True)
async def request_type(db, world):
    await f.system_type(db, "MATERIAL_REQUEST")
    await db.commit()


async def attach(db, **over):
    unit = (await db.execute(select(m.Unit.id).limit(1))).scalar_one_or_none()
    if unit is None:
        unit = m.Unit(name="عدد", name_key="عدد")
        db.add(unit)
        await db.commit()
        unit = unit.id
    return {"description": "درخواست", "part_lines": [{"other_name": "تسمه", "unit_id": unit, "quantity": "2"}]} | over


async def count(db):
    return (await db.execute(select(func.count()).select_from(m.Report))).scalar_one()


def topic_body(world, kinds, **over):
    return {"equipment_id": world.e1.id, "report_type_id": kinds["TOPIC"].id, "event_datetime": ago(1),
            "description": "موضوع"} | over


async def test_both_reports_are_stored_together_and_a_retry_repeats_the_answer(api, db, world, kinds):
    body = fb(world, kinds, "STOPPED", start_h=4, end_h=3, attached_request=await attach(db), client_request_id="atomic-key-1")
    r = await api.post("/reports", "ali", json=body)
    assert r.status_code == 201, r.text
    base, made = r.json(), r.json()["attached_request"]
    assert int(made["report_number"][-3:]) == int(base["report_number"][-3:]) + 1
    seen = await detail(api, made)
    assert seen["source"] == {"id": base["id"], "report_number": base["report_number"]}
    assert seen["created_at"] == seen["event_datetime"] and seen["followup"] == {"done": False, "done_at": None, "done_by": None}
    assert [x["name"] for x in seen["part_lines"]] == ["تسمه"] and base["part_lines"] == []
    row = await db.get(m.Report, made["id"])
    assert (row.equipment_id, row.group_id, row.episode_id, row.episode_role) == (
        world.e1.id, world.elv.id, base["episode_id"], "REQUEST")
    again = await api.post("/reports", "ali", json=body)
    assert again.status_code == 200 and again.json()["attached_request"] == made and await count(db) == 2
    later = await from_source(api, db, world, base)  # from the button: not part of that submission
    assert later.status_code == 201
    assert (await api.post("/reports", "ali", json=body)).json()["attached_request"] == made


async def test_a_topic_request_joins_the_running_stop_and_a_general_topic_keeps_its_group(api, db, world, kinds):
    stop = await open_stop(api, world, kinds)
    r = await api.post("/reports", "ali", json=topic_body(world, kinds, attached_request=await attach(db)))
    assert r.status_code == 201 and r.json()["episode_id"] is None, r.text
    made = await db.get(m.Report, r.json()["attached_request"]["id"])
    assert (made.episode_id, made.episode_role) == (stop["episode_id"], "REQUEST")
    general = await api.post("/reports", "ali", json=topic_body(
        world, kinds, equipment_id=None, group_id=world.elv.id, attached_request=await attach(db)))
    assert general.status_code == 201, general.text
    made = await db.get(m.Report, general.json()["attached_request"]["id"])
    assert (made.equipment_id, made.group_id, made.episode_id) == (None, world.elv.id, None)


@pytest.mark.parametrize("case", ["notice", "restored", "monitoring", "no_lines", "bad_unit", "blank", "with_source"])
async def test_a_refused_request_stores_neither_report(api, db, world, kinds, case):
    status, code, body = 422, "source_not_eligible", None
    attached = await attach(db)
    if case == "notice":
        body = fb(world, kinds, "STOPPED", start_h=4, stop_notice_only=True, participants=[])
    elif case == "restored":
        body = fb(world, kinds, "RESTORED", start_h=4, end_h=3)
    elif case == "monitoring":
        body = topic_body(world, kinds, report_type_id=kinds["MONITORING"].id,
                          participants=[{"user_id": world.ali.id, "minutes": 5}])
    else:
        body = topic_body(world, kinds)
        if case == "no_lines":
            attached, code = attached | {"part_lines": []}, "part_lines_required"
        elif case == "bad_unit":
            attached["part_lines"][0]["unit_id"], code = 999999, "unit_not_found"
        elif case == "blank":
            attached, code = attached | {"description": "  "}, "invalid_description"
        else:
            body["source_report_id"] = 1
    r = await api.post("/reports", "ali", json=body | {"attached_request": attached})
    assert r.status_code == status, r.text
    detail_ = r.json()["detail"]
    assert (detail_["code"] if isinstance(detail_, dict) else detail_) == code
    if case in ("no_lines", "bad_unit", "blank"):
        assert detail_["in_request"] is True
    assert await count(db) == 0
    assert (await db.execute(select(func.count()).select_from(m.FailureEpisode))).scalar_one() == 0


async def test_the_draft_keeps_a_pending_request(api, db, world, kinds):
    payload = {"description": "x", "attached_request": await attach(db)}
    r = await api.post("/reports/drafts", "ali", json={"payload": payload})
    assert r.status_code == 201, r.text
    assert r.json()["payload"]["attached_request"]["description"] == "درخواست"


async def test_a_colleague_learns_only_the_day_of_a_request(api, db, world, kinds):
    opened = await work_stop(api, world, kinds, who="exp")
    made = (await request(api, db, world, "exp")).json()
    stored = (await db.get(m.Report, made["id"])).event_datetime.replace(tzinfo=timezone.utc)
    day = day_mark(stored)
    for who, shown, date_only in (("ali", day, True), ("exp", stored, False), ("boss", stored, False)):
        seen = await detail(api, made, who)
        assert datetime.fromisoformat(seen["event_datetime"]).replace(tzinfo=timezone.utc) == shown
        assert seen["time_unknown"] is date_only
    # every other way to the same report gives the same day
    for path in (f"/reports?equipment_id={world.e1.id}", f"/failure-summary/episodes/{opened['episode_id']}"):
        r = await api.get(path, "ali")
        assert r.status_code == 200, r.text
        rows = r.json().get("items") or r.json()["reports"]
        row = next(x for x in rows if x["id"] == made["id"])
        assert datetime.fromisoformat(row["event_datetime"]).replace(tzinfo=timezone.utc) == day and row["time_unknown"]


async def test_filters_order_and_cursor_cannot_recover_the_clock_time(api, db, world, kinds):
    first = (await request(api, db, world, "exp")).json()
    second = (await request(api, db, world, "exp")).json()
    day = day_mark(datetime.now(timezone.utc))
    # two requests of one day, moved to 09:00 and 07:00 of it: a USER must not be able to tell which came first in time
    for made, hours in ((first, 1), (second, -1)):
        (await db.get(m.Report, made["id"])).event_datetime = day + timedelta(hours=hours)
    await db.commit()

    async def ids(who, **params):
        r = await api.get("/reports", who, params=params)
        assert r.status_code == 200, r.text
        return [x["id"] for x in r.json()["items"]], r.json()["next_cursor"]

    probe = (day + timedelta(minutes=30)).isoformat()
    assert (await ids("ali", date_from=probe))[0] == []
    assert sorted((await ids("ali", date_to=probe))[0]) == [first["id"], second["id"]]
    assert (await ids("boss", date_from=probe))[0] == [first["id"]]  # the manager filters by the real time
    assert (await ids("ali"))[0] == [second["id"], first["id"]]  # same day: by id only
    assert (await ids("boss"))[0] == [first["id"], second["id"]]
    page, cursor = await ids("ali", limit=1)
    assert datetime.fromisoformat(json.loads(base64.urlsafe_b64decode(cursor))["v"]).replace(tzinfo=timezone.utc) == day
    assert page + (await ids("ali", limit=1, cursor=cursor))[0] == [second["id"], first["id"]]
    ascending, cursor = await ids("ali", limit=1, order="asc")
    assert ascending + (await ids("ali", limit=1, order="asc", cursor=cursor))[0] == [first["id"], second["id"]]


async def test_the_episode_page_orders_a_colleagues_request_by_its_day(api, db, world, kinds):
    opened = await work_stop(api, world, kinds, who="exp")
    made = (await request(api, db, world, "exp")).json()
    day = day_mark(datetime.now(timezone.utc))
    work = await db.get(m.Report, opened["id"])  # both ends: the clock of the run must not decide the interval
    work.event_datetime, work.ended_at = day + timedelta(minutes=30), day + timedelta(minutes=45)
    (await db.get(m.Report, made["id"])).event_datetime = day + timedelta(hours=1)
    await db.commit()
    for who, order in (("boss", [opened["id"], made["id"]]), ("ali", [made["id"], opened["id"]])):
        r = await api.get(f"/failure-summary/episodes/{opened['episode_id']}", who)
        assert [x["id"] for x in r.json()["reports"]] == order, who


async def test_a_retry_never_claims_a_request_made_later_from_the_button(api, db, world, kinds):
    body = topic_body(world, kinds, client_request_id="plain-key-1")
    base = (await api.post("/reports", "ali", json=body)).json()
    assert (await from_source(api, db, world, base)).status_code == 201
    again = await api.post("/reports", "ali", json=body)
    assert again.status_code == 200 and again.json()["attached_request"] is None


async def test_a_topic_request_never_joins_another_groups_stop(api, db, world, kinds):
    await open_stop(api, world, kinds)
    # the equipment moves while its stop is open: the stop stays with the old group
    await db.execute(update(m.Equipment).where(m.Equipment.id == world.e1.id).values(group_id=world.door.id))
    await db.commit()
    r = await api.post("/reports", "boss", json=topic_body(world, kinds, attached_request=await attach(db)))
    assert r.status_code == 201, r.text
    made = await db.get(m.Report, r.json()["attached_request"]["id"])
    assert (made.group_id, made.episode_id, made.episode_role) == (world.door.id, None, None)


async def test_sqlite_keeps_the_last_instant_before_midnight_on_its_day(db, world, kinds, api):
    made = (await request(api, db, world, "exp")).json()
    stored = datetime(2026, 5, 3, 20, 29, 59, 999500, tzinfo=timezone.utc)  # Tehran midnight is 20:30 UTC
    (await db.get(m.Report, made["id"])).event_datetime = stored
    await db.commit()
    value = (await db.execute(select(_sql_day_mark(m.Report.event_datetime)).where(m.Report.id == made["id"]))).scalar_one()
    assert value.replace(tzinfo=timezone.utc) == day_mark(stored)
