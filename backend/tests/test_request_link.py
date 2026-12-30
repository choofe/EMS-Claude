"""redesign-request-link through the real routers (SQLite): which report a material request may be made from, what it takes
from it, and who sees the link. Locks, the constraint and the migration: tests/postgres/test_request_link_pg.py."""
import pytest
import pytest_asyncio
from sqlalchemy import select

import app.models as m
from tests import factories as f
from tests.test_failure_episodes import fb, kinds, open_stop  # noqa: F401  (fixture)
from tests.test_parts_episode import ago, request

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(autouse=True)
async def request_type(db, world):
    await f.system_type(db, "MATERIAL_REQUEST")  # seeded by the migrations in a real database
    await db.commit()


async def work_stop(api, world, kinds, who="ali", **over):
    r = await api.post("/reports", who, json=fb(world, kinds, "STOPPED", start_h=4, end_h=3, **over))
    assert r.status_code == 201, r.text
    return r.json()


async def topic(api, world, kinds, who="ali", **over):
    data = {"equipment_id": world.e1.id, "report_type_id": kinds["TOPIC"].id, "event_datetime": ago(1),
            "description": "موضوع"} | over
    r = await api.post("/reports", who, json=data)
    assert r.status_code == 201, r.text
    return r.json()


async def from_source(api, db, world, source, who="ali", **over):
    """As the form sends it: the source only, equipment and group left to the server."""
    return await request(api, db, world, who, **({"equipment_id": None, "source_report_id": source["id"]} | over))


async def detail(api, report, who="ali"):
    r = await api.get(f"/reports/{report['id']}", who)
    assert r.status_code == 200, r.text
    return r.json()


def refused(r, status, code):
    assert r.status_code == status and r.json()["detail"] == code, r.text


async def test_a_request_from_stop_work_takes_its_equipment_and_stop_and_links_both_ways(api, db, world, kinds):
    opened = await work_stop(api, world, kinds)
    assert (await detail(api, opened))["can_request"] is True
    r = await from_source(api, db, world, opened, who="exp")  # a colleague's report may be the source
    assert r.status_code == 201, r.text
    made = r.json()
    assert (made["source_report_id"], made["equipment_id"], made["group_id"]) == (opened["id"], world.e1.id, world.elv.id)
    assert (made["episode_id"], made["episode_role"], made["followup_requested"]) == (opened["episode_id"], "REQUEST", True)
    seen = await detail(api, opened)
    [linked] = seen["requests"]
    assert (linked["id"], linked["report_number"], linked["followup_done"]) == (made["id"], made["report_number"], False)
    assert linked["creator"] == (await detail(api, made))["creator"]
    assert linked["event_datetime"][11:16] == "04:30"  # the day only: 08:00 Asia/Tehran
    assert [line["quantity"] for line in linked["part_lines"]] == [line["quantity"] for line in (await detail(api, made))["part_lines"]]
    assert linked["part_lines"]
    back = await detail(api, made)
    assert back["source"] == {"id": opened["id"], "report_number": opened["report_number"]}
    assert back["can_request"] is False  # a request is never a source
    refused(await from_source(api, db, world, made), 422, "source_not_eligible")
    second = await from_source(api, db, world, opened)  # no limit per source
    assert second.status_code == 201 and len((await detail(api, opened))["requests"]) == 2


async def test_a_work_session_is_a_source_until_the_stop_closes(api, db, world, kinds):
    opened = await work_stop(api, world, kinds)
    session = (await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", expected=opened["episode_id"],
                                                         start_h=3, end_h=2)))
    assert session.status_code == 201, session.text
    session = session.json()
    ok = await from_source(api, db, world, session, client_request_id="linked-key-1")
    assert ok.status_code == 201, ok.text
    closing = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", expected=opened["episode_id"],
                                                        start_h=2, end_h=1))
    assert closing.status_code == 201, closing.text
    retry = await from_source(api, db, world, session, client_request_id="linked-key-1")
    assert retry.status_code == 200 and retry.json()["id"] == ok.json()["id"]
    assert retry.json()["source_report_id"] == session["id"]
    for source in (opened, session):
        refused(await from_source(api, db, world, source), 409, "source_stop_closed")
        assert (await detail(api, source))["can_request"] is False
    refused(await from_source(api, db, world, closing.json()), 422, "source_not_eligible")


