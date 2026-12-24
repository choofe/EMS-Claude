"""redesign-followup: who asks for follow-up, who may mark it, and who sees it (SQLite, real routers, real login)."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import app.models as m
from tests import factories as f

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def types(db, world):
    """One type per followup_mode."""
    made = {}
    for code, mode in (("REQ", "REQUIRED"), ("OPT", "OPTIONAL"), ("NON", "NONE")):
        made[code] = m.ReportType(code=code, name_fa=code, is_failure=False, labor_mode="NONE",
                                  equipment_mode="OPTIONAL", followup_mode=mode)
        db.add(made[code])
    await db.commit()
    return made


async def file(api, world, rtype, who="ali", **over):
    body = {"report_type_id": rtype.id, "group_id": world.elv.id, "description": "درخواست",
            "event_datetime": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(), **over}
    return await api.post("/reports", who, json=body)


async def made(api, world, rtype, **over):
    r = await file(api, world, rtype, **over)
    assert r.status_code == 201, r.text
    return r.json()


async def mark(api, report_id, who, done=True):
    return await api.put(f"/reports/{report_id}/followup", who, json={"done": done})


async def audits(db):
    rows = (await db.execute(select(m.AuditLog).where(m.AuditLog.action.like("report.followup%"))
                             .order_by(m.AuditLog.id))).scalars()
    return [(a.action, a.actor_id, a.metadata_json) for a in rows]


async def test_the_type_decides_who_asks_for_followup(api, world, types):
    assert (await made(api, world, types["REQ"]))["followup_requested"] is True  # cannot be switched off
    assert (await made(api, world, types["OPT"]))["followup_requested"] is False
    assert (await made(api, world, types["OPT"], needs_followup=True))["followup_requested"] is True
    assert (await made(api, world, types["NON"]))["followup_requested"] is False
    r = await file(api, world, types["NON"], needs_followup=True)
    assert r.status_code == 422 and r.json()["detail"] == "followup_not_allowed", r.text


@pytest.mark.parametrize("who,status", [("exp", 200), ("boss", 200), ("ali", 403), ("aud", 403)])
async def test_only_expert_and_management_may_mark(api, db, world, types, who, status):
    rid = (await made(api, world, types["REQ"]))["id"]  # ali's own report: still not his to mark
    assert (await mark(api, rid, who)).status_code == status
    assert len(await audits(db)) == (1 if status == 200 else 0)


async def test_an_expert_of_another_group_gets_404(api, db, world, types):
    await f.user(db, "dexp", "EXPERT", [world.door])
    await db.commit()
    rid = (await made(api, world, types["REQ"]))["id"]
    assert (await mark(api, rid, "dexp")).status_code == 404
    assert (await mark(api, 999999, "exp")).status_code == 404
    assert await audits(db) == []


async def test_mark_and_unmark_are_idempotent_audited_and_keep_the_first_marker(api, db, world, types):
    rid = (await made(api, world, types["REQ"]))["id"]
    first = (await mark(api, rid, "exp")).json()["followup"]
    assert first["done"] is True and first["done_by"]["id"] == world.exp.id and first["done_at"]
    again = (await mark(api, rid, "boss")).json()["followup"]
    assert again["done_by"]["id"] == world.exp.id
    cleared = (await mark(api, rid, "boss", done=False)).json()["followup"]
    assert cleared == {"done": False, "done_at": None, "done_by": None}
    log = await audits(db)
    assert [(a, actor) for a, actor, _ in log] == [("report.followup_done", world.exp.id), ("report.followup_undone", world.boss.id)]
    assert log[1][2]["previous_done_by"] == world.exp.id and log[1][2]["previous_done_at"]


async def test_a_report_without_request_or_deleted_cannot_be_marked(api, db, world, types):
    plain = (await made(api, world, types["OPT"]))["id"]
    r = await mark(api, plain, "exp")
    assert r.status_code == 409 and r.json()["detail"] == "followup_not_requested"
    gone = (await made(api, world, types["REQ"]))["id"]
    (await db.get(m.Report, gone)).is_active = False
    await db.commit()
    assert (await mark(api, gone, "boss")).status_code == 404


async def test_a_locked_report_can_still_be_marked(api, db, world, types):
    rid = (await made(api, world, types["REQ"]))["id"]
    (await db.get(m.Report, rid)).is_locked = True
    await db.commit()
    assert (await mark(api, rid, "exp")).status_code == 200


async def test_body_must_be_a_real_boolean(api, world, types):
    rid = (await made(api, world, types["REQ"]))["id"]
    for body in ({}, {"done": "false"}, {"done": True, "done_by": 1}):
        r = await api.put(f"/reports/{rid}/followup", "exp", json=body)
        assert r.status_code == 422, body


async def test_every_viewer_sees_the_state_and_the_marker_even_on_a_restricted_row(api, db, world, types):
    rid = (await made(api, world, types["REQ"], who="exp"))["id"]
    await mark(api, rid, "exp")
    body = (await api.get(f"/reports/{rid}", "ali")).json()
    assert body["restricted"] is True and body["followup"]["done_by"]["id"] == world.exp.id
    assert body["can_mark_followup"] is False
    assert (await api.get("/reports", "ali")).json()["items"][0]["followup"]["done"] is True
    assert (await api.get(f"/reports/{rid}", "exp")).json()["can_mark_followup"] is True
    assert (await api.get(f"/reports/{rid}", "aud")).json()["can_mark_followup"] is False


async def test_pending_filter_lists_only_open_requests(api, world, types):
    done = await made(api, world, types["REQ"])
    open_ = await made(api, world, types["REQ"])
    await made(api, world, types["OPT"])
    await mark(api, done["id"], "exp")
    items = (await api.get("/reports?followup_pending=true", "exp")).json()["items"]
    assert [i["id"] for i in items] == [open_["id"]]


async def test_the_draft_keeps_the_choice(api, world, types):
    r = await api.post("/reports/drafts", "ali", json={"payload": {"report_type_id": types["OPT"].id, "needs_followup": True}})
    assert r.status_code == 201 and r.json()["payload"]["needs_followup"] is True, r.text


async def test_database_refuses_half_a_mark(db, world):
    r = await f.report(db, "05-ELV-001", world.e1, world.elv, world.ali)
    r.followup_done_by = world.exp.id
    with pytest.raises(IntegrityError):
        await db.flush()
