"""kpi-failures: failure state and analysis against hand-computed numbers, and who may see which group."""
from datetime import date, datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

import app.models as m
from app.services.kpi import failures
from app.services.kpi.window import buckets
from tests import factories as f
from tests import kpi_cases as k

pytestmark = pytest.mark.asyncio
RANGE = f"date_from={k.FROM}&date_to={k.TO}"


@pytest_asyncio.fixture
async def data(db, world, monkeypatch):
    monkeypatch.setattr(failures, "utcnow", lambda: k.NOW)
    return await k.seed(db, elv=world.elv, door=world.door, e1=world.e1, d1=world.d1, author=world.ali.id)


async def get(api, path, who="boss", extra="", rng=RANGE):
    r = await api.get(f"/kpi/failures/{path}?{rng}{extra}", who)
    assert r.status_code == 200, r.text
    return r.json()


async def test_state_matches_the_hand_computation(api, world, data):
    s = await get(api, "state")
    assert s["failures"] == {"total": 4, "series": [{"key": "1405-09", "count": 4}]}  # C started before the range
    assert {x: s["stop_to_restore"][x] for x in ("count", "mean_minutes", "median_minutes")} == {
        "count": 4, "mean_minutes": 240, "median_minutes": 270}  # whole downtime of 240, 300, 300 (C), 120
    r = s["reliability"]
    assert (r["equipment_count"], r["operating_minutes"], r["downtime_minutes"], r["failures"]) == (3, 28800, 2040, 4)
    assert (r["availability"], r["mtbf_minutes"]) == (0.9292, 6690)
    assert r["monthly"][0]["availability"] == 0.9292
    assert s["open_stops"]["count"] == 1 and s["open_stops"]["oldest"]["episode_id"] == data.d.id


async def test_groups_are_separate_and_add_up_to_the_total(api, world, data):
    elv = await get(api, "state", extra=f"&group_id={world.elv.id}")
    door = await get(api, "state", extra=f"&group_id={world.door.id}")
    assert (elv["failures"]["total"], door["failures"]["total"]) == (3, 1)
    assert (elv["stop_to_restore"]["count"], door["stop_to_restore"]["count"]) == (3, 1)
    assert (elv["reliability"]["availability"], elv["reliability"]["mtbf_minutes"]) == (0.9, 5760)
    assert (door["reliability"]["availability"], door["reliability"]["mtbf_minutes"]) == (0.9875, 9480)
    assert door["open_stops"] == {"count": 0, "oldest": None}


async def test_group_rows_match_the_single_group_figures(api, world, data):
    rows = {r["group"]["id"]: r for r in (await get(api, "state"))["by_group"]}
    elv, door = rows[world.elv.id], rows[world.door.id]
    assert (elv["equipment_count"], elv["failures"], elv["failures_per_equipment"]) == (2, 3, 1.5)
    assert (elv["availability"], elv["closed_stops"], elv["mean_restore_minutes"]) == (0.9, 3, 280)
    assert (door["equipment_count"], door["failures"], door["failures_per_equipment"]) == (1, 1, 1.0)
    assert (door["availability"], door["closed_stops"], door["mean_restore_minutes"]) == (0.9875, 1, 120)
    own = (await get(api, "state", "exp"))["by_group"]  # the expert of one group: no row of another
    assert [r["group"]["id"] for r in own] == [world.elv.id]


async def test_daily_buckets_include_empty_days(api, world, data):
    series = (await get(api, "state", extra="&period=day"))["failures"]["series"]
    assert [p["count"] for p in series] == [0, 1, 1, 0, 1, 0, 0, 0, 1, 0]
    assert series[0]["key"] == "1405-09-01"


async def test_an_open_stop_counts_only_to_the_end_of_the_previous_day(api, world, data, monkeypatch):
    monkeypatch.setattr(failures, "utcnow", lambda: k.at(12, 1, 12))
    s = await get(api, "state", extra=f"&group_id={world.elv.id}")
    r = s["reliability"]
    # range closes at 12-01 00:00: 9 days for two equipment; D contributes 18:00-24:00 of 11-30 only
    assert (r["operating_minutes"], r["downtime_minutes"]) == (17280, 240 + 300 + 60 + 360)
    assert s["open_stops"]["oldest"]["downtime_minutes"] == 360 + 240  # «until now» for the open list


async def test_zero_denominators_give_no_figure(api, db, world, data):
    empty = await f.group(db, "NONE")
    await db.commit()
    s = await get(api, "state", extra=f"&group_id={empty.id}")
    assert (s["reliability"]["availability"], s["reliability"]["mtbf_minutes"]) == (None, None)
    assert s["stop_to_restore"]["mean_minutes"] is None
    a = await get(api, "analysis", extra=f"&group_id={empty.id}")
    assert a["sessions"]["mean_sessions"] is None and a["sessions"]["single_session_share"] is None
    future = await get(api, "state", rng="date_from=2027-02-01&date_to=2027-02-10")
    assert (future["reliability"]["operating_minutes"], future["reliability"]["availability"]) == (0, None)