async def test_what_is_never_a_source(api, db, world, kinds):
    notice = await open_stop(api, world, kinds)
    monitoring = await api.post("/reports", "ali", json={
        "equipment_id": world.e1.id, "report_type_id": kinds["MONITORING"].id, "event_datetime": ago(72),
        "description": "پایش", "participants": [{"user_id": world.ali.id, "minutes": 5}]})
    assert monitoring.status_code == 201, monitoring.text
    for source in (notice, monitoring.json()):
        refused(await from_source(api, db, world, source), 422, "source_not_eligible")
        assert (await detail(api, source))["can_request"] is False


async def test_an_instant_fix_is_never_a_source(api, db, world, kinds):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=2, end_h=1))
    assert r.status_code == 201 and r.json()["episode_role"] == "INSTANT", r.text
    refused(await from_source(api, db, world, r.json()), 422, "source_not_eligible")


async def test_a_topic_source_with_and_without_equipment(api, db, world, kinds):
    general = await topic(api, world, kinds, equipment_id=None, group_id=world.elv.id)
    r = await from_source(api, db, world, general)
    assert r.status_code == 201, r.text
    assert (r.json()["equipment_id"], r.json()["group_id"], r.json()["episode_id"]) == (None, world.elv.id, None)
    on_equipment = await topic(api, world, kinds)
    stop = await open_stop(api, world, kinds)
    linked = await from_source(api, db, world, on_equipment)  # the ordinary rule: an open stop is joined
    assert linked.json()["episode_id"] == stop["episode_id"] and linked.json()["episode_role"] == "REQUEST"


async def test_the_client_may_not_contradict_the_source_or_use_it_on_another_kind(api, db, world, kinds):
    source = await topic(api, world, kinds)
    for over in ({"equipment_id": world.d1.id}, {"group_id": world.door.id}, {"expected_episode_id": 1}):
        refused(await from_source(api, db, world, source, **over), 422, "source_mismatch")
    refused(await from_source(api, db, world, source, report_type_id=kinds["TOPIC"].id, part_lines=[]),
            422, "source_not_allowed")
    same = await from_source(api, db, world, source, equipment_id=world.e1.id, group_id=world.elv.id)
    assert same.status_code == 201, same.text


async def test_another_groups_source_is_missing_and_auditor_is_not_offered(api, db, world, kinds):
    source = await topic(api, world, kinds)
    refused(await from_source(api, db, world, {"id": 999_999}), 404, "source_report_not_found")
    refused(await from_source(api, db, world, source, who="omid"), 404, "source_report_not_found")
    assert (await detail(api, source, "aud"))["can_request"] is False


async def test_after_a_move_the_source_group_still_files_and_the_new_group_does_not(api, db, world, kinds):
    source = await topic(api, world, kinds)
    equipment = await db.get(m.Equipment, world.e1.id)
    equipment.group_id = world.door.id
    await db.commit()
    refused(await from_source(api, db, world, source, who="omid"), 404, "source_report_not_found")
    r = await from_source(api, db, world, source)
    assert r.status_code == 201, r.text
    assert (r.json()["group_id"], r.json()["equipment_id"]) == (world.elv.id, world.e1.id)


async def test_an_inactive_equipment_takes_no_linked_request(api, db, world, kinds):
    source = await topic(api, world, kinds)
    (await db.get(m.Equipment, world.e1.id)).is_active = False
    await db.commit()
    refused(await from_source(api, db, world, source), 409, "equipment_inactive")
    assert (await detail(api, source))["can_request"] is False


