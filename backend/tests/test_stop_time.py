"""redesign-stop-time: a stop that began before the reported work (SQLite, real routers, real login)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.models as m
from tests.test_failure_episodes import count, fb, kinds  # noqa: F401

pytestmark = pytest.mark.asyncio


def hours_ago(h):
    return (datetime.now(timezone.utc) - timedelta(hours=h)).replace(microsecond=0)


def body(world, kinds, outcome="STOPPED", ep=None, *, work=3, stop=None, end=1, **over):
    over.setdefault("event_datetime", hours_ago(work).isoformat())
    if end is not None:
        over.setdefault("ended_at", hours_ago(end).isoformat())
    if stop is not None:
        over["stop_started_at"] = hours_ago(stop).isoformat()
    return fb(world, kinds, outcome, ep, **over)


async def episode(db, ep_id):
    return (await db.execute(select(m.FailureEpisode).where(m.FailureEpisode.id == ep_id)
                             .execution_options(populate_existing=True))).scalar_one()


def utc(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


async def refused(api, payload, code):
    r = await api.post("/reports", "ali", json=payload)
    detail = r.json()["detail"]
    assert r.status_code == 422 and (detail if isinstance(detail, str) else detail["code"]) == code, r.text


@pytest.mark.parametrize("outcome", ["STOPPED", "RESTORED"])  # OPEN, INSTANT
async def test_the_stop_may_begin_before_the_work(api, db, world, kinds, outcome):
    payload = body(world, kinds, outcome, stop=10)
    r = await api.post("/reports", "ali", json=payload)
    assert r.status_code == 201, r.text
    ep = await episode(db, r.json()["episode_id"])
    assert utc(ep.started_at) == datetime.fromisoformat(payload["stop_started_at"])
    report = (await db.execute(select(m.Report))).scalar_one()
    assert utc(report.event_datetime) == datetime.fromisoformat(payload["event_datetime"])  # the work keeps its own start
    rows = {a.action: a.metadata_json for a in (await db.execute(select(m.AuditLog))).scalars()}
    assert rows["failure_episode.open"]["start_before_work"] is True
    assert datetime.fromisoformat(rows["report.create"]["stop_started_at"]) == utc(ep.started_at)


async def test_the_stop_cannot_begin_at_or_after_the_work(api, db, world, kinds):
    payload = body(world, kinds, stop=2)
    await refused(api, payload, "stop_start_not_before_work")
    await refused(api, {**payload, "stop_started_at": payload["event_datetime"]}, "stop_start_not_before_work")
    assert await count(db, m.FailureEpisode) == 0 and await count(db, m.Report) == 0


async def test_an_earlier_start_never_overlaps_the_previous_stop(api, db, world, kinds):
    first = body(world, kinds, "RESTORED", work=10, end=8)
    assert (await api.post("/reports", "ali", json=first)).status_code == 201
    for outcome in ("STOPPED", "RESTORED"):
        await refused(api, body(world, kinds, outcome, stop=9), "episode_overlap")
    touching = body(world, kinds, stop_started_at=first["ended_at"])
    r = await api.post("/reports", "ali", json=touching)
    assert r.status_code == 201, r.text


async def test_only_a_report_that_opens_a_stop_with_work_takes_it(api, db, world, kinds):
    await refused(api, body(world, kinds, stop=10, end=None, people=False, stop_notice_only=True), "stop_start_not_allowed")
    r = await api.post("/reports", "ali", json=body(world, kinds, work=8, end=7))
    ep = r.json()["episode_id"]
    for outcome in ("STOPPED", "RESTORED"):  # SESSION, RESTORE: an existing stop is moved only by a correction
        await refused(api, body(world, kinds, outcome, ep, stop=10), "stop_start_not_allowed")
    topic = body(world, kinds, stop=10, report_type_id=kinds["TOPIC"].id, failure_outcome=None, failure_causes=[])
    await refused(api, topic, "failure_outcome_not_allowed")


async def test_the_draft_keeps_what_was_typed(api, db, world, kinds):
    payload = {"stop_timing": "EARLIER", "stop_entry": "BEFORE", "stop_before_hours": "۲", "stop_before_minutes": "30"}
    created = await api.post("/reports/drafts", "ali", json={"payload": payload})
    assert created.status_code == 201, created.text
    stored = (await api.get("/reports/drafts", "ali")).json()[0]["payload"]
    assert {k: stored[k] for k in payload} == payload
