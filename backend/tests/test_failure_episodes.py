"""Redesign Rb — failure episodes and the stopped/restored rules of the built-in FAILURE report (SQLite, through the
real routers and real login). Concurrency and the migration are proven on PostgreSQL in tests/postgres/."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

import app.models as m
from tests import factories as f

pytestmark = pytest.mark.asyncio

NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


@pytest_asyncio.fixture
async def kinds(db, world):
    out = {c: await f.system_type(db, c) for c in ("FAILURE", "MONITORING", "TOPIC")}
    out["cause"] = await f.failure_type(db, "خرابی قطعه")
    out["action"] = await f.restore_action(db, "تعویض قطعه")
    await db.commit()
    return out


def fb(world, kinds, outcome="STOPPED", expected=None, start_h=4, end_h=None, people=True, equipment=None, **over):
    """A FAILURE body; start/end are hours ago."""
    data = {"equipment_id": (equipment or world.e1).id, "report_type_id": kinds["FAILURE"].id,
            "event_datetime": (NOW() - timedelta(hours=start_h)).isoformat(), "description": "توقف آسانسور",
            "failure_outcome": outcome, "expected_episode_id": expected,
            # chips follow the role: causes when the report opens an episode, actions when it closes one
            "failure_causes": [{"item_id": kinds["cause"].id}] if expected is None else [],
            "restore_actions": [{"item_id": kinds["action"].id}] if outcome == "RESTORED" else [],
            "participants": [{"user_id": world.ali.id, "minutes": 60}] if people else []}
    if end_h is not None:
        data["ended_at"] = (NOW() - timedelta(hours=end_h)).isoformat()
    if outcome == "STOPPED" and expected is None and end_h is None and not people:
        data["stop_notice_only"] = True  # «only announcing the stop»: the one failure report without end and labor
    data.update(over)
    return data


async def episodes(db, equipment=None):
    stmt = select(m.FailureEpisode).order_by(m.FailureEpisode.id)
    if equipment is not None:
        stmt = stmt.where(m.FailureEpisode.equipment_id == equipment.id)
    return (await db.execute(stmt)).scalars().all()


async def count(db, model):
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def open_stop(api, world, kinds, **kw):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", people=False, **kw))
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- the four situations
async def test_situation_2_plain_stop_opens_an_episode(api, db, world, kinds):
    r = await open_stop(api, world, kinds)
    assert r["episode_role"] == "OPEN" and r["episode_id"] is not None and r["ended_at"] is None
    (ep,) = await episodes(db)
    assert ep.id == r["episode_id"] and ep.ended_at is None and ep.equipment_id == world.e1.id
    assert ep.group_id == world.elv.id and ep.start_entered_at_restore is False
    rep = (await db.execute(select(m.Report).where(m.Report.id == r["id"]))).scalar_one()
    assert rep.episode_id == ep.id and rep.episode_role == "OPEN"
    assert abs(ep.started_at.replace(tzinfo=timezone.utc) - rep.event_datetime.replace(tzinfo=timezone.utc)) < timedelta(seconds=1)


async def test_plain_stop_may_have_labor_and_an_end(api, db, world, kinds):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", end_h=3))
    assert r.status_code == 201 and r.json()["episode_role"] == "OPEN"
    (ep,) = await episodes(db)
    assert ep.ended_at is None  # a session end on the opening report does not close the episode


async def test_situation_3_work_session_on_an_open_stop(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    no_end = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", first["episode_id"]))
    assert no_end.status_code == 422 and no_end.json()["detail"] == "ended_at_required"
    no_labor = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", first["episode_id"], start_h=2, end_h=1, people=False))
    assert no_labor.status_code == 422 and no_labor.json()["detail"] == "labor_required"
    ok = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", first["episode_id"], start_h=2, end_h=1))
    assert ok.status_code == 201 and ok.json()["episode_role"] == "SESSION" and ok.json()["episode_id"] == first["episode_id"]
    (ep,) = await episodes(db)
    assert ep.ended_at is None  # still stopped


async def test_situation_4_restore_closes_the_episode(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    no_end = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"]))
    assert no_end.status_code == 422 and no_end.json()["detail"] == "ended_at_required"
    no_labor = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"], start_h=2, end_h=1, people=False))
    assert no_labor.status_code == 422 and no_labor.json()["detail"] == "labor_required"
    assert (await episodes(db))[0].ended_at is None  # nothing closed by the refused attempts
    ok = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"], start_h=2, end_h=1))
    assert ok.status_code == 201 and ok.json()["episode_role"] == "RESTORE" and ok.json()["episode_id"] == first["episode_id"]
    (ep,) = await episodes(db)
    assert ep.ended_at is not None and ep.start_entered_at_restore is False


async def test_restore_end_must_be_after_the_episode_start(api, db, world, kinds):
    first = await open_stop(api, world, kinds, start_h=2)
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"], start_h=5, end_h=3))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "end_before_episode_start"
    assert (await episodes(db))[0].ended_at is None


async def test_situation_1_fixed_on_the_spot(api, db, world, kinds):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=3, end_h=2))
    assert r.status_code == 201 and r.json()["episode_role"] == "INSTANT"
    (ep,) = await episodes(db)
    assert ep.ended_at is not None and ep.start_entered_at_restore is True and ep.id == r.json()["episode_id"]
    # nothing is open afterwards: the next stop starts a NEW episode
    again = await open_stop(api, world, kinds, start_h=1)
    assert again["episode_id"] != ep.id and len(await episodes(db)) == 2


async def test_situation_1_needs_end_and_labor(api, db, world, kinds):
    no_end = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED"))
    no_labor = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", end_h=2, people=False))
    assert (no_end.status_code, no_end.json()["detail"]) == (422, "ended_at_required")
    assert (no_labor.status_code, no_labor.json()["detail"]) == (422, "labor_required")
    assert await episodes(db) == [] and await count(db, m.Report) == 0


async def test_a_new_episode_never_overlaps_an_earlier_one(api, db, world, kinds):
    done = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=6, end_h=4))  # episode 6h..4h ago
    assert done.status_code == 201
    inside = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", people=False, start_h=5))
    assert (inside.status_code, inside.json()["detail"]) == (422, "episode_overlap")
    across = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=7, end_h=5))
    assert (across.status_code, across.json()["detail"]) == (422, "episode_overlap")
    around = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=8, end_h=3, participants=[{"user_id": world.ali.id, "minutes": 60}]))
    assert (around.status_code, around.json()["detail"]) == (422, "episode_overlap")
    assert len(await episodes(db)) == 1 and await count(db, m.Report) == 1
    touching = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", people=False, start_h=4))  # starts when the last one ended
    assert touching.status_code == 201


# ---------------------------------------------------------------- the server owns the state
async def test_stale_state_is_409_and_writes_nothing(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    reports_before = await count(db, m.Report)
    stale = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED"))  # the form believed "nothing open"
    assert stale.status_code == 409 and stale.json()["detail"] == {"code": "failure_state_changed", "open_episode_id": first["episode_id"]}
    wrong = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"] + 99, end_h=1))
    assert wrong.status_code == 409 and wrong.json()["detail"]["code"] == "failure_state_changed"
    assert await count(db, m.Report) == reports_before and len(await episodes(db)) == 1
    # a closed episode is stale too: the form still holds its id
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"], start_h=2, end_h=1))).status_code == 201
    again = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", first["episode_id"], start_h=2, end_h=1))
    assert again.status_code == 409 and again.json()["detail"] == {"code": "failure_state_changed", "open_episode_id": None}


async def test_a_refused_report_never_leaves_an_episode(api, db, world, kinds):
    too_long = fb(world, kinds, "RESTORED", start_h=2, end_h=1.5, participants=[{"user_id": world.ali.id, "minutes": 90}])
    r = await api.post("/reports", "ali", json=too_long)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "participant_minutes_exceed_session"
    outsider = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", end_h=1,
                                                         participants=[{"user_id": world.omid.id, "minutes": 10}]))
    assert outsider.status_code == 422
    assert await episodes(db) == [] and await count(db, m.Report) == 0


async def test_outcome_is_required_and_only_for_the_failure_kind(api, db, world, kinds):
    missing = await api.post("/reports", "ali", json={k: v for k, v in fb(world, kinds).items() if k != "failure_outcome"})
    assert (missing.status_code, missing.json()["detail"]) == (422, "failure_outcome_required")
    bad = await api.post("/reports", "ali", json=fb(world, kinds, "MAYBE"))
    assert bad.status_code == 422
    for kind in ("MONITORING", "TOPIC"):
        r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", report_type_id=kinds[kind].id))
        assert (r.status_code, r.json()["detail"]) == (422, "failure_outcome_not_allowed")
        r = await api.post("/reports", "ali", json=fb(world, kinds, None, 5, report_type_id=kinds[kind].id))
        assert (r.status_code, r.json()["detail"]) == (422, "failure_outcome_not_allowed")
    assert await episodes(db) == []


async def test_monitoring_never_attaches_to_an_episode(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    r = await api.post("/reports", "ali", json={
        "equipment_id": world.e1.id, "report_type_id": kinds["MONITORING"].id, "description": "بازدید",
        "event_datetime": NOW().isoformat(), "time_unknown": True, "confirm_stopped": True,
        "participants": [{"user_id": world.ali.id, "minutes": 10}]})
    assert r.status_code == 201 and r.json()["episode_id"] is None and r.json()["episode_role"] is None
    assert (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "ali")).json()["open_episode"]["id"] == first["episode_id"]


async def test_episodes_are_per_equipment(api, db, world, kinds):
    e2 = await f.equipment(db, "ELV-2", world.elv)
    await db.commit()
    a = await open_stop(api, world, kinds)
    b = await open_stop(api, world, kinds, equipment=e2)
    assert a["episode_id"] != b["episode_id"] and len(await episodes(db)) == 2


async def test_idempotent_retry_returns_the_same_episode(api, db, world, kinds):
    data = fb(world, kinds, "STOPPED", people=False, client_request_id="retry-key-0001")
    one = await api.post("/reports", "ali", json=data)
    two = await api.post("/reports", "ali", json=data)  # the state now differs (an episode is open) but the key wins
    assert (one.status_code, two.status_code) == (201, 200)
    assert two.json()["episode_id"] == one.json()["episode_id"] and two.json()["episode_role"] == "OPEN"
    assert len(await episodes(db)) == 1 and await count(db, m.Report) == 1


async def test_audit_rows(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", first["episode_id"], start_h=2, end_h=1))
    await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=0.9, end_h=0.3, participants=[{"user_id": world.ali.id, "minutes": 10}]))  # INSTANT: both rows
    rows = (await db.execute(select(m.AuditLog.action).where(m.AuditLog.entity_type == "failure_episode").order_by(m.AuditLog.id))).scalars().all()
    assert rows == ["failure_episode.open", "failure_episode.close", "failure_episode.open", "failure_episode.close"]


async def test_episode_group_is_a_snapshot(api, db, world, kinds):
    first = await open_stop(api, world, kinds)
    eq = (await db.execute(select(m.Equipment).where(m.Equipment.id == world.e1.id))).scalar_one()
    eq.group_id = world.door.id
    await db.commit()
    assert (await episodes(db))[0].group_id == world.elv.id and first["episode_id"]


# ---------------------------------------------------------------- the state endpoint
async def test_failure_state_endpoint(api, db, world, kinds):
    empty = await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "ali")
    assert empty.status_code == 200 and empty.json() == {"equipment_id": world.e1.id, "open_episode": None}
    first = await open_stop(api, world, kinds)
    state = (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "exp")).json()
    assert state["open_episode"]["id"] == first["episode_id"] and set(state["open_episode"]) == {"id", "started_at", "start_entered_at_restore", "causes", "cause_group_id"}
    assert (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "omid")).status_code == 404  # not his group == missing
    assert (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "aud")).status_code == 403  # AUDITOR cannot file
    assert (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}")).status_code == 401


async def test_auditor_and_foreign_group_cannot_file_failures(api, db, world, kinds):
    assert (await api.post("/reports", "aud", json=fb(world, kinds))).status_code == 403
    assert (await api.post("/reports", "omid", json=fb(world, kinds))).status_code == 404
    assert await episodes(db) == []


# ---------------------------------------------------------------- database rules
async def test_database_allows_one_open_episode_per_equipment(db, world):
    t0 = NOW() - timedelta(hours=5)
    db.add(m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=t0, ended_at=t0 + timedelta(hours=1)))
    db.add(m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=t0 + timedelta(hours=2)))
    await db.flush()  # one closed + one open is fine
    db.add(m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=t0 + timedelta(hours=3)))
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


async def test_database_rejects_an_episode_that_ends_before_it_starts(db, world):
    t0 = NOW()
    db.add(m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=t0, ended_at=t0))
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


async def test_database_keeps_episode_id_and_role_together(db, world, kinds):
    ep = m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=NOW() - timedelta(hours=2))
    db.add(ep)
    await db.commit()
    ep_id, type_id, eq_id, grp_id, user_id = ep.id, kinds["FAILURE"].id, world.e1.id, world.elv.id, world.ali.id  # a rollback expires the objects
    for n, kw in enumerate(({"episode_id": ep_id}, {"episode_role": "OPEN"}, {"episode_id": ep_id, "episode_role": "WHATEVER"})):
        db.add(m.Report(report_number=f"X-{n}", equipment_id=eq_id, group_id=grp_id, report_type_id=type_id,
                        event_datetime=NOW() - timedelta(hours=1), report_jalali_year=1405, created_by=user_id,
                        description="t", **kw))
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()


async def test_instant_audit_rows_show_the_state_at_their_moment(api, db, world, kinds):
    """Independent review F-01: the `open` row of an INSTANT fix must not carry the end that came a moment later."""
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", start_h=3, end_h=2))
    rows = (await db.execute(select(m.AuditLog).where(m.AuditLog.entity_type == "failure_episode").order_by(m.AuditLog.id))).scalars().all()
    meta = {x.action: x.metadata_json for x in rows}
    assert meta["failure_episode.open"]["ended_at"] is None and meta["failure_episode.close"]["ended_at"] is not None
    assert meta["failure_episode.open"]["report_id"] == meta["failure_episode.close"]["report_id"] == r.json()["id"]
