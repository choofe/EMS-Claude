"""redesign-parts-lists: units and parts through the real routers (SQLite): who may write what, the name rules, what
each role reads, similar names and the unit rules. Locks and the migration: tests/postgres/test_parts_pg.py."""
import pytest
import pytest_asyncio
from sqlalchemy import select

import app.models as m

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def unit(api, world):
    r = await api.post("/units", "boss", json={"name": "عدد"})
    assert r.status_code == 201
    return r.json()["id"]


async def add(api, unit, name, group=None, who="boss"):
    return await api.post("/parts", who, json={"name": name, "unit_id": unit, "group_id": group.id if group else None})


async def actions(db, entity):
    rows = await db.execute(select(m.AuditLog.action).where(m.AuditLog.entity_type == entity).order_by(m.AuditLog.id))
    return list(rows.scalars())


async def test_units_only_management_writes(api, world, unit):
    for who in ("exp", "ali", "aud"):
        assert (await api.post("/units", who, json={"name": "متر"})).status_code == 403
        assert (await api.patch(f"/units/{unit}", who, json={"name": "متر"})).status_code == 403
        assert (await api.post(f"/units/{unit}/deactivate", who)).status_code == 403
        assert (await api.delete(f"/units/{unit}", who)).status_code == 403
    assert (await api.get("/units", "ali")).json() == [{"id": unit, "name": "عدد", "is_active": True, "usage_count": None}]


async def test_a_used_unit_is_frozen(api, db, world, unit):
    assert (await api.post("/units", "boss", json={"name": " عدد "})).json()["detail"] == "unit_name_taken"
    assert (await api.patch(f"/units/{unit}", "boss", json={"name": "دستگاه"})).status_code == 200  # unused: may change
    assert (await add(api, unit, "فیوز")).status_code == 201
    assert (await api.patch(f"/units/{unit}", "boss", json={"name": "متر"})).json()["detail"] == "unit_in_use"
    assert (await api.delete(f"/units/{unit}", "boss")).json()["detail"] == "unit_in_use"
    off = await api.post(f"/units/{unit}/deactivate", "boss")
    assert off.json()["is_active"] is False and off.json()["usage_count"] == 1
    assert (await api.get("/units", "ali")).json() == []
    assert len((await api.get("/units?include_inactive=true", "boss")).json()) == 1
    assert (await add(api, unit, "رله")).json()["detail"] == "unit_inactive"
    assert await actions(db, "unit") == ["unit.create", "unit.rename", "unit.deactivate"]


async def test_name_rules_between_groups_and_general(api, world, unit):
    assert (await add(api, unit, "کنتاکتور", world.elv)).status_code == 201
    assert (await add(api, unit, "کنتاکتور", world.door)).status_code == 201  # two groups may share a name
    assert (await add(api, unit, "كنتاكتور", world.elv)).json()["detail"] == "part_name_taken"  # Arabic kaf
    assert (await add(api, unit, "کنتاکتور")).json()["detail"] == "part_merge_required"  # MANAGEMENT must confirm a merge
    assert (await add(api, unit, "فیوز")).status_code == 201
    assert (await add(api, unit, "فیوز", world.door)).json()["detail"] == "part_name_taken"
    other = (await add(api, unit, "رله", world.elv)).json()["id"]
    assert (await api.patch(f"/parts/{other}", "boss", json={"name": "فیوز"})).json()["detail"] == "part_name_taken"
    assert (await api.patch(f"/parts/{other}", "boss", json={"group_id": world.door.id})).status_code == 422
    assert (await add(api, unit, "x" * 81)).json()["detail"] == "invalid_name"
    assert (await add(api, 999, "شیر")).json()["detail"] == "unit_not_found"


