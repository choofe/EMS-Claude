"""redesign-lists: failure-type / restore-action lists (management API, read scope, rename, delete) and the chips of
a failure episode (rules per episode role, limits, audit). SQLite through the real routers; concurrency and the
migration are proven on PostgreSQL in tests/postgres/test_episode_lists_pg.py."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import app.models as m
from tests import factories as f
from tests.test_failure_episodes import episodes, fb

pytestmark = pytest.mark.asyncio
LISTS = [("failure-types", "failure_type"), ("restore-actions", "restore_action")]


@pytest_asyncio.fixture
async def kinds(db, world):
    out = {c: await f.system_type(db, c) for c in ("FAILURE", "MONITORING", "TOPIC")}
    out["cause"] = await f.failure_type(db, "خرابی قطعه")
    out["action"] = await f.restore_action(db, "تعویض قطعه")
    out["cause2"] = await f.failure_type(db, "خارج شدن از تنظیم")
    out["cause3"] = await f.failure_type(db, "نشتی")
    out["cause4"] = await f.failure_type(db, "سر و صدا")
    await db.commit()
    return out


def ids(*items):
    return [{"item_id": i.id} for i in items]


def with_tags(body, causes=None, actions=None):
    body = dict(body)  # never change the caller's body: tests reuse it
    body["failure_causes"] = causes if causes is not None else body["failure_causes"]
    body["restore_actions"] = actions if actions is not None else body["restore_actions"]
    return body


# ---------------------------------------------------------------- management API, both lists
@pytest.mark.parametrize("path,entity", LISTS)
async def test_manage_create_rename_deactivate_delete_with_audit(api, db, world, path, entity):
    r = await api.post(f"/{path}", "boss", json={"name": "  خرابی   قطعه "})
    assert r.status_code == 201 and r.json()["name"] == "خرابی قطعه" and r.json()["group_id"] is None and r.json()["usage_count"] == 0
    item_id = r.json()["id"]
    # the name key folds spaces, ZWNJ, Arabic yeh/kaf: the same word typed differently is a duplicate (also when inactive)
    assert (await api.post(f"/{path}", "boss", json={"name": "خرابي\u200c قطعه"})).json()["detail"] == "list_item_name_taken"
    assert (await api.post(f"/{path}/{item_id}/deactivate", "boss")).json()["is_active"] is False
    assert (await api.post(f"/{path}", "boss", json={"name": "خرابی قطعه"})).status_code == 409
    ren = await api.patch(f"/{path}/{item_id}", "boss", json={"name": "خرابی قطعه مکانیکی"})
    assert ren.status_code == 200 and ren.json()["name"] == "خرابی قطعه مکانیکی"
    other = (await api.post(f"/{path}", "boss", json={"name": "دیگر"})).json()["id"]
    clash = await api.patch(f"/{path}/{other}", "boss", json={"name": "خرابی قطعه مکانیکی"})
    assert clash.status_code == 409 and clash.json()["detail"] == "list_item_name_taken"
    assert (await api.patch(f"/{path}/{other}", "boss", json={"name": "دیگر"})).status_code == 200  # same name: no change
    assert (await api.delete(f"/{path}/{other}", "boss")).status_code == 204
    assert (await api.delete(f"/{path}/{other}", "boss")).status_code == 404
    acts = [a.action for a in (await db.execute(select(m.AuditLog).where(m.AuditLog.entity_type == entity).order_by(m.AuditLog.id))).scalars()]
    assert acts == [f"{entity}.create", f"{entity}.deactivate", f"{entity}.rename", f"{entity}.create", f"{entity}.delete"]
    rename_row = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == f"{entity}.rename"))).scalar_one()
    assert rename_row.metadata_json == {"old_name": "خرابی قطعه", "new_name": "خرابی قطعه مکانیکی", "usage_count": 0}


@pytest.mark.parametrize("path,entity", LISTS)
async def test_validation_and_group_fixed_at_creation(api, world, path, entity):
    assert (await api.post(f"/{path}", "boss", json={"name": "x" * 51})).json()["detail"] == "invalid_name"
    assert (await api.post(f"/{path}", "boss", json={"name": "   "})).status_code == 422
    assert (await api.post(f"/{path}", "boss", json={"name": "الف", "group_id": 9999})).json()["detail"] == "group_not_found"
    r = await api.post(f"/{path}", "boss", json={"name": "الف", "group_id": world.elv.id})
    assert r.json()["group_id"] == world.elv.id
    assert (await api.patch(f"/{path}/{r.json()['id']}", "boss", json={"name": "ب", "group_id": world.door.id})).status_code == 422  # group is immutable


@pytest.mark.parametrize("path,entity", LISTS)
async def test_others_cannot_write_and_read_scope(api, world, path, entity):
    g = (await api.post(f"/{path}", "boss", json={"name": "الف", "group_id": world.elv.id})).json()["id"]
    d = (await api.post(f"/{path}", "boss", json={"name": "ب", "group_id": world.door.id})).json()["id"]
    a = (await api.post(f"/{path}", "boss", json={"name": "ج"})).json()["id"]
    await api.post(f"/{path}/{a}/deactivate", "boss")
    # an EXPERT writes the failure types of his own group (see the tests below), never restore actions
    for who in ("ali", "aud", "omid", *(["exp"] if path == "restore-actions" else [])):
        assert (await api.post(f"/{path}", who, json={"name": "هک"})).status_code == 403
        assert (await api.patch(f"/{path}/{g}", who, json={"name": "هک"})).status_code == 403
        assert (await api.post(f"/{path}/{g}/deactivate", who)).status_code == 403
        assert (await api.delete(f"/{path}/{g}", who)).status_code == 403
    names = lambda r: sorted(i["name"] for i in r.json())  # noqa: E731
    assert names(await api.get(f"/{path}", "ali")) == ["الف"]                 # his group's item; not the other group's, not the inactive one
    assert names(await api.get(f"/{path}", "omid")) == ["ب"]
    assert names(await api.get(f"/{path}", "aud")) == ["الف", "ب"]            # organisation-wide read
    assert names(await api.get(f"/{path}?include_inactive=true", "ali")) == ["الف"]  # inactive items: managers only
    full = await api.get(f"/{path}?include_inactive=true", "boss")
    assert names(full) == ["الف", "ب", "ج"] and all(i["usage_count"] == 0 for i in full.json())
    assert all(i["usage_count"] is None for i in (await api.get(f"/{path}", "ali")).json())
    assert names(await api.get(f"/{path}?group_id={world.elv.id}", "boss")) == ["الف"]
    assert (await api.get(f"/{path}")).status_code == 401


async def test_expert_manages_failure_types_of_his_own_group(api, db, world):
    r = await api.post("/failure-types", "exp", json={"name": "الف", "group_id": world.elv.id})
    assert r.status_code == 201
    url = f"/failure-types/{r.json()['id']}"
    assert (await api.patch(url, "exp", json={"name": "ب"})).status_code == 200
    assert (await api.post(f"{url}/deactivate", "exp")).status_code == 200
    seen = (await api.get("/failure-types?include_inactive=true", "exp")).json()
    assert [(i["name"], i["is_active"], i["usage_count"]) for i in seen] == [("ب", False, 0)]
    assert (await api.post(f"{url}/activate", "exp")).status_code == 200
    assert (await api.delete(url, "exp")).status_code == 204
    actors = {a.actor_id for a in (await db.execute(select(m.AuditLog).where(m.AuditLog.entity_type == "failure_type"))).scalars()}
    assert actors == {world.exp.id}


async def test_expert_cannot_touch_all_groups_or_other_groups_items(api, db, world):
    make = lambda name, gid: api.post("/failure-types", "boss", json={"name": name, "group_id": gid})  # noqa: E731
    general = (await make("مشترک", None)).json()["id"]
    other = (await make("درب", world.door.id)).json()["id"]
    for gid in (None, world.door.id, 9999):
        r = await api.post("/failure-types", "exp", json={"name": "هک", "group_id": gid})
        assert r.status_code == 403 and r.json()["detail"] == "forbidden"
    for item_id, status in ((general, 403), (other, 404)):
        url = f"/failure-types/{item_id}"
        assert (await api.patch(url, "exp", json={"name": "هک"})).status_code == status
        assert (await api.post(f"{url}/deactivate", "exp")).status_code == status
        assert (await api.post(f"{url}/activate", "exp")).status_code == status
        assert (await api.delete(url, "exp")).status_code == status
    left = (await api.get("/failure-types?include_inactive=true", "boss")).json()
    assert sorted((i["name"], i["is_active"]) for i in left) == [("درب", True), ("مشترک", True)]
    await api.post(f"/failure-types/{general}/deactivate", "boss")
    await api.post(f"/failure-types/{other}/deactivate", "boss")
    assert (await api.get("/failure-types?include_inactive=true", "exp")).json() == []  # inactive: only what he may write
    await api.post(f"/failure-types/{general}/activate", "boss")
    assert [i["usage_count"] for i in (await api.get("/failure-types", "exp")).json()] == [None]


@pytest.mark.parametrize("path,entity", LISTS)
async def test_names_are_unique_per_group_and_against_common_items(api, world, path, entity):
    make = lambda name, gid: api.post(f"/{path}", "boss", json={"name": name, "group_id": gid})  # noqa: E731
    first = await make("کنتاکتور", world.elv.id)
    second = await make("کنتاکتور", world.door.id)
    assert first.status_code == 201 and second.status_code == 201  # two groups, one name
    assert (await make("کنتاکتور", world.elv.id)).status_code == 409
    assert (await make("کنتاکتور", None)).status_code == 409  # a common item may repeat no group's name
    assert (await make("رله", None)).status_code == 201
    assert (await make("رله", world.door.id)).status_code == 409  # nor may a group item repeat a common one
    other = (await make("فیوز", world.elv.id)).json()["id"]
    for name, status in (("کنتاکتور", 409), ("رله", 409), ("فیوز ", 200)):
        assert (await api.patch(f"/{path}/{other}", "boss", json={"name": name})).status_code == status


# ---------------------------------------------------------------- chips on the four situations
async def test_open_needs_a_cause_and_only_a_cause(api, db, world, kinds):
    none = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=[]))
    assert none.status_code == 422 and none.json()["detail"] == "failure_cause_required"
    act = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), actions=ids(kinds["action"])))
    assert act.status_code == 422 and act.json()["detail"]["code"] == "failure_tags_not_allowed" and act.json()["detail"]["kind"] == "ACTION"
    ok = await api.post("/reports", "ali", json=fb(world, kinds, people=False))
    assert ok.status_code == 201
    tags = (await db.execute(select(m.EpisodeTag))).scalars().all()
    assert [(t.kind, t.position, t.failure_type_id) for t in tags] == [("CAUSE", 1, kinds["cause"].id)]


async def test_session_carries_no_chips_and_restore_needs_an_action(api, db, world, kinds):
    first = (await api.post("/reports", "ali", json=fb(world, kinds, people=False))).json()
    ep = first["episode_id"]
    sess = fb(world, kinds, "STOPPED", ep, start_h=2, end_h=1)
    assert (await api.post("/reports", "ali", json=with_tags(sess, causes=ids(kinds["cause"])))).json()["detail"]["code"] == "failure_tags_not_allowed"
    assert (await api.post("/reports", "ali", json=with_tags(sess, actions=ids(kinds["action"])))).json()["detail"]["code"] == "failure_tags_not_allowed"
    assert (await api.post("/reports", "ali", json=sess)).status_code == 201
    res = fb(world, kinds, "RESTORED", ep, start_h=2, end_h=1)
    assert (await api.post("/reports", "ali", json=with_tags(res, actions=[]))).json()["detail"] == "restore_action_required"
    assert (await api.post("/reports", "ali", json=with_tags(res, causes=ids(kinds["cause"])))).json()["detail"]["code"] == "failure_tags_not_allowed"  # the cause is already on the episode
    assert (await api.post("/reports", "ali", json=res)).status_code == 201
    kinds_pos = sorted((t.kind, t.position) for t in (await db.execute(select(m.EpisodeTag))).scalars())
    assert kinds_pos == [("ACTION", 1), ("CAUSE", 1)]
    (e,) = await episodes(db)
    assert e.ended_at is not None


async def test_instant_fix_needs_both(api, db, world, kinds):
    body = fb(world, kinds, "RESTORED", None, start_h=2, end_h=1)
    assert (await api.post("/reports", "ali", json=with_tags(body, causes=[]))).json()["detail"] == "failure_cause_required"
    assert (await api.post("/reports", "ali", json=with_tags(body, actions=[]))).json()["detail"] == "restore_action_required"
    assert (await api.post("/reports", "ali", json=body)).status_code == 201
    assert sorted(t.kind for t in (await db.execute(select(m.EpisodeTag))).scalars()) == ["ACTION", "CAUSE"]


# ---------------------------------------------------------------- the chip rules
async def test_up_to_three_chips_first_is_main_other_text_allowed(api, db, world, kinds):
    body = with_tags(fb(world, kinds, people=False), causes=[{"item_id": kinds["cause2"].id}, {"other_text": "  خرابی   رولر هندریل "}, {"item_id": kinds["cause"].id}])
    r = await api.post("/reports", "ali", json=body)
    assert r.status_code == 201, r.text
    rows = (await db.execute(select(m.EpisodeTag).order_by(m.EpisodeTag.position))).scalars().all()
    assert [(t.position, t.failure_type_id, t.other_text) for t in rows] == [(1, kinds["cause2"].id, None), (2, None, "خرابی رولر هندریل"), (3, kinds["cause"].id, None)]
    audit = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.open"))).scalar_one()
    assert audit.metadata_json["causes"] == [{"item_id": kinds["cause2"].id}, {"text": "خرابی رولر هندریل"}, {"item_id": kinds["cause"].id}]


async def test_three_others_are_fine_a_fourth_chip_is_refused(api, world, kinds):
    three = with_tags(fb(world, kinds, people=False), causes=[{"other_text": "الف"}, {"other_text": "ب"}, {"other_text": "ج"}])
    four = with_tags(fb(world, kinds, people=False), causes=ids(kinds["cause"], kinds["cause2"], kinds["cause3"], kinds["cause4"]))
    r = await api.post("/reports", "ali", json=four)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_tags"
    assert (await api.post("/reports", "ali", json=three)).status_code == 201


@pytest.mark.parametrize("bad,code", [
    ([{"item_id": 1, "other_text": "x"}], None), ([{}], None),   # exactly one of the two (schema-level 422)
    ([{"other_text": "x" * 51}], "invalid_tag_text"), ([{"other_text": "   "}], "invalid_tag_text"),
    ([{"other_text": "الف"}, {"other_text": " الف "}], "tag_duplicate"),
])
async def test_malformed_chips(api, world, kinds, bad, code):
    r = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=bad))
    assert r.status_code == 422
    if code:
        assert r.json()["detail"] == code or r.json()["detail"]["code"] == code


async def test_same_item_twice_is_a_duplicate(api, world, kinds):
    r = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=ids(kinds["cause"], kinds["cause"])))
    assert r.json()["detail"]["code"] == "tag_duplicate"


async def test_unavailable_items_are_refused_and_nothing_is_written(api, db, world, kinds):
    inactive = await f.failure_type(db, "غیرفعال", active=False)
    other_group = await f.failure_type(db, "مخصوص درب", group=world.door)
    mine = await f.failure_type(db, "مخصوص آسانسور", group=world.elv)
    wrong_list = kinds["action"]  # a restore-action id offered as a cause: the id space of the OTHER list
    await db.commit()
    for bad in (inactive, other_group):
        r = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=ids(kinds["cause"], bad)))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "tag_item_unavailable" and r.json()["detail"]["item_ids"] == [bad.id]
    missing = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=[{"item_id": 99999}]))
    assert missing.json()["detail"]["code"] == "tag_item_unavailable"
    assert wrong_list.id  # (ids of the two lists overlap by design; only the list a field belongs to is searched)
    assert (await db.execute(select(m.Report))).first() is None and not await episodes(db)  # nothing half-written
    ok = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False), causes=ids(mine)))
    assert ok.status_code == 201


async def test_chips_on_other_kinds_are_refused(api, world, kinds):
    body = {"equipment_id": world.e1.id, "report_type_id": kinds["TOPIC"].id, "event_datetime": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
            "description": "موضوع", "failure_causes": ids(kinds["cause"])}
    r = await api.post("/reports", "ali", json=body)
    assert r.status_code == 422 and r.json()["detail"] == "failure_outcome_not_allowed"


async def test_deactivated_item_keeps_its_history_and_cannot_be_deleted(api, db, world, kinds):
    assert (await api.post("/reports", "ali", json=fb(world, kinds, people=False))).status_code == 201
    cid = kinds["cause"].id
    used = (await api.get("/failure-types?include_inactive=true", "boss")).json()
    assert [i["usage_count"] for i in used if i["id"] == cid] == [1]
    assert (await api.delete(f"/failure-types/{cid}", "boss")).json()["detail"] == "list_item_in_use"
    assert (await api.post(f"/failure-types/{cid}/deactivate", "boss")).status_code == 200
    # the old chip is still there; a NEW report cannot pick it
    assert (await db.execute(select(m.EpisodeTag).where(m.EpisodeTag.failure_type_id == cid))).first() is not None
    again = await api.post("/reports", "ali", json=with_tags(fb(world, kinds, people=False, equipment=world.e1), causes=ids(kinds["cause"])))
    assert again.status_code in (409, 422)


async def test_rename_audit_records_usage(api, db, world, kinds):
    await api.post("/reports", "ali", json=fb(world, kinds, people=False))
    await api.patch(f"/failure-types/{kinds['cause'].id}", "boss", json={"name": "خرابی قطعه (اصلاح)"})
    row = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_type.rename"))).scalar_one()
    assert row.metadata_json["usage_count"] == 1 and row.metadata_json["old_name"] == "خرابی قطعه"


# ---------------------------------------------------------------- database rules
async def test_database_keeps_the_exactly_one_rule(db, world, kinds):
    cause_id, action_id = kinds["cause"].id, kinds["action"].id
    ep = m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=datetime.now(timezone.utc) - timedelta(hours=3))
    db.add(ep)
    await db.flush()

    ep_id = ep.id
    await db.commit()

    async def bad(**kw):
        db.add(m.EpisodeTag(episode_id=ep_id, **kw))
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()

    await bad(kind="CAUSE", position=1)                                                                      # neither
    await bad(kind="CAUSE", position=1, failure_type_id=cause_id, other_text="x")                  # both
    await bad(kind="CAUSE", position=1, restore_action_id=action_id)                                # a cause pointing at the action list
    await bad(kind="ACTION", position=1, failure_type_id=cause_id)
    await bad(kind="CAUSE", position=4, other_text="x")                                                      # position out of range
    await bad(kind="BOTH", position=1, other_text="x")


async def test_group_items_after_a_move_only_all_groups_items_qualify(api, db, world, kinds):
    """CodeRabbit PR #36: the episode's group is frozen at opening; after a management move of the stopped equipment a
    group item must match BOTH that group and the equipment's current group, so only all-groups items qualify."""
    elv_only = await f.restore_action(db, "فقط آسانسور", group=world.elv)
    door_only = await f.restore_action(db, "فقط درب", group=world.door)
    await db.commit()
    first = (await api.post("/reports", "ali", json=fb(world, kinds, people=False))).json()
    equipment = await db.get(m.Equipment, world.e1.id)
    equipment.group_id = world.door.id  # MANAGEMENT moved the stopped equipment
    await db.commit()
    body = fb(world, kinds, "RESTORED", first["episode_id"], start_h=2, end_h=1, participants=[{"user_id": world.omid.id, "minutes": 30}])
    for bad in (elv_only, door_only):
        r = await api.post("/reports", "omid", json=with_tags(body, actions=ids(bad)))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "tag_item_unavailable" and r.json()["detail"]["item_ids"] == [bad.id]
    assert (await api.post("/reports", "omid", json=body)).status_code == 201  # the all-groups action of `kinds` works