async def test_a_deleted_report_is_neither_a_source_nor_a_shown_link(api, db, world, kinds):
    source = await topic(api, world, kinds)
    made = (await from_source(api, db, world, source)).json()
    (await db.get(m.Report, made["id"])).is_active = False  # soft delete has no API yet (7e)
    await db.commit()
    assert (await detail(api, source))["requests"] == []
    (await db.get(m.Report, source["id"])).is_active = False
    await db.commit()
    refused(await from_source(api, db, world, source), 404, "source_report_not_found")


async def test_a_draft_keeps_the_source_and_the_link_is_audited(api, db, world, kinds):
    source = await topic(api, world, kinds)
    draft = await api.post("/reports/drafts", "ali", json={"payload": {"source_report_id": source["id"]}})
    assert draft.status_code == 201 and draft.json()["payload"]["source_report_id"] == source["id"], draft.text
    made = (await from_source(api, db, world, source, draft_id=draft.json()["id"])).json()
    audit = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "report.create",
                                                       m.AuditLog.entity_id == made["id"]))).scalar_one()
    assert audit.metadata_json["source_report_id"] == source["id"]


async def test_a_deactivated_source_group_takes_no_request(api, db, world, kinds):
    source = await topic(api, world, kinds)
    (await db.get(m.Equipment, world.e1.id)).group_id = world.door.id
    (await db.get(m.Group, world.elv.id)).is_active = False
    await db.commit()
    refused(await from_source(api, db, world, source), 409, "group_inactive")
    assert (await detail(api, source))["can_request"] is False


async def test_a_request_from_a_moved_topic_does_not_join_the_new_groups_stop(api, db, world, kinds):
    source = await topic(api, world, kinds)
    (await db.get(m.Equipment, world.e1.id)).group_id = world.door.id
    await db.commit()
    stop = await api.post("/reports", "omid", json=fb(world, kinds, "STOPPED", people=False))
    assert stop.status_code == 201, stop.text
    r = await from_source(api, db, world, source)
    assert r.status_code == 201, r.text
    assert (r.json()["episode_id"], r.json()["episode_role"]) == (None, None)


async def test_a_direct_request_on_moved_equipment_does_not_join_the_old_groups_stop(api, db, world, kinds):
    opened = await work_stop(api, world, kinds)
    (await db.get(m.Equipment, world.e1.id)).group_id = world.door.id
    await db.commit()
    named = await request(api, db, world, "omid", expected_episode_id=opened["episode_id"])
    assert named.status_code == 409, named.text  # and the other group's stop is not named either
    assert named.json()["detail"] == {"code": "failure_state_changed", "open_episode_id": None}
    plain = await request(api, db, world, "omid")
    assert plain.status_code == 201, plain.text
    assert (plain.json()["episode_id"], plain.json()["episode_role"]) == (None, None)


async def test_a_stop_lists_every_request_with_its_lines_and_the_report_names_its_stop(api, db, world, kinds):
    await f.user(db, "reza2", "USER", [world.elv])
    await f.user(db, "outsider", "USER", [world.door])
    await db.commit()
    opened = await work_stop(api, world, kinds)
    url = f"/failure-summary/episodes/{opened['episode_id']}/requests"
    assert (await api.get(url, "ali")).json() == []
    colleague = await detail(api, opened, "reza2")
    assert colleague["can_request"] is True and colleague["failure"]["episode_id"] == opened["episode_id"]
    made = [(await from_source(api, db, world, opened, who=who)).json() for who in ("ali", "reza2")]
    seen = (await api.get(url, "reza2")).json()  # a colleague's request comes with its lines
    assert [q["id"] for q in seen] == [r["id"] for r in made]
    assert all(q["part_lines"] and q["followup_done"] is False for q in seen)
    assert set(seen[0]) == {"id", "report_number", "followup_done", "creator", "part_lines"}  # no time, no people
    refused(await api.get(url, "outsider"), 404, "episode_not_found")
