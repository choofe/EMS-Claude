"""redesign-corrections — MANAGEMENT-only corrections of a failure episode (SQLite, through the real routers). Locks and
races are proven on PostgreSQL in tests/postgres/test_episode_corrections_pg.py."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, update

import app.models as m
from tests import factories as f
from tests.test_failure_episodes import fb, episodes

pytestmark = pytest.mark.asyncio
NOW = lambda: datetime.now(timezone.utc)  # noqa: E731
z = lambda t: t if t is None or t.endswith("+00:00") else t + "+00:00"  # SQLite serves naive UTC; PostgreSQL serves aware values  # noqa: E731
ago = lambda h: (NOW() - timedelta(hours=h)).isoformat()  # noqa: E731


@pytest_asyncio.fixture
async def kinds(db, world):
    out = {c: await f.system_type(db, c) for c in ("FAILURE", "MONITORING", "TOPIC")}
    out["cause"] = await f.failure_type(db, "خرابی قطعه")
    out["cause2"] = await f.failure_type(db, "خارج شدن از تنظیم")
    out["action"] = await f.restore_action(db, "تعویض قطعه")
    out["action2"] = await f.restore_action(db, "تنظیم مجدد")
    await db.commit()
    return out


async def closed_episode(api, world, kinds, *, open_h=6, restore_h=3, end_h=1, equipment=None):
    """OPEN report (session start open_h ago, no end) then RESTORE report (session restore_h..end_h ago):
    the episode spans open_h .. end_h ago. Returns the episode id."""
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", start_h=open_h, people=False, equipment=equipment))
    assert r.status_code == 201, r.text
    ep = r.json()["episode_id"]
    r2 = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=restore_h, end_h=end_h, equipment=equipment))
    assert r2.status_code == 201, r2.text
    return ep


async def open_episode(api, world, kinds, *, open_h=6, equipment=None):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", start_h=open_h, people=False, equipment=equipment))
    assert r.status_code == 201, r.text
    return r.json()["episode_id"]


async def get(api, ep):
    r = await api.get(f"/failure-episodes/{ep}", "boss")
    assert r.status_code == 200, r.text
    return r.json()


async def correct(api, ep, who="boss", reason="تصحیح ساعت", stamp=None, **body):
    if stamp is None:
        stamp = (await get(api, ep))["updated_at"]
    return await api.post(f"/failure-episodes/{ep}/corrections", who, json={"reason": reason, "expected_updated_at": stamp, **body})


async def audits(db):
    return (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.correct").order_by(m.AuditLog.id))).scalars().all()


# ---------------------------------------------------------------- access
async def test_only_management_may_read_or_correct(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    stamp = (await get(api, ep))["updated_at"]
    body = {"reason": "x", "expected_updated_at": stamp, "started_at": ago(7)}
    for who in ("ali", "exp", "aud", "omid"):
        assert (await api.get(f"/failure-episodes/{ep}", who)).status_code == 403
        assert (await api.post(f"/failure-episodes/{ep}/corrections", who, json=body)).status_code == 403
    assert (await api.get(f"/failure-episodes/{ep}")).status_code == 401
    assert (await api.get("/failure-episodes/9999", "boss")).status_code == 404
    assert (await api.post("/failure-episodes/9999/corrections", "boss", json=body)).json()["detail"] == "episode_not_found"
    assert (await api.post(f"/failure-episodes/{ep}/corrections", "boss", json={**body, "equipment_id": 1})).status_code == 422  # unknown field
    assert (await audits(db)) == [] and (await episodes(db))[0].started_at is not None


# ---------------------------------------------------------------- times
async def test_extending_both_ends_is_audited_with_before_after_and_downtime(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    before = await get(api, ep)
    r = await correct(api, ep, started_at=ago(8), ended_at=ago(0.5))
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["started_at"] != before["started_at"] and after["ended_at"] != before["ended_at"]
    assert after["updated_at"] != before["updated_at"] and after["start_entered_at_restore"] is False
    (row,) = await audits(db)
    meta = row.metadata_json
    assert row.actor_id == world.boss.id and row.entity_id == ep
    assert meta["reason"] == "تصحیح ساعت" and meta["changed"] == ["started_at", "ended_at"]
    assert meta["before"]["downtime_minutes"] == before["downtime_minutes"] and meta["after"]["downtime_minutes"] == after["downtime_minutes"]
    assert meta["before"]["started_at"] != meta["after"]["started_at"] and meta["before"]["causes"] == meta["after"]["causes"]
    assert "participants" not in str(meta) and "minutes" not in meta["before"].keys() - {"downtime_minutes"}
    # the reports' own sessions are untouched: the times live on the episode only
    reps = (await db.execute(select(m.Report).where(m.Report.episode_id == ep))).scalars().all()
    assert len(reps) == 2


async def test_shortening_the_start_is_refused_and_lists_the_reports(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    before = await get(api, ep)
    r = await correct(api, ep, started_at=ago(5))  # the opening report's session began 6 h ago
    assert r.status_code == 422 and r.json()["detail"]["code"] == "episode_excludes_reports"
    (bad,) = r.json()["detail"]["reports"]
    assert bad["sides"] == ["START"] and bad["report_number"] and bad["person_minutes"] == 0 and bad["ended_at"] is None
    assert await get(api, ep) == before and await audits(db) == []  # nothing written


async def test_shortening_the_end_is_refused_and_shows_person_minutes(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    r = await correct(api, ep, ended_at=ago(2))  # the restoring report's session ended 1 h ago, with 60 person-minutes
    assert r.status_code == 422 and r.json()["detail"]["code"] == "episode_excludes_reports"
    (bad,) = r.json()["detail"]["reports"]
    assert bad["sides"] == ["END"] and bad["person_minutes"] == 60 and r.json()["detail"]["total"] == 1


async def test_a_session_report_between_the_ends_is_also_protected(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=4, end_h=3))
    assert r.status_code == 201, r.text
    ok = await correct(api, ep, started_at=ago(7))
    assert ok.status_code == 200
    bad = await correct(api, ep, started_at=ago(3.5))  # after the opener AND after the session's start
    assert bad.json()["detail"]["code"] == "episode_excludes_reports"
    assert {x["sides"][0] for x in bad.json()["detail"]["reports"]} == {"START"}


async def test_open_episode_only_its_start_and_never_closed_or_reopened(api, db, world, kinds):
    done = await closed_episode(api, world, kinds, open_h=20, restore_h=19, end_h=18)
    ep = await open_episode(api, world, kinds)
    assert (await correct(api, ep, started_at=ago(7))).status_code == 200
    r = await correct(api, ep, ended_at=ago(1))
    assert r.status_code == 422 and r.json()["detail"] == "episode_open_cannot_close"
    r = await correct(api, done, ended_at=None)
    assert r.status_code == 422 and r.json()["detail"] == "episode_reopen_not_allowed"
    assert (await get(api, done))["ended_at"] is not None


async def test_future_and_reversed_times(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    r = await correct(api, ep, ended_at=(NOW() + timedelta(hours=1)).isoformat())
    assert r.json()["detail"] == "episode_time_in_future"
    assert (await correct(api, ep, started_at=(NOW() + timedelta(hours=1)).isoformat())).json()["detail"] == "episode_time_in_future"
    r = await correct(api, ep, started_at=ago(0.5))  # after the end (1 h ago)
    assert r.json()["detail"] == "end_before_start"
    assert (await correct(api, ep, started_at="2026-01-01T10:00:00")).status_code == 422  # no offset: refused, not guessed
    assert await audits(db) == []


async def test_overlap_with_the_neighbours_is_refused_but_touching_is_fine(api, db, world, kinds):
    a = await closed_episode(api, world, kinds, open_h=20, restore_h=19, end_h=18)
    b = await closed_episode(api, world, kinds, open_h=10, restore_h=9, end_h=8)
    a_end = (await get(api, a))["ended_at"]
    b_start = (await get(api, b))["started_at"]
    r = await correct(api, b, started_at=ago(19))                       # eats into A
    assert r.status_code == 422 and r.json()["detail"] == "episode_overlap"
    r = await correct(api, a, ended_at=ago(15))                          # A grows to 15 h ago, still before B (10 h)
    assert r.status_code == 200
    r = await correct(api, a, ended_at=ago(9))                           # A would swallow B's start
    assert r.json()["detail"] == "episode_overlap"
    assert (await correct(api, b, started_at=z((await get(api, a))["ended_at"]))).status_code == 200  # touching: allowed
    assert a_end and b_start


async def test_an_open_neighbour_blocks_a_later_end(api, db, world, kinds):
    a = await closed_episode(api, world, kinds, open_h=20, restore_h=19, end_h=18)
    await open_episode(api, world, kinds, open_h=10)  # B: open, started 10 h ago
    assert (await correct(api, a, ended_at=ago(11))).status_code == 200
    assert (await correct(api, a, ended_at=ago(9))).json()["detail"] == "episode_overlap"


async def test_instant_episode_keeps_its_data_quality_flag(api, db, world, kinds):
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", None, start_h=4, end_h=2))
    assert r.status_code == 201, r.text
    ep = r.json()["episode_id"]
    assert (await get(api, ep))["start_entered_at_restore"] is True
    assert (await correct(api, ep, started_at=ago(5))).status_code == 200
    assert (await get(api, ep))["start_entered_at_restore"] is True  # records how it was ORIGINALLY entered


# ---------------------------------------------------------------- stale, reason, no change
async def test_stale_form_is_409_and_a_used_stamp_cannot_be_reused(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    stamp = (await get(api, ep))["updated_at"]
    assert (await correct(api, ep, stamp="2020-01-01T00:00:00+00:00", started_at=ago(8))).json()["detail"] == "episode_changed"
    assert (await correct(api, ep, stamp=stamp, started_at=ago(8))).status_code == 200
    r = await correct(api, ep, stamp=stamp, started_at=ago(9))
    assert r.status_code == 409 and r.json()["detail"] == "episode_changed"
    assert len(await audits(db)) == 1


async def test_a_restore_after_the_form_was_loaded_makes_it_stale(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    # SQLite's CURRENT_TIMESTAMP has one-second resolution (PostgreSQL's now() does not): age the stamp so the test is not a coin toss
    await db.execute(update(m.FailureEpisode).values(updated_at=NOW() - timedelta(days=1)))
    await db.commit()
    stamp = (await get(api, ep))["updated_at"]
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=3, end_h=1))
    assert r.status_code == 201
    assert (await correct(api, ep, stamp=stamp, started_at=ago(7))).json()["detail"] == "episode_changed"


async def test_reason_is_mandatory_and_trimmed(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    stamp = (await get(api, ep))["updated_at"]
    url = f"/failure-episodes/{ep}/corrections"
    assert (await api.post(url, "boss", json={"expected_updated_at": stamp, "started_at": ago(8)})).status_code == 422
    for bad in ("   ", "x" * 201):
        assert (await correct(api, ep, stamp=stamp, reason=bad, started_at=ago(8))).json()["detail"] == "invalid_reason"
    assert (await correct(api, ep, stamp=stamp, reason="  غلط   تایپی  ", started_at=ago(8))).status_code == 200
    assert (await audits(db))[0].metadata_json["reason"] == "غلط تایپی"


async def test_a_correction_that_changes_nothing_is_refused(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    cur = await get(api, ep)
    for body in ({}, {"started_at": z(cur["started_at"])}, {"ended_at": z(cur["ended_at"]), "causes": [{"item_id": kinds["cause"].id}]}):
        r = await correct(api, ep, **body)
        assert r.status_code == 422 and r.json()["detail"] == "no_change"
    assert await audits(db) == []


# ---------------------------------------------------------------- chips
async def test_chips_are_replaced_as_a_whole_with_the_first_as_main(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    r = await correct(api, ep, causes=[{"item_id": kinds["cause2"].id}, {"item_id": kinds["cause"].id}, {"other_text": "  سنسور   در "}],
                      actions=[{"other_text": "اصلاح سیم‌کشی"}])
    assert r.status_code == 200, r.text
    out = r.json()
    assert [c["item_id"] for c in out["causes"]] == [kinds["cause2"].id, kinds["cause"].id, None] and out["causes"][2]["text"] == "سنسور در"
    assert out["actions"] == [{"item_id": None, "name": None, "text": "اصلاح سیم‌کشی"}]
    rows = (await db.execute(select(m.EpisodeTag).where(m.EpisodeTag.episode_id == ep).order_by(m.EpisodeTag.kind, m.EpisodeTag.position))).scalars().all()
    assert [(t.kind, t.position) for t in rows] == [("ACTION", 1), ("CAUSE", 1), ("CAUSE", 2), ("CAUSE", 3)]
    meta = (await audits(db))[0].metadata_json
    assert meta["changed"] == ["causes", "actions"] and meta["before"]["causes"] == [{"item_id": kinds["cause"].id}]
    assert meta["after"]["causes"][0] == {"item_id": kinds["cause2"].id} and meta["before"]["started_at"] == meta["after"]["started_at"]


async def test_chip_only_correction_changes_the_stamp(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    before = (await get(api, ep))["updated_at"]
    assert (await correct(api, ep, causes=[{"item_id": kinds["cause2"].id}])).status_code == 200
    assert (await get(api, ep))["updated_at"] != before


async def test_chip_rules(api, db, world, kinds):
    closed = await closed_episode(api, world, kinds)
    opened = await open_episode(api, world, kinds, open_h=0.5)
    r = await correct(api, closed, causes=[])
    assert r.json()["detail"] == "failure_cause_required"
    assert (await correct(api, closed, actions=[])).json()["detail"] == "restore_action_required"
    four = [{"other_text": f"م{i}"} for i in range(4)]
    assert (await correct(api, closed, causes=four)).json()["detail"]["code"] == "too_many_tags"
    assert (await correct(api, closed, causes=[{"item_id": kinds["cause"].id}, {"item_id": kinds["cause"].id}])).json()["detail"]["code"] == "tag_duplicate"
    assert (await correct(api, closed, causes=[{"item_id": kinds["action"].id + 999}])).json()["detail"]["code"] == "tag_item_unavailable"
    assert (await correct(api, closed, causes=None)).json()["detail"] == "invalid_tags"
    r = await correct(api, opened, actions=[{"item_id": kinds["action"].id}])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "failure_tags_not_allowed"
    assert await audits(db) == []


async def test_existing_deactivated_chip_is_kept_but_a_new_inactive_one_is_refused(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    assert (await api.post(f"/failure-types/{kinds['cause'].id}/deactivate", "boss")).status_code == 200
    assert (await api.post(f"/failure-types/{kinds['cause2'].id}/deactivate", "boss")).status_code == 200
    r = await correct(api, ep, causes=[{"item_id": kinds["cause"].id}, {"other_text": "تکمیلی"}])  # the old one stays usable
    assert r.status_code == 200, r.text
    r = await correct(api, ep, causes=[{"item_id": kinds["cause"].id}, {"item_id": kinds["cause2"].id}])
    assert r.status_code == 422 and r.json()["detail"]["item_ids"] == [kinds["cause2"].id]


async def test_a_group_item_of_another_group_is_refused(api, db, world, kinds):
    other = await f.failure_type(db, "مخصوص درب", group=world.door)
    await db.commit()
    ep = await closed_episode(api, world, kinds)
    assert (await correct(api, ep, causes=[{"item_id": other.id}])).json()["detail"]["code"] == "tag_item_unavailable"


async def test_a_rename_shows_in_the_episode_view(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    assert (await get(api, ep))["causes"][0]["name"] == "خرابی قطعه"
    assert (await api.patch(f"/failure-types/{kinds['cause'].id}", "boss", json={"name": "خرابی قطعه مکانیکی"})).status_code == 200
    assert (await get(api, ep))["causes"][0]["name"] == "خرابی قطعه مکانیکی"


# ---------------------------------------------------------------- CodeRabbit PR #38
async def test_a_restore_may_not_close_the_episode_before_an_attached_session(api, db, world, kinds):
    """After a backward start correction `ended > episode start` no longer proves coverage: closing at 6.5 h ago would leave the
    opening report (session start 6 h ago) outside its own episode. The same submission was refused before the correction."""
    ep = await open_episode(api, world, kinds, open_h=6)
    late = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=7.5, end_h=6.5))
    assert late.status_code == 422 and late.json()["detail"]["code"] == "end_before_episode_start"  # base behaviour
    assert (await correct(api, ep, started_at=ago(8))).status_code == 200
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=7.5, end_h=6.5))
    assert r.status_code == 422 and r.json()["detail"] == "end_before_attached_session"  # no report-derived timestamp is leaked
    assert (await get(api, ep))["ended_at"] is None  # nothing was written
    ok = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=5, end_h=4))
    assert ok.status_code == 201


async def test_a_restore_may_not_end_before_a_work_session_or_an_opening_report_with_an_end(api, db, world, kinds):
    first = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", start_h=6, end_h=3))  # the opening report has an end
    ep = first.json()["episode_id"]
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=5, end_h=4))
    assert r.status_code == 422 and r.json()["detail"] == "end_before_attached_session"
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=3, end_h=2))).status_code == 201
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=4, end_h=2.5))  # ends before the work session's end (2 h ago)
    assert r.status_code == 422 and r.json()["detail"] == "end_before_attached_session"  # isolates the attached SESSION
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=2, end_h=1))).status_code == 201


async def test_every_excluded_report_is_listed_and_the_total_reconciles(api, db, world, kinds):
    ep = await open_episode(api, world, kinds, open_h=6)
    for _ in range(21):
        assert (await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=5, end_h=4))).status_code == 201
    r = await correct(api, ep, started_at=ago(1))
    detail = r.json()["detail"]
    assert detail["code"] == "episode_excludes_reports" and detail["total"] == 22 == len(detail["reports"])


async def test_an_extended_episode_can_be_shortened_back_while_every_session_stays_covered(api, db, world, kinds):
    ep = await closed_episode(api, world, kinds)
    original = await get(api, ep)
    assert (await correct(api, ep, started_at=ago(8), ended_at=ago(0.5))).status_code == 200
    r = await correct(api, ep, started_at=z(original["started_at"]), ended_at=z(original["ended_at"]))
    assert r.status_code == 200 and r.json()["started_at"].replace("Z", "") == original["started_at"]  # naive on SQLite, "Z" when just written
    assert (await correct(api, ep, started_at=ago(5))).json()["detail"]["code"] == "episode_excludes_reports"  # but never past a report


async def test_the_response_is_built_before_the_locks_are_released(api, db, world, kinds, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.services import episode_corrections as svc
    ep = await closed_episode(api, world, kinds)
    stamp = (await get(api, ep))["updated_at"]
    events, real_view, real_commit = [], svc._view, AsyncSession.commit

    async def view(*a, **k):
        events.append("view")
        return await real_view(*a, **k)

    async def commit(self, *a, **k):
        events.append("commit")
        return await real_commit(self, *a, **k)
    monkeypatch.setattr(svc, "_view", view)
    monkeypatch.setattr(AsyncSession, "commit", commit)
    assert (await correct(api, ep, stamp=stamp, started_at=ago(8))).status_code == 200
    assert events.index("view") < len(events) - 1 - events[::-1].index("commit") and events[-1] == "commit"  # no read after the last commit


async def test_a_session_or_restore_may_not_start_before_the_episode(api, db, world, kinds):
    """Supervisor's rule (2026-12-20): reports on a failure lie inside its episode; only the episode may be widened."""
    ep = await open_episode(api, world, kinds, open_h=6)
    for outcome, end_h in (("STOPPED", 5), ("RESTORED", 2)):
        r = await api.post("/reports", "ali", json=fb(world, kinds, outcome, ep, start_h=7, end_h=end_h))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "report_starts_before_episode", outcome
        assert r.json()["detail"]["episode_started_at"]
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=5.5, end_h=4.5))).status_code == 201
    # after MANAGEMENT widens the episode backwards the earlier session is inside it, a session before the NEW start still is not
    assert (await correct(api, ep, started_at=ago(8))).status_code == 200
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=7, end_h=6))).status_code == 201
    r = await api.post("/reports", "ali", json=fb(world, kinds, "STOPPED", ep, start_h=9, end_h=7))  # straddles the corrected start
    assert r.status_code == 422 and r.json()["detail"]["code"] == "report_starts_before_episode"
    assert (await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=4, end_h=3))).status_code == 201


