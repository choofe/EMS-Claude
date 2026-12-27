"""redesign-parts-episode through the real routers (SQLite): a material request joins the open stop of the equipment it
names, and is no work session there. Locks and the migration: tests/postgres/test_parts_episode_pg.py."""
from datetime import timedelta

import pytest
from sqlalchemy import select

import app.models as m
from tests import factories as f
from tests.test_failure_episodes import NOW, fb, kinds, open_stop  # noqa: F401  (fixture)

pytestmark = pytest.mark.asyncio


def ago(hours):
    return (NOW() - timedelta(hours=hours)).isoformat()


async def request(api, db, world, who="ali", **over):
    rt = await f.system_type(db, "MATERIAL_REQUEST")
    unit = (await db.execute(select(m.Unit))).scalars().first()
    if unit is None:
        unit = m.Unit(name="عدد", name_key="عدد")
        db.add(unit)
    await db.commit()
    data = {"equipment_id": world.e1.id, "report_type_id": rt.id, "event_datetime": ago(1), "description": "نیاز به رله",
            "part_lines": [{"other_name": "رله", "unit_id": unit.id, "quantity": "1"}]}
    data.update(over)
    return await api.post("/reports", who, json=data)


async def summary(api, stop, who="boss"):
    r = await api.get(f"/failure-summary/episodes/{stop['episode_id']}", who)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_request_joins_the_open_stop_whatever_times_are_sent(api, db, world, kinds):
    stop = await open_stop(api, world, kinds, start_h=4)
    r = await request(api, db, world, event_datetime=ago(30))  # before the stop began: times are ignored
    assert r.status_code == 201, r.text
    assert r.json()["episode_id"] == stop["episode_id"] and r.json()["episode_role"] == "REQUEST"
    out = await summary(api, stop)
    assert [x["episode_role"] for x in out["reports"]] == ["OPEN", "REQUEST"] and out["is_open"] is True
    detail = (await api.get(f"/reports/{r.json()['id']}", "ali")).json()
    assert detail["failure"] is None  # it did nothing to the stop


async def test_no_link_without_an_open_stop_or_without_the_equipment(api, db, world, kinds):
    before = await request(api, db, world)
    assert before.status_code == 201 and before.json()["episode_id"] is None
    stop = await open_stop(api, world, kinds)
    general = await request(api, db, world, equipment_id=None, group_id=world.elv.id)
    assert general.status_code == 201 and general.json()["episode_id"] is None
    assert [x["episode_role"] for x in (await summary(api, stop))["reports"]] == ["OPEN"]


async def test_the_button_is_refused_when_that_stop_is_no_longer_open(api, db, world, kinds):
    stop = await open_stop(api, world, kinds)
    ok = await request(api, db, world, expected_episode_id=stop["episode_id"], client_request_id="request-key-1")
    assert ok.status_code == 201 and ok.json()["episode_id"] == stop["episode_id"], ok.text
    closed = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", expected=stop["episode_id"], start_h=2, end_h=0.5))
    assert closed.status_code == 201, closed.text
    retry = await request(api, db, world, expected_episode_id=stop["episode_id"], client_request_id="request-key-1")
    assert retry.status_code == 200 and retry.json()["id"] == ok.json()["id"]  # a retry is not a state conflict
    late = await request(api, db, world, expected_episode_id=stop["episode_id"])
    assert late.status_code == 409 and late.json()["detail"]["code"] == "failure_state_changed"
    assert (await request(api, db, world)).json()["episode_id"] is None


async def test_an_expected_stop_belongs_only_to_a_request_naming_the_equipment(api, db, world, kinds):
    stop = await open_stop(api, world, kinds)
    for over in ({"equipment_id": None, "group_id": world.elv.id}, {"report_type_id": kinds["TOPIC"].id}):
        r = await request(api, db, world, expected_episode_id=stop["episode_id"], **over)
        assert r.status_code == 422 and r.json()["detail"] == "failure_outcome_not_allowed", r.text


async def test_the_server_dates_a_material_request(api, db, world):
    for over in ({"event_datetime": ago(30), "ended_at": ago(29)}, {"event_datetime": ago(-48)}, {"time_unknown": True}):
        r = await request(api, db, world, **over)
        assert r.status_code == 201, r.text
        out = r.json()
        assert out["event_datetime"] == out["created_at"] and out["ended_at"] is None and out["time_unknown"] is False


async def test_a_request_does_not_bound_the_restore(api, db, world, kinds):
    stop = await open_stop(api, world, kinds, start_h=6)
    assert (await request(api, db, world)).status_code == 201  # dated now, after the end of the restore below
    done = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", expected=stop["episode_id"], start_h=3, end_h=0.5))
    assert done.status_code == 201, done.text


async def test_a_request_does_not_block_a_correction(api, db, world, kinds):
    stop = await open_stop(api, world, kinds, start_h=6)
    assert (await request(api, db, world)).status_code == 201
    done = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", expected=stop["episode_id"], start_h=3, end_h=2))
    assert done.status_code == 201, done.text
    seen = (await api.get(f"/failure-episodes/{stop['episode_id']}", "boss")).json()
    r = await api.post(f"/failure-episodes/{stop['episode_id']}/corrections", "boss",
                       json={"expected_updated_at": seen["updated_at"], "reason": "پایان دقیق‌تر", "ended_at": ago(1)})
    assert r.status_code == 200, r.text  # the request, dated after the new end, does not count


async def test_a_colleagues_request_does_not_hide_the_person_minutes(api, db, world, kinds):
    stop = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", start_h=4, end_h=3))
    assert stop.status_code == 201
    other = await request(api, db, world, who="boss")
    assert other.status_code == 201, other.text
    mine = await summary(api, stop.json(), "ali")  # USER: the colleague's request is restricted, but holds no work
    assert mine["reports_complete"] is True and mine["person_minutes_total"] == 60