async def test_expert_adds_to_general_but_changes_only_his_groups(api, db, world, unit):
    general = await add(api, unit, "گریس", who="exp")
    own = await add(api, unit, "رله", world.elv, who="exp")
    assert general.status_code == 201 and own.status_code == 201
    assert (await add(api, unit, "لولا", world.door, who="exp")).status_code == 403
    theirs = (await add(api, unit, "لولا", world.door)).json()["id"]
    g, o = general.json()["id"], own.json()["id"]
    for method, path, body in (("patch", "", {"name": "نو"}), ("post", "/deactivate", None), ("delete", "", None)):
        kw = {"json": body} if body else {}
        assert (await api.call(method.upper(), f"/parts/{g}{path}", "exp", **kw)).status_code == 403
        assert (await api.call(method.upper(), f"/parts/{theirs}{path}", "exp", **kw)).status_code == 404
    assert (await api.patch(f"/parts/{o}", "exp", json={"name": "رله ۲۴ ولت"})).status_code == 200
    assert (await api.post(f"/parts/{o}/deactivate", "exp")).json()["is_active"] is False
    assert (await api.post(f"/parts/{o}/activate", "exp")).json()["is_active"] is True
    assert (await api.call("DELETE", f"/parts/{o}", "exp")).status_code == 204
    assert await actions(db, "part") == ["part.create", "part.create", "part.create", "part.update",
                                         "part.deactivate", "part.activate", "part.delete"]


async def test_user_and_auditor_cannot_write(api, world, unit):
    pid = (await add(api, unit, "فیوز", world.elv)).json()["id"]
    for who in ("ali", "aud"):
        assert (await add(api, unit, "رله", world.elv, who=who)).status_code == 403
        assert (await api.patch(f"/parts/{pid}", who, json={"name": "x"})).status_code == 403
        assert (await api.call("DELETE", f"/parts/{pid}", who)).status_code == 403
        assert (await api.get("/parts/similar?name=فیوز", who)).status_code == 403


async def test_read_scope_and_filters(api, db, world, unit):
    await add(api, unit, "الف عمومی")
    await add(api, unit, "ب آسانسور", world.elv)
    await add(api, unit, "پ درب", world.door)
    off = (await add(api, unit, "ت خاموش", world.elv)).json()["id"]
    await api.post(f"/parts/{off}/deactivate", "boss")

    async def names(who, query=""):
        return [p["name"] for p in (await api.get(f"/parts?{query}", who)).json()]

    assert await names("ali") == ["الف عمومی", "ب آسانسور"]
    assert await names("ali", "include_inactive=true") == ["الف عمومی", "ب آسانسور"]
    assert await names("ali", f"group_id={world.door.id}") == ["الف عمومی"]  # never another group's parts
    assert await names("exp", "include_inactive=true") == ["الف عمومی", "ب آسانسور", "ت خاموش"]
    assert await names("aud") == ["الف عمومی", "ب آسانسور", "پ درب"]
    assert await names("boss", "source=general") == ["الف عمومی"]
    assert await names("boss", f"source=group&group_id={world.door.id}") == ["پ درب"]
    assert await names("boss", "q=آسانسور") == ["ب آسانسور"]
    assert await names("boss", "q=%25") == []  # a wildcard is just a character


async def test_similar_looks_in_every_group(api, world, unit):
    await add(api, unit, "کنتاکتور ۲۵ آمپر", world.door)
    await add(api, unit, "فیوز", world.elv)
    found = (await api.get("/parts/similar?name=کنتاکتور", "exp")).json()
    assert [(p["name"], p["group_code"]) for p in found] == [("کنتاکتور ۲۵ آمپر", "DOOR")]
    assert set(found[0]) == {"name", "group_id", "group_code", "unit_name", "is_active"}
    assert (await api.get("/parts/similar?name=ک", "exp")).json() == []


async def test_an_explicit_null_is_refused(api, world, unit):
    pid = (await add(api, unit, "فیوز", world.elv)).json()["id"]
    for body in ({"name": None}, {"unit_id": None}):
        assert (await api.patch(f"/parts/{pid}", "boss", json=body)).status_code == 422
    assert (await api.patch(f"/parts/{pid}", "boss", json={})).json()["name"] == "فیوز"