async def test_a_time_correction_checks_both_boundaries_even_for_a_legacy_episode(api, db, world, kinds):
    """CodeRabbit round 3: an episode closed by an older writer BEFORE an attached session ended (or opened after it began) has an
    invalid UNCHANGED boundary; a one-sided correction must not be accepted and audited on top of it."""
    ep = await closed_episode(api, world, kinds)  # spans 6 h .. 1 h ago; the restoring session ended 1 h ago
    await db.execute(update(m.FailureEpisode).where(m.FailureEpisode.id == ep).values(ended_at=NOW() - timedelta(hours=2)))
    await db.commit()
    r = await correct(api, ep, started_at=ago(7))  # touches only the start; the unchanged end excludes the restoring report
    assert r.status_code == 422 and r.json()["detail"]["code"] == "episode_excludes_reports"
    assert [x["sides"] for x in r.json()["detail"]["reports"]] == [["END"]] and await audits(db) == []
    repaired = await correct(api, ep, started_at=ago(7), ended_at=ago(0.5))  # the manager repairs both boundaries together
    assert repaired.status_code == 200

    other = await f.equipment(db, "ELV-2", world.elv)
    await db.commit()
    ep2 = await closed_episode(api, world, kinds, equipment=other)
    await db.execute(update(m.FailureEpisode).where(m.FailureEpisode.id == ep2).values(started_at=NOW() - timedelta(hours=5)))
    await db.commit()
    r2 = await correct(api, ep2, ended_at=ago(0.5))  # touches only the end; the unchanged start excludes the opening report
    assert r2.status_code == 422 and r2.json()["detail"]["code"] == "episode_excludes_reports"
    # a chip-only correction stays unchecked
    assert (await correct(api, ep2, causes=[{"item_id": kinds["cause2"].id}])).status_code == 200
