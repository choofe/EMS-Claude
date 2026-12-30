"""redesign-parts-lines through the real routers (SQLite): what a line may be, who reads it, what the lists now refuse,
and the merge of group parts into a new general part. Locks and the migration: tests/postgres/test_parts_pg.py."""
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.services import parts
from tests import factories as f
from tests.test_report_creation import body

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def kit(api, db, world):
    plain = await f.report_type(db)  # manager-created: takes no lines
    rt = await f.system_type(db, "MATERIAL_REQUEST")
    await db.commit()
    unit = (await api.post("/units", "boss", json={"name": "عدد"})).json()["id"]
    meter = (await api.post("/units", "boss", json={"name": "متر"})).json()["id"]

    async def part(name, group=None, unit_id=unit):
        r = await api.post("/parts", "boss", json={"name": name, "unit_id": unit_id, "group_id": group.id if group else None})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return {"rt": rt, "plain": plain, "unit": unit, "meter": meter, "part": part}


def line(kit, part_id=None, other=None, qty="2", unit=None, note=None):
    return {"part_id": part_id, "other_name": other, "unit_id": unit or kit["unit"], "quantity": qty, "note": note}


async def file(api, world, kit, lines, who="ali", rtype=None, **over):
    rtype = rtype or kit["rt"]
    if rtype.kind == "MATERIAL_REQUEST":
        over.setdefault("participants", [])  # a request records no labor
    return await api.post("/reports", who, json=body(world, rtype, part_lines=lines, **over))


async def test_lines_are_stored_in_order_and_shown_to_a_colleague(api, db, world, kit):
    fuse, relay = await kit["part"]("فیوز"), await kit["part"]("رله", world.elv)
    lines = [line(kit, relay, qty="1.25", note="  تابلو  "), line(kit, fuse, qty=3),
             line(kit, other=" سیم  نازک ", unit=kit["meter"], qty=0.5)]
    r = await file(api, world, kit, lines, who="exp")
    assert r.status_code == 201, r.text
    stored = r.json()["part_lines"]
    assert [(x["name"], x["quantity"], x["unit_name"], x["note"]) for x in stored] == [
        ("رله", 1.25, "عدد", "تابلو"), ("فیوز", 3, "عدد", None), ("سیم نازک", 0.5, "متر", None)]
    detail = (await api.get(f"/reports/{r.json()['id']}", "ali")).json()
    assert detail["restricted"] is True and detail["part_lines"] == stored
    history = (await api.get(f"/reports?equipment_id={world.e1.id}", "ali")).json()["items"]
    assert history[0]["part_lines"] == stored
    assert (await api.get(f"/reports/{r.json()['id']}", "omid")).status_code == 404


async def test_a_retry_returns_the_same_lines(api, world, kit):
    fuse = await kit["part"]("فیوز")
    first = await file(api, world, kit, [line(kit, fuse)], client_request_id="retry-parts-1")
    again = await file(api, world, kit, [line(kit, fuse)], client_request_id="retry-parts-1")
    assert again.status_code == 200 and again.json()["part_lines"] == first.json()["part_lines"]


async def test_refused_lines_leave_no_report(api, db, world, kit):
    fuse = await kit["part"]("فیوز")
    theirs = await kit["part"]("لولا", world.door)
    off = await kit["part"]("رله", world.elv)
    await api.post(f"/parts/{off}/deactivate", "boss")
    dead = (await api.post("/units", "boss", json={"name": "بسته"})).json()["id"]
    await api.post(f"/units/{dead}/deactivate", "boss")
    for lines, code in (
        ([line(kit, theirs)], "part_not_found"), ([line(kit, 9999)], "part_not_found"), ([line(kit, off)], "part_inactive"),
        ([line(kit, fuse, unit=kit["meter"])], "part_unit_changed"), ([line(kit, fuse), line(kit, fuse)], "part_duplicate"),
        ([line(kit, other="x", unit=999)], "unit_not_found"), ([line(kit, other="x", unit=dead)], "unit_inactive"),
        ([line(kit, other="   ")], "invalid_part_name"), ([line(kit, other="x" * 81)], "invalid_part_name"),
    ):
        r = await file(api, world, kit, lines)
        detail = r.json()["detail"]
        assert (detail["code"] if isinstance(detail, dict) else detail) == code, (code, r.text)
    for bad in (line(kit, fuse, qty=0), line(kit, fuse, qty="-1"), line(kit, fuse, qty="1.005"),
                line(kit, fuse, qty=1_000_001), line(kit, fuse, other="x"), line(kit)):
        assert (await file(api, world, kit, [bad])).status_code == 422, bad
    assert (await file(api, world, kit, [line(kit, fuse)] * 31)).status_code == 422
    assert (await db.execute(select(func.count()).select_from(m.Report))).scalar_one() == 0


async def test_a_stop_notice_takes_no_lines(api, db, world, kit):
    fuse = await kit["part"]("فیوز")
    failure = await f.system_type(db, "FAILURE")
    await db.commit()
    r = await file(api, world, kit, [line(kit, fuse)], rtype=failure, failure_outcome="STOPPED", stop_notice_only=True,
                   participants=[])
    assert r.json()["detail"] == "part_lines_not_allowed", r.text


