"""redesign-notice: the «only announcing the stop» report and the overlap mark (SQLite, real routers, real login)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.models as m
from tests import factories as f
from tests.test_failure_episodes import count, fb, kinds  # noqa: F401

pytestmark = pytest.mark.asyncio


def notice(world, kinds, **over):
    return fb(world, kinds, "STOPPED", people=False, **over)


async def post(api, who, body):
    r = await api.post("/reports", who, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def refused(api, body, code):
    r = await api.post("/reports", "ali", json=body)
    detail = r.json()["detail"]
    assert r.status_code == 422 and (detail if isinstance(detail, str) else detail["code"]) == code, r.text


# ------------------------------------------------------------------------------------------ notice-only stop
async def test_a_notice_has_no_end_and_no_labor_and_is_audited(api, db, world, kinds):
    r = await post(api, "ali", notice(world, kinds))
    assert r["episode_role"] == "OPEN" and r["ended_at"] is None and r["participants"] == []
    audit = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "report.create"))).scalar_one()
    assert audit.metadata_json["stop_notice_only"] is True


async def test_without_the_option_an_opening_report_needs_end_and_labor(api, db, world, kinds):
    base = dict(stop_notice_only=False)
    await refused(api, notice(world, kinds, **base), "ended_at_required")
    await refused(api, fb(world, kinds, "STOPPED", end_h=3, people=False), "labor_required")
    await refused(api, fb(world, kinds, "STOPPED"), "ended_at_required")  # labor without an end
    assert await count(db, m.FailureEpisode) == 0 and await count(db, m.Report) == 0


async def test_a_notice_refuses_an_end_and_participants(api, db, world, kinds):
    ended = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await refused(api, notice(world, kinds, ended_at=ended), "stop_notice_with_end")
    await refused(api, notice(world, kinds, participants=[{"user_id": world.ali.id, "minutes": 5}]), "stop_notice_with_labor")
    assert await count(db, m.Report) == 0


async def test_the_option_belongs_to_the_opening_report_only(api, db, world, kinds):
    await refused(api, fb(world, kinds, "RESTORED", people=False, stop_notice_only=True), "stop_notice_not_allowed")  # INSTANT
    ep = (await post(api, "ali", notice(world, kinds)))["episode_id"]
    for outcome in ("STOPPED", "RESTORED"):  # SESSION, RESTORE
        await refused(api, fb(world, kinds, outcome, ep, people=False, stop_notice_only=True), "stop_notice_not_allowed")
    other = fb(world, kinds, "STOPPED", report_type_id=kinds["TOPIC"].id, failure_outcome=None, failure_causes=[],
               stop_notice_only=True)
    await refused(api, other, "failure_outcome_not_allowed")


async def test_the_draft_keeps_the_option(api, db, world, kinds):
    created = await api.post("/reports/drafts", "ali", json={"payload": {"stop_notice_only": True}})
    assert created.status_code == 201, created.text
    assert (await api.get("/reports/drafts", "ali")).json()[0]["payload"]["stop_notice_only"] is True


# ------------------------------------------------------------------------------------------ overlap mark
async def rows(api, who, ep):
    r = await api.get(f"/failure-summary/episodes/{ep}", who)
    assert r.status_code == 200, r.text
    return {x["id"]: x["overlaps_with"] for x in r.json()["reports"]}


async def three_sessions(api, world, kinds):
    """A notice (8 h ago), then work sessions: A 6..4, B 5..3 (overlaps A, filed by ali), C 3..2 (touches B only)."""
    ep = (await post(api, "ali", notice(world, kinds, start_h=8)))["episode_id"]
    now = datetime.now(timezone.utc)
    times = {k: now - timedelta(hours=h) for k, h in (("6", 6), ("5", 5), ("4", 4), ("3", 3), ("2", 2))}
    out = []
    for who, start, end in (("exp", "6", "4"), ("ali", "5", "3"), ("exp", "3", "2")):
        out.append(await post(api, who, fb(world, kinds, "STOPPED", ep, event_datetime=times[start].isoformat(),
                                           ended_at=times[end].isoformat())))
    return ep, out


@pytest.mark.parametrize("who", ["exp", "boss", "aud"])
async def test_the_later_submitted_report_is_marked(api, db, world, kinds, who):
    ep, (a, b, c) = await three_sessions(api, world, kinds)
    got = await rows(api, who, ep)
    assert got[b["id"]] == [{"id": a["id"], "report_number": a["report_number"]}]
    assert got[a["id"]] == [] and got[c["id"]] == []  # the earlier one is not marked; touching is not overlap
    assert len(got) == 4 and all(v == [] for k, v in got.items() if k != b["id"])  # the notice has no end: left out


async def test_submission_order_decides_not_the_session_start(api, db, world, kinds):
    ep = (await post(api, "ali", notice(world, kinds, start_h=8)))["episode_id"]
    first = await post(api, "ali", fb(world, kinds, "STOPPED", ep, start_h=4, end_h=2))
    second = await post(api, "ali", fb(world, kinds, "STOPPED", ep, start_h=6, end_h=3))  # earlier session, filed later
    got = await rows(api, "boss", ep)
    assert [x["id"] for x in got[second["id"]]] == [first["id"]] and got[first["id"]] == []


async def test_a_user_gets_no_overlap_data_even_on_his_own_reports(api, db, world, kinds):
    ep, (_, b, _) = await three_sessions(api, world, kinds)  # `b` is ali's own report and IS the marked one
    got = await rows(api, "ali", ep)
    assert b["id"] in got and all(v is None for v in got.values())
    state = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "ali")).json()
    assert all(x["overlaps_with"] is None for x in state["open_episode"]["reports"])


async def test_an_expert_is_not_told_about_a_report_of_another_group(api, db, world, kinds):
    ep, (a, b, _) = await three_sessions(api, world, kinds)
    row = await db.get(m.Report, a["id"])
    row.group_id = world.door.id  # as after an equipment move: the expert of ELV may not see its times
    await db.commit()
    got = await rows(api, "exp", ep)
    assert a["id"] not in got and got[b["id"]] == []


async def test_the_stopped_list_does_not_compare_report_pairs(api, db, world, kinds, monkeypatch):
    from app.services import failure_summary

    await three_sessions(api, world, kinds)

    def never(*_args):
        raise AssertionError("overlap work on a read that discards it")

    monkeypatch.setattr(failure_summary, "_overlaps", never)
    r = await api.get("/failure-summary/stopped", "boss")
    assert r.status_code == 200 and len(r.json()) == 1, r.text