async def test_the_jalali_month_edge_is_midnight_in_tehran(api, db, world, data):
    await k.stop(db, world.d1, k.at(12, 21, 23, 59), k.at(12, 22, 0, 0))  # 30 Azar, one minute before midnight
    await k.stop(db, world.d1, k.at(12, 22, 0, 0), k.at(12, 22, 9))  # 1 Dey
    await db.commit()
    s = await get(api, "state", extra=f"&group_id={world.door.id}", rng="date_from=2026-12-01&date_to=2026-12-31")
    assert s["failures"]["series"] == [{"key": "1405-09", "count": 1}, {"key": "1405-10", "count": 1}]
    assert [b.key for b in buckets(date(2026, 3, 20), date(2026, 3, 21), "year")] == ["1404", "1405"]


async def test_inactive_equipment_is_counted_as_a_failure_but_not_in_availability(api, db, world, data):
    data.e2.is_active = False
    await db.commit()
    s = await get(api, "state", extra=f"&group_id={world.elv.id}")
    assert s["failures"]["total"] == 3
    r = s["reliability"]
    assert (r["equipment_count"], r["downtime_minutes"], r["failures"]) == (1, 540, 2)


async def test_stops_stay_with_their_frozen_group_after_an_equipment_move(api, db, world, data):
    world.e1.group_id = world.door.id
    await db.commit()
    assert (await get(api, "state", "exp"))["failures"]["total"] == 3
    assert (await get(api, "state", extra=f"&group_id={world.door.id}"))["failures"]["total"] == 1


async def test_analysis_matches_the_hand_computation(api, world, data):
    a = await get(api, "analysis")
    assert [(t["equipment"]["code"], t["stops"]) for t in a["top_equipment"]] == [("ELV-1", 2), ("DOOR-1", 1), ("ELV-2", 1)]
    assert [(c["kind"], c["item_id"], c["stops"]) for c in a["causes"]] == [
        ("ITEM", data.cause.id, 2), ("NONE", None, 1), ("OTHER", None, 1)]
    got = a["sessions"]
    assert (got["closed_stops"], got["mean_sessions"], got["single_session_share"]) == (4, 1.25, 0.75)
    assert [(t["episode_id"], t["sessions"]) for t in a["top_stops"]] == [(data.b.id, 2), (data.a.id, 1), (data.e.id, 1)]


async def test_an_expert_gets_only_own_groups(api, world, data):
    s, a = await get(api, "state", "exp"), await get(api, "analysis", "exp")
    assert s["failures"]["total"] == 3 and s["reliability"]["equipment_count"] == 2
    assert {t["equipment"]["code"] for t in a["top_equipment"]} == {"ELV-1", "ELV-2"}
    assert data.e.id not in [t["episode_id"] for t in a["top_stops"]] and a["sessions"]["closed_stops"] == 3
    for path in ("state", "analysis"):
        for missing in (world.door.id, 99999):
            r = await api.get(f"/kpi/failures/{path}?{RANGE}&group_id={missing}", "exp")
            assert r.status_code == 404 and "group_not_found" in r.text


async def test_who_may_open_the_failure_statistics(api, db, world, data):
    await f.user(db, "lonely", "EXPERT")
    await db.commit()
    assert (await get(api, "state", "lonely"))["failures"]["total"] == 0  # no group: nothing, not everything
    assert (await get(api, "state", "aud"))["failures"]["total"] == 4
    for path in (f"failures/state?{RANGE}", f"failures/analysis?{RANGE}"):
        assert (await api.get(f"/kpi/{path}", "ali")).status_code == 403
        assert (await api.get(f"/kpi/{path}", None)).status_code == 401
    assert (await api.get("/kpi/catalog", None)).status_code == 401
    catalog = (await api.get("/kpi/catalog", "exp")).json()
    assert {c["key"] for c in catalog if c["provisional"]} == {"availability", "mtbf"} and len(catalog) == 17


async def test_bad_ranges_and_options_are_refused(api, world, data):
    for query in ("date_from=2026-12-02&date_to=2026-12-01", "date_from=2000-01-01&date_to=2026-12-01",
                  "date_from=0001-01-01&date_to=2026-12-01", f"{RANGE}&period=week"):
        assert (await api.get(f"/kpi/failures/state?{query}", "boss")).status_code == 422, query
    assert (await api.get(f"/kpi/failures/analysis?{RANGE}&top=7", "boss")).status_code == 422
    await get(api, "analysis", extra="&top=10&top_stop=5")


async def test_a_cause_change_shows_in_the_statistics_and_in_the_audit(api, db, world, data):
    second = await f.failure_type(db, "علت دوم")
    await db.commit()
    r = await api.put(f"/failure-episodes/{data.d.id}/causes", "exp",
                      json={"causes": [{"item_id": second.id}], "expected_causes": [{"other_text": "متن آزاد"}]})
    assert r.status_code == 200, r.text
    causes = (await get(api, "analysis"))["causes"]
    assert [c["kind"] for c in causes].count("OTHER") == 0
    assert any(c["item_id"] == second.id and c["stops"] == 1 for c in causes)
    log = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "failure_episode.causes"))).scalars().all()
    assert len(log) == 1
