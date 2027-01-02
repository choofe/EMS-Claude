"""The demo-data script (`kpi-demo-data`): the parts that need no database."""
import json
import random
import re
from datetime import date

from demo import catalog, timeline
from demo.__main__ import target_url
from demo.people import MOBILE_PREFIXES, load_people

CONFIGURED = "postgresql+asyncpg://u:p@localhost:5432/ems_db"


def test_default_target_is_a_separate_database():
    assert target_url(None, CONFIGURED).database == "demo_database"
    hosted = target_url("postgres://u:p@db.example.com:5432/postgres?sslmode=require", CONFIGURED)
    assert hosted.drivername == "postgresql+asyncpg" and dict(hosted.query) == {"ssl": "require"}


def test_equipment_codes_follow_the_site_formats():
    formats = {
        "ESC": r"ES-(G[0-3]|[PE][12])-\d\d\.[12]", "DOOR": r"SL-(G[0-3]|[PE][12])-\d\d\.[1-6]",
        "ELV": r"(PE|SE)-\d\d-[123]\.[12]", "BMU": r"BMU-\d\d",
    }
    for group, pattern in formats.items():
        codes = catalog.equipment_codes(group, catalog.GROUPS[group][1], random.Random(3))
        assert len(set(codes)) == len(codes) and all(re.fullmatch(pattern, c) for c in codes), group
    for code in catalog.equipment_codes("ESC", 60, random.Random(4)):
        wing, place = code[3:5], int(code[6:8])
        assert (place in (18, 19)) if wing[0] == "E" else (place in (13, 16)) if wing == "P2" else place <= 16


def test_people_from_a_file_get_random_mobiles_and_missing_codes(tmp_path):
    source = tmp_path / "directory.json"
    source.write_text(json.dumps({
        "people": [{"id": "a", "name": "علي  نمونه", "Personnel_ID": "??"},
                   {"id": "b", "name": "ب نمونه", "Personnel_ID": "12"},
                   {"id": "c", "name": "ج نمونه", "Personnel_ID": "12", "isActive": False}],
        "memberships": [{"personId": "a", "groupId": "experts"}, {"personId": "a", "groupId": "elevators"}],
    }), encoding="utf-8")
    first, second, third = load_people(source, random.Random(1))
    assert first.name == "علی نمونه" and first.groups == ["ELV"] and first.role_ids == {"experts"}
    assert second.code == 12 and third.code not in (None, 12) and not third.active
    assert all(p.mobile[:4] in MOBILE_PREFIXES and len(p.mobile) == 11 for p in (first, second, third))


def test_timeline_keeps_stops_apart_and_stays_in_the_past():
    today = date(2027, 1, 2)
    rng = random.Random(5)
    equipment = {g: catalog.equipment_codes(g, 4, rng) for g in catalog.GROUPS}
    actions = timeline.build(equipment, today, 60, rng)
    assert actions == sorted(actions, key=lambda a: a.at) and max(a.at.date() for a in actions) < today
    open_stops: dict[str, bool] = {}
    for a in (a for a in actions if a.kind == "FAILURE"):
        opening = a.step in ("INSTANT", "NOTICE", "OPEN")
        assert open_stops.get(a.equipment, False) is not opening, (a.equipment, a.step)
        open_stops[a.equipment] = a.step not in ("INSTANT", "RESTORE")
