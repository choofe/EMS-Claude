"""kpi-cause-edit: who may change the causes of a stop, the stale check, the audit and the restore form's change.
SQLite through the real routers; the race is proven on PostgreSQL in tests/postgres/test_episode_causes_pg.py."""
import pytest
from sqlalchemy import select, update

import app.models as m
from app.core.security import utcnow
from tests.test_episode_corrections import closed_episode, correct, get, kinds, open_episode  # noqa: F401
from tests.test_failure_episodes import fb

pytestmark = pytest.mark.asyncio


def one(item):
    return [{"item_id": item.id}]


async def change(api, ep, who, new, seen):
    return await api.put(f"/failure-episodes/{ep}/causes", who, json={"causes": new, "expected_causes": seen})


async def causes_of(db, ep):
    rows = (await db.execute(select(m.EpisodeTag).where(m.EpisodeTag.episode_id == ep, m.EpisodeTag.kind == "CAUSE")
                             .order_by(m.EpisodeTag.position).execution_options(populate_existing=True))).scalars()
    return [r.failure_type_id or r.other_text for r in rows]


async def audits(db):
    return (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.causes").order_by(m.AuditLog.id))).scalars().all()


@pytest.mark.parametrize("who", ["ali", "exp", "boss"])
async def test_open_stop_is_editable_by_whoever_may_file_on_it(api, db, world, kinds, who):
    ep = await open_episode(api, world, kinds)
    r = await change(api, ep, who, [{"item_id": kinds["cause2"].id}, {"other_text": "  رولر   "}], one(kinds["cause"]))
    assert r.status_code == 200, r.text
    assert [(c["item_id"], c["text"]) for c in r.json()["causes"]] == [(kinds["cause2"].id, None), (None, "رولر")]
    assert await causes_of(db, ep) == [kinds["cause2"].id, "رولر"]
    (row,) = await audits(db)
    assert row.actor_id == getattr(world, who).id and row.metadata_json["report_id"] is None
    assert row.metadata_json["before"] == [{"item_id": kinds["cause"].id}]
    assert row.metadata_json["after"] == [{"item_id": kinds["cause2"].id}, {"text": "رولر"}]


@pytest.mark.parametrize("who,status", [("ali", 403), ("aud", 403), ("omid", 404), ("exp", 200), ("boss", 200)])
async def test_closed_stop_only_its_expert_and_management(api, db, world, kinds, who, status):
    ep = await closed_episode(api, world, kinds)
    r = await change(api, ep, who, one(kinds["cause2"]), one(kinds["cause"]))
    assert r.status_code == status, r.text
    assert await causes_of(db, ep) == [kinds["cause2"].id if status == 200 else kinds["cause"].id]
    assert len(await audits(db)) == (status == 200)


@pytest.mark.parametrize("who,status", [("omid", 404), ("aud", 403)])
async def test_open_stop_refuses_other_groups_and_the_auditor(api, db, world, kinds, who, status):
    ep = await open_episode(api, world, kinds)
    assert (await change(api, ep, who, one(kinds["cause2"]), one(kinds["cause"]))).status_code == status
    assert await causes_of(db, ep) == [kinds["cause"].id] and not await audits(db)


async def test_inactive_equipment_has_no_open_stop_editors(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    await db.execute(update(m.Equipment).where(m.Equipment.id == world.e1.id).values(is_active=False))
    await db.commit()
    assert (await change(api, ep, "ali", one(kinds["cause2"]), one(kinds["cause"]))).status_code == 403


async def test_stale_empty_unchanged_and_missing(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    r = await change(api, ep, "ali", one(kinds["cause2"]), one(kinds["cause2"]))
    assert r.status_code == 409 and r.json()["detail"] == "failure_causes_changed"
    assert (await change(api, ep, "ali", [], one(kinds["cause"]))).json()["detail"] == "failure_cause_required"
    assert (await change(api, ep, "ali", one(kinds["cause"]), one(kinds["cause"]))).json()["detail"] == "no_change"
    assert (await change(api, 9999, "ali", one(kinds["cause"]), [])).json()["detail"] == "episode_not_found"
    assert await causes_of(db, ep) == [kinds["cause"].id] and not await audits(db)


async def test_change_makes_an_open_correction_form_stale(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    stamp = (await get(api, ep))["updated_at"]
    assert (await change(api, ep, "ali", one(kinds["cause2"]), one(kinds["cause"]))).status_code == 200
    r = await correct(api, ep, stamp=stamp, causes=one(kinds["cause"]))
    assert r.status_code == 409


async def test_summary_says_who_may_edit(api, world, kinds):
    ep = await open_episode(api, world, kinds)
    flag = lambda who: api.get(f"/failure-summary/episodes/{ep}", who)  # noqa: E731
    assert [(await flag(w)).json()["can_edit_causes"] for w in ("ali", "exp", "boss", "aud")] == [True, True, True, False]
    r = await api.post("/reports", "ali", json=fb(world, kinds, "RESTORED", ep, start_h=2, end_h=1))
    assert r.status_code == 201, r.text
    assert [(await flag(w)).json()["can_edit_causes"] for w in ("ali", "exp", "boss", "aud")] == [False, True, True, False]


def restore(world, kinds, ep, new, seen, outcome="RESTORED"):
    body = fb(world, kinds, outcome, ep, start_h=2, end_h=1)
    return body | {"failure_causes": new, "expected_failure_causes": seen}


async def test_restore_report_changes_the_causes(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    state = (await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "ali")).json()
    assert [c["item_id"] for c in state["open_episode"]["causes"]] == [kinds["cause"].id]
    r = await api.post("/reports", "ali", json=restore(world, kinds, ep, one(kinds["cause2"]), one(kinds["cause"])))
    assert r.status_code == 201, r.text
    assert await causes_of(db, ep) == [kinds["cause2"].id]
    (row,) = await audits(db)
    assert row.metadata_json["report_id"] == r.json()["id"] and row.actor_id == world.ali.id


async def test_restore_with_stale_causes_files_nothing(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    r = await api.post("/reports", "ali", json=restore(world, kinds, ep, one(kinds["cause2"]), one(kinds["cause2"])))
    assert r.status_code == 409 and r.json()["detail"] == "failure_causes_changed"
    assert len((await db.execute(select(m.Report))).scalars().all()) == 1
    assert (await db.execute(select(m.FailureEpisode))).scalar_one().ended_at is None
    assert await causes_of(db, ep) == [kinds["cause"].id]


async def test_only_a_restore_may_change_causes(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    r = await api.post("/reports", "ali", json=restore(world, kinds, ep, one(kinds["cause2"]), one(kinds["cause"]), "STOPPED"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "failure_tags_not_allowed"
    assert await causes_of(db, ep) == [kinds["cause"].id]


async def test_restore_that_sends_the_unchanged_causes_is_filed_without_a_cause_audit(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)
    r = await api.post("/reports", "ali", json=restore(world, kinds, ep, one(kinds["cause"]), one(kinds["cause"])))
    assert r.status_code == 201, r.text
    assert await causes_of(db, ep) == [kinds["cause"].id] and not await audits(db)


@pytest.mark.parametrize("outcome", ["put", "restore"])
async def test_more_than_three_causes_are_refused(api, db, world, kinds, outcome):
    ep = await open_episode(api, world, kinds)
    four = [{"other_text": f"c{i}"} for i in range(4)]
    if outcome == "put":
        r = await change(api, ep, "ali", four, one(kinds["cause"]))
    else:
        r = await api.post("/reports", "ali", json=restore(world, kinds, ep, four, one(kinds["cause"])))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_tags"
    assert await causes_of(db, ep) == [kinds["cause"].id]


async def test_option_group_is_the_one_whose_new_items_are_accepted(api, db, world, kinds):
    ep = await open_episode(api, world, kinds)

    async def options():
        summary = await api.get(f"/failure-summary/episodes/{ep}", "boss")
        state = await api.get(f"/reports/failure-state?equipment_id={world.e1.id}", "boss")
        return summary.json()["cause_group_id"], (state.json()["open_episode"] or {}).get("cause_group_id")

    assert await options() == (world.elv.id, world.elv.id)
    await db.execute(update(m.Equipment).where(m.Equipment.id == world.e1.id).values(group_id=world.door.id))
    await db.commit()
    assert await options() == (None, None)  # moved while stopped: all-groups items only
    await db.execute(update(m.FailureEpisode).where(m.FailureEpisode.id == ep).values(ended_at=utcnow()))
    await db.commit()
    assert (await options())[0] == world.elv.id  # closed: the stop's own group again