async def test_a_used_part_and_its_unit_are_kept(api, world, kit):
    fuse = await kit["part"]("فیوز", world.elv)
    assert (await file(api, world, kit, [line(kit, fuse), line(kit, other="x", unit=kit["meter"])])).status_code == 201
    assert (await api.call("DELETE", f"/parts/{fuse}", "boss")).json()["detail"] == "part_in_use"
    # the part may change its unit; the stored line keeps the old one, which therefore stays in use
    assert (await api.patch(f"/parts/{fuse}", "boss", json={"unit_id": kit["meter"]})).status_code == 200
    for unit in (kit["unit"], kit["meter"]):
        assert (await api.call("DELETE", f"/units/{unit}", "boss")).json()["detail"] == "unit_in_use"
    shown = (await api.get("/reports", "boss")).json()["items"][0]["part_lines"]
    assert shown[0]["unit_name"] == "عدد"


async def test_merge_moves_the_lines_to_the_new_general_part(api, db, world, kit):
    elv, door = await kit["part"]("کابل", world.elv), await kit["part"]("کابل", world.door, kit["meter"])
    other = await kit["part"]("رله", world.elv)
    rid = (await file(api, world, kit, [line(kit, elv), line(kit, other="کابل")])).json()["id"]
    new = {"name": "كابل", "unit_id": kit["meter"]}  # Arabic kaf: the same name

    assert (await api.post("/parts", "exp", json=new)).json()["detail"] == "part_name_taken"
    assert (await api.post("/parts", "exp", json={**new, "merge_part_ids": [elv, door]})).status_code == 403
    assert (await api.get("/parts/merge-preview?name=کابل", "exp")).status_code == 403
    preview = (await api.get("/parts/merge-preview?name=کابل", "boss")).json()
    assert [(p["id"], p["group_code"], p["unit_name"], p["usage_count"]) for p in preview] == [
        (door, "DOOR", "متر", 0), (elv, "ELV", "عدد", 1)]

    assert (await api.post("/parts", "boss", json=new)).json()["detail"] == "part_merge_required"
    for stale in ([elv], [elv, door, other], []):
        r = await api.post("/parts", "boss", json={**new, "merge_part_ids": stale})
        assert r.json()["detail"] == "part_merge_stale", stale
    assert (await api.post("/parts", "boss", json={**new, "group_id": world.elv.id, "merge_part_ids": []})).status_code == 403

    r = await api.post("/parts", "boss", json={**new, "merge_part_ids": [elv, door]})
    assert r.status_code == 201, r.text
    general = r.json()["id"]
    assert {p["id"] for p in (await api.get("/parts", "boss")).json()} == {general, other}
    lines = (await api.get(f"/reports/{rid}", "boss")).json()["part_lines"]
    assert [(x["part_id"], x["unit_name"]) for x in lines] == [(general, "عدد"), (None, "عدد")]  # own unit; «سایر» stays
    audit = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "part.merge"))).scalar_one()
    assert [(x["part_id"], x["lines"]) for x in audit.metadata_json["merged"]] == [(elv, 1), (door, 0)]
    assert (await api.get("/parts/merge-preview?name=کابل", "boss")).json()["detail"] == "part_name_taken"


async def test_a_draft_keeps_half_typed_lines(api, world, kit):
    lines = [{"part_id": None, "other_name": "سیم", "unit_id": None, "quantity": "1.", "note": None}]
    r = await api.post("/reports/drafts", "ali", json={"payload": {"part_lines": lines}})
    assert r.status_code == 201 and r.json()["payload"]["part_lines"] == lines


async def test_the_database_itself_refuses_a_bad_line(api, db, world, kit):
    fuse = await kit["part"]("فیوز")
    rid = (await file(api, world, kit, [], rtype=kit["plain"])).json()["id"]
    for bad in ({"part_id": fuse, "other_name": "x", "quantity": 1}, {"part_id": None, "other_name": None, "quantity": 1},
                {"part_id": fuse, "other_name": None, "quantity": 0}):
        db.add(m.ReportPart(report_id=rid, position=0, unit_id=kit["unit"], **bad))
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()


async def test_merge_refuses_a_part_it_did_not_lock(api, db, world, kit, monkeypatch):
    cable = await kit["part"]("سیم", world.elv)
    original = parts._lock_name

    async def renamed_in_between(session, key):  # the part takes the name only after the locking read
        row = await session.get(m.Part, cable)
        row.name = row.name_key = "کابل"
        await session.flush()
        await original(session, key)

    monkeypatch.setattr(parts, "_lock_name", renamed_in_between)
    r = await api.post("/parts", "boss", json={"name": "کابل", "unit_id": kit["unit"], "merge_part_ids": [cable]})
    assert r.json()["detail"] == "part_merge_stale", r.text


async def test_which_kinds_take_lines_and_which_must(api, db, world, kit):
    """One kind, one purpose (redesign-request-link): a request needs a line; topic, monitoring and manager-created types
    take none. A topic is followed up only when its author asks."""
    topic, monitoring = [await f.system_type(db, k) for k in ("TOPIC", "MONITORING")]
    await db.commit()
    one = [line(kit, other="سیم")]
    r = await file(api, world, kit, [])
    assert r.status_code == 422 and r.json()["detail"] == "part_lines_required", r.text
    assert (await file(api, world, kit, one)).status_code == 201
    for rtype in (monitoring, topic, kit["plain"]):
        r = await file(api, world, kit, one, rtype=rtype)
        assert r.status_code == 422 and r.json()["detail"] == "part_lines_not_allowed", r.text
    plain = await file(api, world, kit, [], rtype=topic, participants=[])
    asked = await file(api, world, kit, [], rtype=topic, participants=[], needs_followup=True)
    assert plain.json()["followup_requested"] is False and asked.json()["followup_requested"] is True, asked.text
