"""redesign-failure-summary: the derived failure summary (SQLite, real routers, real login). The labor-visibility and group
boundaries are the point of this file: every one of them has a mutation check recorded in docs/report-creation.md."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import update

import app.models as m
from app.services import failure_summary as fs
from app.services.runtime_settings import OperatingHours
from tests import factories as f
from tests.test_failure_episodes import fb

pytestmark = pytest.mark.asyncio
NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


@pytest_asyncio.fixture
async def kinds(db, world):
    out = {c: await f.system_type(db, c) for c in ("FAILURE", "MONITORING", "TOPIC")}
    out["cause"] = await f.failure_type(db, "خرابی قطعه")
    out["cause2"] = await f.failure_type(db, "خارج شدن از تنظیم")
    out["action"] = await f.restore_action(db, "تعویض قطعه")
    await db.commit()
    return out


@pytest_asyncio.fixture
async def bob(db, world):
    u = await f.user(db, "bob", "USER", [world.elv])
    await db.commit()
    return u


async def post(api, who, body):
    r = await api.post("/reports", who, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def stopped_and_restored(api, world, kinds, *, restorer="exp", participants=None, equipment=None):
    """OPEN by ali (no people), RESTORE by `restorer` (session 3..1 h ago) -> the closed episode id."""
    ep = (await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=6, equipment=equipment)))["episode_id"]
    over = {} if participants is None else {"participants": participants}
    await post(api, restorer, fb(world, kinds, "RESTORED", ep, start_h=3, end_h=1, equipment=equipment, **over))
    return ep


async def test_stats_cutoff_is_the_start_of_the_tehran_day():
    # 2026-12-20 10:00 UTC = 13:30 Tehran (UTC+3:30, no DST) -> midnight of the 20th in Tehran = 19th 20:30 UTC
    assert fs.stats_cutoff(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 19, 20, 30, tzinfo=timezone.utc)
    # 21:00 UTC on the 19th is already 00:30 on the 20th in Tehran
    assert fs.stats_cutoff(datetime(2026, 12, 19, 21, 0, tzinfo=timezone.utc)) == datetime(2026, 12, 19, 20, 30, tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------ the stopped list
async def test_stopped_list_is_scoped_by_the_episode_group(api, db, world, kinds):
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False))
    await post(api, "omid", fb(world, kinds, "STOPPED", people=False, equipment=world.d1))
    seen = {}
    for who in ("ali", "omid", "exp", "boss", "aud"):
        r = await api.get("/failure-summary/stopped", who)
        assert r.status_code == 200, r.text
        seen[who] = sorted(x["equipment"]["code"] for x in r.json())
    assert seen == {"ali": ["ELV-1"], "omid": ["DOOR-1"], "exp": ["ELV-1"], "boss": ["DOOR-1", "ELV-1"], "aud": ["DOOR-1", "ELV-1"]}
    item = (await api.get("/failure-summary/stopped", "ali")).json()[0]
    assert item["causes"][0]["name"] == "خرابی قطعه" and item["opening_report"]["report_number"] and "participants" not in item


async def test_a_restored_equipment_leaves_the_list_and_anonymous_is_refused(api, db, world, kinds):
    await stopped_and_restored(api, world, kinds)
    assert (await api.get("/failure-summary/stopped", "ali")).json() == []
    assert (await api.get("/failure-summary/stopped", None)).status_code in (401, 403)


async def test_the_opening_report_is_not_named_when_the_viewer_cannot_see_it(api, db, world, kinds):
    data = await post(api, "ali", fb(world, kinds, "STOPPED", people=False))
    await db.execute(update(m.Report).where(m.Report.id == data["id"]).values(group_id=world.door.id))  # e.g. filed in another group
    await db.commit()
    (item,) = (await api.get("/failure-summary/stopped", "ali")).json()
    assert item["opening_report"] is None  # the episode is his; the report is not
    (full,) = (await api.get("/failure-summary/stopped", "boss")).json()
    assert full["opening_report"]["id"] == data["id"]


# ------------------------------------------------------------------------------------------ open-episode figures
async def test_an_open_episode_is_counted_only_up_to_the_end_of_the_previous_day(api, db, world, kinds, monkeypatch):
    monkeypatch.setattr(fs, "get_operating_hours", lambda db: _all_day())  # every minute is an operating minute
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=6))
    started = (await api.get("/failure-summary/stopped", "boss")).json()[0]["started_at"]
    start = datetime.fromisoformat(started)
    start = start if start.tzinfo else start.replace(tzinfo=timezone.utc)

    monkeypatch.setattr(fs, "stats_cutoff", lambda now: start + timedelta(hours=1))
    (item,) = (await api.get("/failure-summary/stopped", "boss")).json()
    assert item["counted_downtime_minutes"] == 60 and 359 <= item["downtime_so_far_minutes"] <= 361

    monkeypatch.setattr(fs, "stats_cutoff", lambda now: start - timedelta(hours=1))  # the stop began TODAY: nothing counts yet
    (item,) = (await api.get("/failure-summary/stopped", "boss")).json()
    assert item["counted_downtime_minutes"] == 0 and item["downtime_so_far_minutes"] >= 359


async def _all_day():
    return OperatingHours(0, 1440)


async def test_a_closed_episode_counts_its_whole_downtime(api, db, world, kinds, monkeypatch):
    monkeypatch.setattr(fs, "get_operating_hours", lambda db: _all_day())
    ep = await stopped_and_restored(api, world, kinds)
    monkeypatch.setattr(fs, "stats_cutoff", lambda now: NOW() - timedelta(days=30))  # irrelevant for a closed episode
    s = (await api.get(f"/failure-summary/episodes/{ep}", "boss")).json()
    assert not s["is_open"] and s["downtime_so_far_minutes"] is None
    assert s["downtime_minutes"] == s["counted_downtime_minutes"] and 298 <= s["downtime_minutes"] <= 302  # 6 h .. 1 h ago


# ------------------------------------------------------------------------------------------ one episode in full
async def test_the_summary_shows_times_chips_roles_and_nothing_of_other_groups(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds)
    s = (await api.get(f"/failure-summary/episodes/{ep}", "ali")).json()
    assert [r["episode_role"] for r in s["reports"]] == ["OPEN", "RESTORE"] and s["reports_complete"] is True
    assert s["causes"][0]["name"] == "خرابی قطعه" and s["actions"][0]["name"] == "تعویض قطعه"
    assert s["equipment"]["code"] == "ELV-1" and s["group"]["code"] == "ELV"
    for who in ("omid",):  # another group: the same answer as for a missing episode
        r = await api.get(f"/failure-summary/episodes/{ep}", who)
        assert r.status_code == 404 and r.json()["detail"] == "episode_not_found"
    assert (await api.get("/failure-summary/episodes/99999", "boss")).status_code == 404


async def test_labor_is_visible_exactly_as_in_the_reports_list(api, db, world, kinds, bob):
    # the restore report is created by the EXPERT and lists ali (60) and bob (90)
    ep = await stopped_and_restored(api, world, kinds, participants=[{"user_id": world.ali.id, "minutes": 60}, {"user_id": bob.id, "minutes": 90}])
    view = {who: (await api.get(f"/failure-summary/episodes/{ep}", who)).json() for who in ("ali", "bob", "exp", "boss", "aud")}
    restore = lambda s: next(r for r in s["reports"] if r["episode_role"] == "RESTORE")  # noqa: E731
    # a USER who is only a participant of a report created by someone else sees his OWN row and nothing else
    assert restore(view["bob"])["my_minutes"] is None and restore(view["bob"])["total_minutes"] is None and restore(view["bob"])["people_count"] is None  # restricted row: no minutes in it
    assert view["bob"]["my_minutes_total"] == 90 and view["bob"]["person_minutes_total"] is None
    assert restore(view["ali"])["my_minutes"] is None and restore(view["ali"])["total_minutes"] is None  # he did not create it
    assert view["ali"]["person_minutes_total"] is None
    # the opening report (created by ali, nobody on it) is fully visible to him but the restore is not -> no episode total
    for who in ("exp", "boss", "aud"):
        assert restore(view[who])["total_minutes"] == 150 and view[who]["person_minutes_total"] == 150, who
    assert "participants" not in restore(view["bob"]) and "participants" not in view["ali"]
    assert [r["my_minutes"] for r in view["ali"]["reports"]] == [None, None]
    # redesign-visibility: a colleague's report carries no end time, creation time or lock state for a USER (start + end = hours)
    for who in ("ali", "bob"):
        row = restore(view[who])
        assert row["restricted"] is True and row["ended_at"] is None and row["created_at"] is None and row["is_locked"] is None, who
    assert restore(view["exp"])["restricted"] is False and restore(view["exp"])["ended_at"] is not None
    assert next(r for r in view["ali"]["reports"] if r["episode_role"] == "OPEN")["restricted"] is False  # his own report
    assert all(r["total_minutes"] is None for r in view["bob"]["reports"] if r["episode_role"] == "RESTORE")


async def test_a_user_sees_a_total_only_when_he_created_every_report(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds, restorer="ali")  # ali creates both; he and nobody else is on the restore
    s = (await api.get(f"/failure-summary/episodes/{ep}", "ali")).json()
    assert s["person_minutes_total"] == 60 and s["my_minutes_total"] == 60


async def test_hidden_reports_hide_the_total_and_set_the_incomplete_flag(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds)
    restore_id = (await api.get(f"/failure-summary/episodes/{ep}", "boss")).json()["reports"][1]["id"]
    await db.execute(update(m.Report).where(m.Report.id == restore_id).values(group_id=world.door.id))  # a report of another group
    await db.commit()
    for who in ("exp", "ali"):
        s = (await api.get(f"/failure-summary/episodes/{ep}", who)).json()
        assert [r["episode_role"] for r in s["reports"]] == ["OPEN"] and s["reports_complete"] is False and s["person_minutes_total"] is None, who
    boss = (await api.get(f"/failure-summary/episodes/{ep}", "boss")).json()
    assert boss["reports_complete"] is True and boss["person_minutes_total"] == 60


async def test_a_deleted_report_is_neither_shown_nor_counted_as_hidden(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds)
    opener = (await api.get(f"/failure-summary/episodes/{ep}", "boss")).json()["reports"][0]["id"]
    await db.execute(update(m.Report).where(m.Report.id == opener).values(is_active=False))
    await db.commit()
    s = (await api.get(f"/failure-summary/episodes/{ep}", "exp")).json()
    assert [r["episode_role"] for r in s["reports"]] == ["RESTORE"] and s["reports_complete"] is True


async def test_a_rename_of_a_chip_shows_in_the_summary(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds)
    await db.execute(update(m.FailureType).where(m.FailureType.id == kinds["cause"].id).values(name="شکستن بلبرینگ"))
    await db.commit()
    assert (await api.get(f"/failure-summary/episodes/{ep}", "ali")).json()["causes"][0]["name"] == "شکستن بلبرینگ"


# ------------------------------------------------------------------------------------------ equipment page
async def test_equipment_state_ok_stopped_and_recent(api, db, world, kinds):
    r = await api.get(f"/failure-summary/equipment/{world.e1.id}", "ali")
    assert r.status_code == 200 and r.json()["state"] == "OK" and r.json()["open_episode"] is None and r.json()["recent_closed"] == []
    await stopped_and_restored(api, world, kinds)
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=0.5))
    s = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "ali")).json()
    assert s["state"] == "STOPPED" and s["open_episode"]["is_open"] and len(s["recent_closed"]) == 1
    compact = s["recent_closed"][0]  # not computed means null, never a false zero or a false «incomplete»
    assert compact["reports"] is None and compact["reports_complete"] is None and compact["my_minutes_total"] is None
    assert compact["person_minutes_total"] is None and compact["downtime_minutes"] >= 0
    assert [x["episode_role"] for x in s["open_episode"]["reports"]] == ["OPEN"]


async def test_equipment_state_respects_the_equipment_scope(api, db, world, kinds):
    for who, code in (("omid", world.e1.id), ("ali", world.d1.id)):
        r = await api.get(f"/failure-summary/equipment/{code}", who)
        assert r.status_code == 404 and r.json()["detail"] == "equipment_not_found"
    for who in ("boss", "aud"):
        assert (await api.get(f"/failure-summary/equipment/{world.d1.id}", who)).status_code == 200
    assert (await api.get("/failure-summary/equipment/99999", "boss")).status_code == 404


async def test_the_failure_summary_is_read_only(api, db, world, kinds):
    ep = await stopped_and_restored(api, world, kinds)
    for path in (f"/failure-summary/episodes/{ep}", "/failure-summary/stopped", f"/failure-summary/equipment/{world.e1.id}"):
        for method in ("post", "put", "delete"):
            assert (await getattr(api, method)(path, "boss")).status_code in (404, 405), (method, path)


async def test_chips_keep_their_order_so_the_first_is_the_main_one(api, db, world, kinds):
    body = fb(world, kinds, "STOPPED", people=False, failure_causes=[{"item_id": kinds["cause2"].id}, {"other_text": "صدای غیرعادی"}, {"item_id": kinds["cause"].id}])
    ep = (await post(api, "ali", body))["episode_id"]
    names = lambda chips: [c["name"] or c["text"] for c in chips]  # noqa: E731
    assert names((await api.get(f"/failure-summary/episodes/{ep}", "ali")).json()["causes"]) == ["خارج شدن از تنظیم", "صدای غیرعادی", "خرابی قطعه"]
    assert names((await api.get("/failure-summary/stopped", "ali")).json()[0]["causes"]) == ["خارج شدن از تنظیم", "صدای غیرعادی", "خرابی قطعه"]


async def test_a_hidden_open_episode_still_makes_the_equipment_stopped(api, db, world, kinds):
    ep = (await post(api, "ali", fb(world, kinds, "STOPPED", people=False)))["episode_id"]
    await db.execute(update(m.Equipment).where(m.Equipment.id == world.e1.id).values(group_id=world.door.id))  # management moved it
    await db.commit()
    s = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "omid")).json()  # a DOOR viewer: equipment yes, episode (ELV) no
    assert s["state"] == "STOPPED" and s["open_episode"] is None and s["recent_closed"] == []
    assert (await api.get(f"/failure-summary/episodes/{ep}", "omid")).status_code == 404
    assert (await api.get(f"/failure-summary/equipment/{world.e1.id}", "boss")).json()["open_episode"]["id"] == ep


async def test_an_episode_is_never_both_open_and_recently_closed(api, db, world, kinds):
    await stopped_and_restored(api, world, kinds)
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=0.5))
    s = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "boss")).json()
    assert s["open_episode"]["id"] not in [x["id"] for x in s["recent_closed"]] and len(s["recent_closed"]) == 1


async def test_a_summary_is_rebuilt_when_the_episode_changed_between_the_reads(api, db, world, kinds, monkeypatch):
    ep = (await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=6)))["episode_id"]
    builds, real_build, real_fp = [], fs._build, fs._fingerprint
    calls = {"n": 0}

    async def fake_fp(db_, ids):  # the first «after» fingerprint differs: a writer committed in between
        calls["n"] += 1
        return ((0, None, 99),) if calls["n"] == 2 else await real_fp(db_, ids)

    async def spy(*a, **k):
        builds.append(1)
        return await real_build(*a, **k)

    monkeypatch.setattr(fs, "_fingerprint", fake_fp)
    monkeypatch.setattr(fs, "_build", spy)
    assert (await api.get(f"/failure-summary/episodes/{ep}", "boss")).status_code == 200
    assert len(builds) == 2


async def test_the_recent_history_applies_visibility_before_the_limit(api, db, world, kinds):
    """Review F-01: the newest episodes belong to a group the viewer cannot see; the five OLDER visible ones must still come."""
    await db.execute(update(m.Equipment).where(m.Equipment.id == world.e1.id).values(group_id=world.door.id))  # omid (DOOR) sees the equipment
    base, ids = NOW() - timedelta(hours=60), []
    for i in range(11):  # oldest -> newest, 1 h long, 2 h apart; the five oldest are DOOR episodes, the six newest ELV ones
        ep = m.FailureEpisode(equipment_id=world.e1.id, group_id=(world.door if i < 5 else world.elv).id,
                              started_at=base + timedelta(hours=2 * i), ended_at=base + timedelta(hours=2 * i + 1))
        db.add(ep)
        await db.flush()
        ids.append(ep.id)
    db.add(m.FailureEpisode(equipment_id=world.e1.id, group_id=world.elv.id, started_at=NOW() - timedelta(hours=1)))  # open, hidden (ELV)
    await db.commit()
    s = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "omid")).json()
    assert [x["id"] for x in s["recent_closed"]] == ids[4::-1]  # the five visible ones, newest first
    assert not {x["id"] for x in s["recent_closed"]} & set(ids[5:])  # never an invisible one
    assert s["state"] == "STOPPED" and s["open_episode"] is None  # open detection is independent of visibility
    boss = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "boss")).json()
    assert [x["id"] for x in boss["recent_closed"]] == ids[:5:-1] and boss["open_episode"] is not None  # all visible: the five newest
    ali = (await api.get(f"/failure-summary/equipment/{world.e1.id}", "ali")).status_code
    assert ali == 404  # ali (ELV) no longer sees the moved equipment at all


async def test_equipment_counts_follow_the_viewers_visibility(api, db, world, kinds):
    path = f"/failure-summary/equipment/{world.e1.id}"
    ep = await stopped_and_restored(api, world, kinds)
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=0.5))  # an open stop is not a closed one
    s = (await api.get(path, "ali")).json()
    assert (s["report_count"], s["closed_count"]) == (3, 1)
    # a report and an episode frozen in another group are not counted for a group-scoped viewer
    await db.execute(update(m.Report).where(m.Report.episode_id == ep).values(group_id=world.door.id))
    await db.execute(update(m.FailureEpisode).where(m.FailureEpisode.id == ep).values(group_id=world.door.id))
    await db.commit()
    s = (await api.get(path, "ali")).json()
    assert (s["report_count"], s["closed_count"]) == (1, 0)
    s = (await api.get(path, "boss")).json()
    assert (s["report_count"], s["closed_count"]) == (3, 1)


async def test_equipment_list_marks_and_filters_stopped_equipment(api, db, world, kinds):
    async def codes(who, **params):
        r = await api.get("/equipment", who, params=params)
        assert r.status_code == 200, r.text
        return r.json()["total"], {x["equipment_code"]: x["is_stopped"] for x in r.json()["items"]}

    total, before = await codes("ali")
    assert not any(before.values())
    await stopped_and_restored(api, world, kinds)
    assert not any((await codes("ali"))[1].values())  # a closed stop does not mark it
    await post(api, "ali", fb(world, kinds, "STOPPED", people=False, start_h=0.5))
    assert (await codes("ali", stopped=True)) == (1, {world.e1.equipment_code: True})
    n, others = await codes("ali", stopped=False)
    assert n == total - 1 and world.e1.equipment_code not in others and not any(others.values())
    assert (await api.get(f"/equipment/{world.e1.id}", "ali")).json()["is_stopped"] is True
    assert world.e1.equipment_code not in (await codes("omid", stopped=True))[1]  # other group: still not listed


async def reports_of(db, episode_id):
    from sqlalchemy import select

    from app.models import Report
    return (await db.execute(select(Report).where(Report.episode_id == episode_id).order_by(Report.id))).scalars().all()


async def test_report_detail_carries_the_outcome_and_chips_for_the_copied_text(api, db, world, kinds):
    opened, restored = await reports_of(db, await stopped_and_restored(api, world, kinds))
    first = (await api.get(f"/reports/{opened.id}", "ali")).json()["failure"]
    last = (await api.get(f"/reports/{restored.id}", "ali")).json()["failure"]
    assert first["role"] == "OPEN" and first["causes"] and first["actions"] == []  # the opener never claims the restore
    assert last["role"] == "RESTORE" and last["causes"] == first["causes"] and last["actions"]


async def test_report_detail_hides_chips_of_a_stop_of_another_group(api, db, world, kinds):
    from app.models.failure_episode import FailureEpisode
    episode_id = await stopped_and_restored(api, world, kinds)
    opened, _ = await reports_of(db, episode_id)
    episode = await db.get(FailureEpisode, episode_id)
    episode.group_id = world.door.id  # as after a move of stopped equipment: the report stays visible, the stop does not
    await db.commit()
    body = (await api.get(f"/reports/{opened.id}", "ali")).json()["failure"]
    assert body == {"role": "OPEN", "episode_id": None, "causes": [], "actions": []}
    assert (await api.get(f"/reports/{opened.id}", "boss")).json()["failure"]["causes"]
