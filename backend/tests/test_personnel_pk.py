"""Personnel phase, sub-phase Pk (backend part): the same-name check of the «new person» form."""
from tests import factories as f


async def _scene(db, world):
    elv = world.elv
    await f.person(db, "علی", "رضایی", code=30, mobile="09121111111", groups=[elv])
    await f.person(db, "علي", "رضايي", code=10, mobile="09122222222")        # Arabic yeh: the same folded name
    await f.person(db, "علی", "رضایی", code=None, active=False)               # an old person without a code, inactive
    await f.person(db, "سارا", "نظری", code=11, mobile="09123333333")
    await db.commit()


async def check(api, who, first, last):
    return await api.get("/users/same-name", who, params={"first_name": first, "last_name": last})


async def test_lists_same_name_people_with_codes_ascending_and_codeless_last(api, world, db):
    await _scene(db, world)
    r = await check(api, "boss", "علی", "رضایی")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["matches_total"] == 3
    assert [m["personnel_code"] for m in body["matches"]] == [10, 30, None]
    assert body["matches"][1]["group_codes"] == ["ELV"] and body["matches"][2]["is_active"] is False
    assert body["matches"][0]["mobile"] == "09122222222"      # a manager sees the numbers, so a wrong prefix is visible
    assert all("username" not in m and "role_code" not in m for m in body["matches"])


async def test_folding_matches_arabic_letters_and_no_match_is_empty(api, world, db):
    await _scene(db, world)
    assert (await check(api, "boss", "علي", "رضايي")).json()["matches_total"] == 3
    assert (await check(api, "boss", "سارا", "کریمی")).json() == {"matches_total": 0, "matches": []}


async def test_only_five_are_listed_but_the_total_is_complete(api, world, db):
    for i in range(7):
        await f.person(db, "نیما", "کاظمی", code=100 + i)
    await db.commit()
    body = (await check(api, "boss", "نیما", "کاظمی")).json()
    assert body["matches_total"] == 7 and len(body["matches"]) == 5


async def test_management_only_and_invalid_names(api, world, db):
    await _scene(db, world)
    for who in ("aud", "exp", "ali"):
        assert (await check(api, who, "علی", "رضایی")).status_code == 403
    assert (await api.get("/users/same-name", params={"first_name": "علی", "last_name": "رضایی"})).status_code == 401
    assert (await check(api, "boss", "   ", "رضایی")).status_code == 422
    assert (await api.get("/users/same-name", "boss", params={"first_name": "علی"})).status_code == 422
