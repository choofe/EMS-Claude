"""Redesign Ra — session end (`ended_at`) and date-only (`time_unknown`) rules of a new report."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.core.jalali import BUSINESS_TZ
from tests import factories as f

pytestmark = pytest.mark.asyncio
NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


@pytest_asyncio.fixture
async def kinds(db, world):
    out = {c: await f.system_type(db, c) for c in ("FAILURE", "MONITORING", "TOPIC")}
    await db.commit()
    return out


def body(world, rtype, *, start_ago=timedelta(hours=3), **over):
    data = {"equipment_id": world.e1.id, "report_type_id": rtype.id, "event_datetime": (NOW() - start_ago).isoformat(),
            "description": "بازدید", "participants": [{"user_id": world.ali.id, "minutes": 60}]}
    data.update(over)
    return data


async def test_session_end_is_stored_and_shown(api, db, world, kinds):
    start = NOW() - timedelta(hours=3)
    end = start + timedelta(hours=2)
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=start.isoformat(), ended_at=end.isoformat()))
    assert r.status_code == 201, r.text
    assert datetime.fromisoformat(r.json()["ended_at"]) == end.replace(microsecond=end.microsecond)
    detail = (await api.get(f"/reports/{r.json()['id']}", "ali")).json()
    assert detail["ended_at"] is not None and detail["time_unknown"] is False and detail["report_type"]["kind"] == "MONITORING"
    listed = (await api.get("/reports", "ali")).json()["items"][0]
    assert listed["ended_at"] == detail["ended_at"]


async def test_end_is_optional(api, world, kinds):
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"]))
    assert r.status_code == 201 and r.json()["ended_at"] is None


async def test_end_must_be_after_start_and_not_in_the_future(api, world, kinds):
    start = NOW() - timedelta(hours=2)
    for end in (start, start - timedelta(minutes=1)):
        r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=start.isoformat(), ended_at=end.isoformat()))
        assert r.status_code == 422 and r.json()["detail"] == "end_before_start"
    late = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=start.isoformat(),
                                                       ended_at=(NOW() + timedelta(hours=1)).isoformat()))
    assert late.status_code == 422 and late.json()["detail"] == "end_in_future"


async def test_minutes_above_session_length_are_rejected_with_details(api, world, kinds):
    start = NOW() - timedelta(hours=3)
    session = {"event_datetime": start.isoformat(), "ended_at": (start + timedelta(minutes=90)).isoformat()}
    people = [{"user_id": world.ali.id, "minutes": 91}, {"user_id": world.exp.id, "minutes": 90}]
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], participants=people, **session))
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "participant_minutes_exceed_session", "session_minutes": 90, "user_ids": [world.ali.id]}
    people[0]["minutes"] = 90  # exactly the session length is fine
    assert (await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], participants=people, **session))).status_code == 201


async def test_minutes_are_not_limited_when_there_is_no_end(api, world, kinds):
    big = [{"user_id": world.ali.id, "minutes": 600}]
    assert (await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], participants=big))).status_code == 201


async def test_date_only_monitoring_report_is_stored_at_0800_tehran(api, db, world, kinds):
    yesterday = (NOW() - timedelta(days=1)).astimezone(BUSINESS_TZ).replace(hour=22, minute=30)
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=yesterday.isoformat(), time_unknown=True))
    assert r.status_code == 201, r.text
    stored = datetime.fromisoformat(r.json()["event_datetime"]).astimezone(BUSINESS_TZ)
    assert (stored.date(), stored.hour, stored.minute) == (yesterday.date(), 8, 0)
    assert r.json()["time_unknown"] is True and r.json()["ended_at"] is None
    assert (await api.get(f"/reports/{r.json()['id']}", "ali")).json()["time_unknown"] is True


async def test_date_only_is_for_monitoring_only_and_has_no_end(api, world, kinds):
    for other in ("FAILURE",):  # a TOPIC ignores client times altogether
        r = await api.post("/reports", "ali", json=body(world, kinds[other], time_unknown=True))
        assert r.status_code == 422 and r.json()["detail"] == "time_unknown_not_allowed"
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], time_unknown=True, ended_at=NOW().isoformat()))
    assert r.status_code == 422 and r.json()["detail"] == "time_unknown_with_end"


async def test_date_only_today_is_allowed_even_before_08_but_a_future_date_is_not(api, world, kinds):
    today = NOW().astimezone(BUSINESS_TZ).replace(hour=0, minute=1)
    ok = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=today.isoformat(), time_unknown=True))
    assert ok.status_code == 201
    tomorrow = NOW() + timedelta(days=2)
    bad = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime=tomorrow.isoformat(), time_unknown=True))
    assert bad.status_code == 422 and bad.json()["detail"] == "event_in_future"


async def test_a_date_only_report_at_the_far_end_of_time_is_a_422_not_a_500(api, world, kinds):
    r = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], event_datetime="9999-12-31T23:59:59Z", time_unknown=True))
    assert r.status_code == 422 and r.json()["detail"] == "event_in_future"


async def test_a_retry_returns_the_same_end(api, world, kinds):
    start = NOW() - timedelta(hours=3)
    data = body(world, kinds["MONITORING"], event_datetime=start.isoformat(), ended_at=(start + timedelta(hours=2)).isoformat(),
                client_request_id="retry-key-0001")
    first = await api.post("/reports", "ali", json=data)
    again = await api.post("/reports", "ali", json=data)
    # SQLite hands back naive datetimes on a re-read (no trailing Z); PostgreSQL keeps the offset: compare the instant.
    assert again.json()["already_created"] is True
    assert again.json()["ended_at"].rstrip("Z") == first.json()["ended_at"].rstrip("Z")


async def test_database_rejects_a_bad_session(db, world, kinds):
    start = NOW() - timedelta(hours=2)

    def report(**over):
        base = dict(report_number=f"X-{len(over)}-{id(over)}", equipment_id=world.e1.id, group_id=world.elv.id,
                    report_type_id=kinds["FAILURE"].id, event_datetime=start, report_jalali_year=1405,
                    created_by=world.ali.id, description="d")
        return m.Report(**{**base, **over})

    for bad in (report(ended_at=start), report(ended_at=start - timedelta(hours=1)),
                report(time_unknown=True, ended_at=start + timedelta(hours=1))):
        db.add(bad)
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()


async def test_monitoring_and_stops(api, world, kinds):
    notice = body(world, kinds["FAILURE"], participants=[], failure_outcome="STOPPED", stop_notice_only=True,
                  failure_causes=[{"other_text": "آزمون"}])
    filed = await api.post("/reports", "ali", json=notice)
    assert filed.status_code == 201, filed.text
    timed = await api.post("/reports", "ali", json=body(world, kinds["MONITORING"], start_ago=timedelta(hours=1)))
    assert timed.status_code == 409 and timed.json()["detail"] == "monitoring_in_stop"
    before = body(world, kinds["MONITORING"], start_ago=timedelta(hours=5))
    assert (await api.post("/reports", "ali", json=before)).status_code == 201
    dated = body(world, kinds["MONITORING"], start_ago=timedelta(0), time_unknown=True)
    asked = await api.post("/reports", "ali", json=dated)
    assert asked.status_code == 409 and asked.json()["detail"] == "monitoring_confirm_stopped"
    assert (await api.post("/reports", "ali", json={**dated, "confirm_stopped": True})).status_code == 201


async def test_a_topic_is_dated_by_the_server(api, world, kinds):
    r = await api.post("/reports", "ali", json=body(world, kinds["TOPIC"], start_ago=timedelta(days=3),
                                                    ended_at=NOW().isoformat()))
    assert r.status_code == 201, r.text
    assert r.json()["ended_at"] is None
    assert NOW() - datetime.fromisoformat(r.json()["event_datetime"]).replace(tzinfo=timezone.utc) < timedelta(minutes=1)
